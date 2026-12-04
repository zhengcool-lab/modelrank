"""Artificial Analysis (artificialanalysis.ai) leaderboard fetcher.

真实抓取器（2026-11-01 验证可用）：
- 目标 URL: https://artificialanalysis.ai/leaderboards/models（SSR HTML 表格，国内网络可达）
- 解析表头确定 "Artificial Analysis Intelligence Index" 列，逐行提取
  模型名 / 上下文窗口 / 智能指数 / 每任务成本 / 延迟等真实数值
- 详情页增强（2026-11-04）：榜单行带每模型详情页 slug（/models/<slug>），对
  主流厂商 + 有智能指数的行并发抓详情页，提取真实 token 单价
  （"$X per 1M input tokens" / "$Y per 1M output tokens"）回填
  price_input_per_mtok / price_output_per_mtok，并把 source_url 升级为该模型
  专属详情页 URL（per-model 可溯源链接）。
- 能力五维增强（2026-11-04，真实数据）：AA 详情页 SSR 内嵌加密数据清单
  （manifest，含 AES-GCM 密钥）。抓任意模型详情页提取 manifest → 下载加密
  data/*.txt → AES-GCM(key, IV=SHA-256(key)[0:12]) 解密 → gzip 解压 → JSON，
  内含全部 ~700 模型的能力指数（capabilities 五维：financeAndAccounting /
  strategyAndOps / legal / engineering / economics，0-100 分数）。按 slug
  回填到各行为 dims 字段，实现"能力五维真实数据"（替代原型期的"暂无该项评测"）。
- 成功返回 is_mock=false；仅当网络失败或解析不到任何行时回退 mock 并标记 is_mock=true
  （前端生成器会拒绝覆盖真实数据）

说明：智能指数（Intelligence Index）为 0-100 绝对能力分，天然适配 ModelRank 的
0-100 综合分框架；数据来自 AA 公开榜单，可溯源。能力五维来自 AA Capability
Indexes（Finance & Accounting / Strategy & Ops / Legal / Engineering / Economics），
同为 0-100 指数分。
"""
from __future__ import annotations

import gzip
import hashlib
import html
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from Crypto.Cipher import AES

from .common import blank_model, now_iso

log = logging.getLogger("pipeline.aa")

URL = "https://artificialanalysis.ai/leaderboards/models"
DETAIL_BASE = "https://artificialanalysis.ai/models/"
DATA_BASE = "https://artificialanalysis.ai/data/"
# 只对主流厂商 + 有智能指数的行抓详情页（避免对 280 行全量抓取）
DETAIL_VENDORS = {
    "OpenAI", "Anthropic", "Google", "DeepSeek", "Alibaba", "Moonshot",
    "xAI", "Zhipu", "StepFun", "MiniMax", "Tencent", "Mistral", "NVIDIA", "Cohere",
    "Thinking Machines", "Inclusion AI",
    "Meta", "Reflection", "Nanbeige",
    "Xiaomi", "LG AI Research", "IBM", "Institute of Foundation Models",
    "China Mobile", "Upstage", "Apodex",
}

# AA capability 五维字段（0-100 指数分）。前端展示顺序即此列表。
CAP_DIMS = [
    "financeAndAccounting",
    "strategyAndOps",
    "legal",
    "engineering",
    "economics",
]

# AA 主站在国内直连极慢且不稳定（2026-12-04 实测榜单页直连 68s、走本地代理 1.4s，
# 直连还会整段超时）。统一走可配置代理：MODELRANK_AA_PROXY 优先，其次标准 https_proxy。
PROXY_ENV = ("MODELRANK_AA_PROXY", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy")


def _proxy_url() -> str | None:
    import os

    for k in PROXY_ENV:
        v = (os.environ.get(k) or "").strip()
        if v:
            return v
    return None


def _get(url: str, *, timeout: int = 180, tries: int = 3, backoff: float = 2.0) -> bytes:
    """AA 专用 HTTP GET：带代理、gzip 传输压缩与退避重试，返回解压后的字节。

    gzip 让榜单页从 1.5MB 降到 155KB，是慢链路上最有效的加速方式；
    仅在响应头声明 Content-Encoding: gzip 时解压，避免误伤加密数据文件。
    """
    import time
    import urllib.request

    proxy = _proxy_url()
    opener = (
        urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        if proxy
        else urllib.request.build_opener()
    )
    last: Exception | None = None
    for i in range(tries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"}
            )
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read()
                if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return raw
        except Exception as e:  # noqa: BLE001 - 网络异常统一重试，最后一次抛出
            last = e
            log.warning("AA fetch %s 失败（%d/%d）：%s", url[-40:], i + 1, tries, e)
            if i + 1 < tries:
                time.sleep(backoff * (i + 1))
    raise last if last is not None else RuntimeError("unknown fetch failure")


def _fetch_capability_index() -> dict[str, dict[str, Any]]:
    """抓 AA 详情页 SSR 中的 manifest → 下载加密数据 → 解密 → 按 slug 返回能力五维。

    解密算法（从站点 JS 逆向确认，2026-11-04 验证）：
      1. manifest = {"path": "/data/<hash>.txt", "key": "<64-hex>"}
      2. data 文件 = AES-GCM 密文（tag 在末尾 16 字节）
         - key   = hex 解码的 32 字节
         - IV    = SHA-256(key)[0:12]
      3. 解密后为 gzip 压缩的 JSON：{"models": [ {slug, capabilities, ...}, ... ]}

    返回 { slug: {"dims": {...五维...}} }；任何环节失败返回 {}（不致命，不影响主流程）。
    """
    try:
        import time
        import urllib.request

        def _read(url: str, timeout: int, tries: int = 3) -> bytes:
            """统一委托给 _get（代理 + gzip + 退避重试）。"""
            return _get(url, timeout=timeout, tries=tries, backoff=2.0)

        # 1) 抓任意模型详情页（页面级 manifest 全局存在；用 gemini-4-carbon 兜底）
        #    实测详情页 1.5-3.7MB、15-20s，原 40s 超时在网络抖动时会被误判为失败。
        probe_slug = "gemini-4-carbon"
        html = _read(DETAIL_BASE + probe_slug, timeout=90).decode("utf-8", errors="ignore")

        # 2) 提取 initialModels 的 manifest（SSR RSC payload 内为转义 JSON）。
        #    详情页有两个 manifest：initialModels（全量 ~700 模型，含 capabilities）
        #    与页面级视图 manifest（单个模型面板数据，解密后是 list 不可用）。
        #    manifest key 会轮换，必须与同一请求中的 path 配对使用。
        m = re.search(
            r'initialModels\\",\\"manifest\\":\{\\"path\\":\\"/data/([a-f0-9]+\.txt)\\",\\"key\\":\\"([a-f0-9]+)\\"\}',
            html,
        )
        if not m:
            log.warning("AA capability: manifest not found in detail HTML")
            return {}
        data_path, key_hex = m.group(1), m.group(2)

        # 3) 下载加密数据
        blob = _read(DATA_BASE + data_path, timeout=90)

        # 4) AES-GCM 解密 + gzip 解压
        key = bytes.fromhex(key_hex)
        iv = hashlib.sha256(key).digest()[:12]
        cipher = AES.new(key, AES.MODE_GCM, nonce=iv)
        plain = gzip.decompress(cipher.decrypt_and_verify(blob[:-16], blob[-16:]))
        obj = json.loads(plain.decode("utf-8"))

        # 4.5) 落盘 enrich（详情页要用的真实字段：发布日/参数量/许可证/模态/评测子项/厂商构成）
        try:
            import os
            keep = [
                "slug", "name", "shortName", "creator", "releaseDate", "knowledgeCutoffDate",
                "parameters", "inferenceParametersActiveBillions", "isReasoning", "isOpenWeights",
                "openSourceCategorization", "licenseName", "licenseUrl", "modelWeightsSourceUrl",
                "contextWindowTokens", "intelligenceIndex", "intelligenceIndexEvaluations", "sizeClass",
                "price1mInputTokens", "price1mOutputTokens",
                "inputModalityText", "inputModalityImage", "inputModalitySpeech", "inputModalityVideo",
                "outputModalityText", "outputModalityImage", "outputModalitySpeech", "outputModalityVideo",
                "hle", "gpqa", "aime25", "terminalbenchHard", "scicode", "mmmuPro", "lcr", "mlcrOverall",
                "omniscience", "gdpval", "critpt", "tau2", "ifbench", "livecodebench", "healthbench",
                "deprecated",
            ]
            slim = []
            for model in obj.get("models", []):
                d = {k: model.get(k) for k in keep}
                c = model.get("creator") or {}
                d["creator"] = (
                    {"slug": c.get("slug"), "name": c.get("name"), "country": c.get("country")}
                    if isinstance(c, dict) else None
                )
                slim.append(d)
            path_out = os.path.join("out", "aa_models_full.json")
            os.makedirs("out", exist_ok=True)
            with open(path_out, "w", encoding="utf-8") as f:
                json.dump({"source": "artificialanalysis", "models": slim}, f, ensure_ascii=False)
            log.info("AA enrich: wrote %s (%d models)", path_out, len(slim))
        except Exception as e:  # noqa: BLE001
            log.warning("AA enrich dump failed: %s", e)

        # 5) 按 slug 提取能力五维
        out: dict[str, dict[str, Any]] = {}
        n_cap = 0
        for model in obj.get("models", []):
            slug = model.get("slug")
            caps = model.get("capabilities") or {}
            dims = {k: caps[k] for k in CAP_DIMS if isinstance(caps.get(k), (int, float))}
            if slug and dims:
                out[slug] = {"dims": dims}
                n_cap += 1
        log.info("AA capability: decrypted %s models, %s with dims (manifest %s)",
                 len(obj.get("models", [])), n_cap, data_path)
        return out
    except Exception as e:  # noqa: BLE001
        log.warning("AA capability fetch failed: %s", e)
        return {}


import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from .common import blank_model, now_iso

log = logging.getLogger("pipeline.aa")

URL = "https://artificialanalysis.ai/leaderboards/models"
DETAIL_BASE = "https://artificialanalysis.ai/models/"
# 只对主流厂商 + 有智能指数的行抓详情页（避免对 280 行全量抓取）
DETAIL_VENDORS = {
    "OpenAI", "Anthropic", "Google", "DeepSeek", "Alibaba", "Moonshot",
    "xAI", "Zhipu", "StepFun", "MiniMax", "Tencent", "Mistral", "NVIDIA", "Cohere",
    "Thinking Machines", "Inclusion AI",
    "Meta", "Reflection", "Nanbeige",
    "Xiaomi", "LG AI Research", "IBM", "Institute of Foundation Models",
    "China Mobile", "Upstage", "Apodex",
}


def _parse_leaderboard(text: str) -> list[dict[str, Any]]:
    """从 SSR HTML 表格提取 {name, slug, context, ii, cost, latency} 行。

    2026-12-04 AA 改版后的列序（表头 <thead> 实测）：
      Model | Artificial Analysis Intelligence Index | Cost per Task USD |
      Time per Task (Minutes) | First Answer Token (s) | Context Window | Further Analysis
    模型名单元格外层 div 的 class 顺序变为 `border-l-4 pl-2 font-semibold`，
    内部含 <img alt="厂商">、基座名、可选 <span class="...text-neutral-500">变体</span>
    与 chevron svg；变体（Max/High 等）不进基座名，避免 slug 被拆散。
    latency 列语义已从「中位延迟」改为「首字时间」，与前端「中位延迟」标签不一致，
    故此处不采信该列（留 null，前端显示暂无），待口径确认后再回填。
    """
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S)
    out: list[dict[str, Any]] = []
    for r in rows:
        m = re.search(r'<div class="[^"]*border-l-4[^"]*"[^>]*>(.*?)</div>', r, re.S)
        if not m:
            continue
        cell = m.group(1)
        # 先摘掉变体标签与 svg，再剥标签取纯文本，避免 "GPT-6.2 Astra Max" 这类脏名字
        body = re.sub(r"<span[^>]*text-neutral-500[^>]*>.*?</span>", "", cell, flags=re.S)
        body = re.sub(r"<svg.*?</svg>", "", body, flags=re.S)
        name = html.unescape(re.sub(r"<[^>]+>", "", body)).replace("<!-- -->", "")
        name = re.sub(r"\s+", " ", name).strip()
        if not name:
            continue
        slug_m = re.search(r'href="/models/([a-z0-9.-]+)"', r)
        vals = re.findall(r'<div class="text-center[^"]*">([^<]*)</div>', r)
        if len(vals) < 5:
            continue
        ii_raw, cost, ctx = vals[0], vals[1], vals[4]
        try:
            ii = float(ii_raw) if ii_raw not in ("--", "") else None
        except ValueError:
            ii = None
        out.append(
            {
                "name": name,
                "slug": slug_m.group(1) if slug_m else None,
                "context": ctx,
                "intelligence_index": ii,
                "cost_per_task_usd": cost,
                "latency_s": None,  # 改版后该列语义为「首字时间」，暂不回填（口径待定）
                "source_url": URL,
            }
        )
    return out


def _fetch_detail(slug: str) -> dict[str, Any]:
    """抓单个模型详情页，提取真实 token 单价。失败返回空 dict（不致命）。"""
    try:
        text = _get(DETAIL_BASE + slug, timeout=60, tries=2, backoff=1.0).decode(
            "utf-8", errors="ignore"
        )
    except Exception as e:  # noqa: BLE001
        log.debug("AA detail fetch failed for %s: %s", slug, e)
        return {}
    inp = re.search(r"\$([\d.]+) per 1M input tokens", text)
    outp = re.search(r"\$([\d.]+) per 1M output tokens", text)
    out: dict[str, Any] = {
        "source_url": DETAIL_BASE + slug,  # per-model 专属源链接
    }
    if inp:
        out["price_input_per_mtok"] = float(inp.group(1))
    if outp:
        out["price_output_per_mtok"] = float(outp.group(1))
    # 开源标记：AA 详情页结构化 FAQ "Is <model> open source?" → Yes/No
    # （真实数据源，替代前端按模型名猜测）
    os_m = re.search(
        r'"name":"Is [^"]*open source\?","acceptedAnswer":\{"@type":"Answer","text":"([^"]+)"',
        text,
    )
    if os_m:
        out["open_source"] = os_m.group(1).startswith("Yes")
    return out


def _vendor_of(name: str) -> str:
    n = name.lower()
    # AA 对腾讯混元的命名是 "Hy3 / Tencent Hy4"，不带 hunyuan 字样，必须单独识别，
    # 否则整家腾讯都会被判成 Other 而在 DETAIL_VENDORS / MAJOR_VENDORS 过滤中被丢掉。
    if re.match(r"hy\s?\d", n) or "tencent" in n or "hunyuan" in n:
        return "Tencent"
    # Ling 是蚂蚁 Inclusion AI、Inkling 是 Thinking Machines Lab，都不是腾讯；
    # 用前缀而不是子串匹配，避免 "inkling" 被 "ling" 误吞。
    if n.startswith("inkling"):
        return "Thinking Machines"
    if n.startswith("ling"):
        return "Inclusion AI"
    # Meta 从 2026-10 起把前沿模型改名为 Muse 家族（Muse Wonder / Muse Spark / Muse Glimmer），
    # 名字里不再带 llama，只按 llama 匹配会把整家 Meta 判成 Other 而漏收。
    if n.startswith("muse"):
        return "Meta"
    # Reflection AI 的 Beam 1.0 是开源权重模型，名字不带厂商名。
    if n.startswith("beam"):
        return "Reflection"
    if "nanbeige" in n:
        return "Nanbeige"
    for v, keys in [
        ("OpenAI", ["gpt", "openai", "o1", "o3", "o4", "codex", "chatgpt"]),
        ("Anthropic", ["claude"]),
        # Gemma 是 Google 的开源权重家族，名字不带 gemini，只按 gemini 匹配会漏收
        ("Google", ["gemini", "gemma"]),
        ("DeepSeek", ["deepseek"]),
        ("Alibaba", ["qwen", "tongyi"]),
        ("Meta", ["llama"]),
        ("Mistral", ["mistral"]),
        ("Moonshot", ["kimi"]),
        ("ByteDance", ["doubao", "seed"]),
        ("Tencent", ["hunyuan", "tencent"]),
        ("Baidu", ["ernie"]),
        ("Zhipu", ["glm"]),
        ("StepFun", ["step"]),
        ("MiniMax", ["minimax"]),
        ("Meituan", ["longcat"]),
        ("xAI", ["grok"]),
        ("Microsoft", ["phi", "microsoft"]),
        ("NVIDIA", ["nemotron"]),
        # 只按 command 匹配会把 North 系列漏掉（North Mini Code 属 Cohere）
        ("Cohere", ["command", "north mini"]),
        ("Reka", ["reka"]),
        # 小米 MiMo 系列、LG 的 K-EXAONE、IBM Granite、IFM 的 K2 Horizon 均不带厂商名
        ("Xiaomi", ["mimo", "xiaomi"]),
        ("LG AI Research", ["exaone"]),
        ("IBM", ["granite"]),
        ("Institute of Foundation Models", ["horizon"]),
        # 2026-12-04 增补：已入库的三个非主流厂商（用户拍板收录），名字同样不带厂商名。
        # 不加会把它们判成 Other 而从 UI_MODELS 里整条丢掉。
        ("China Mobile", ["jt-", "jiutian", "jiutian-"]),
        ("Upstage", ["solar"]),
        ("Apodex", ["apodex"]),
    ]:
        if any(k in n for k in keys):
            return v
    return "Other"


def _ctx_to_int(ctx: str) -> int | None:
    m = re.search(r"([\d.]+)\s*([kKmM]?)", ctx)
    if not m:
        return None
    v = float(m.group(1))
    unit = m.group(2).lower()
    if unit == "m":
        return int(v * 1_000_000)
    if unit == "k":
        return int(v * 1_000)
    return int(v)


def fetch() -> dict[str, Any]:
    try:
        # 榜单页 1.5MB，直连极慢；_get 统一走代理 + gzip（155KB）+ 重试
        text = _get(URL, timeout=180, tries=3).decode("utf-8", errors="ignore")
        rows = _parse_leaderboard(text)
        if not rows:
            raise RuntimeError("no parseable model rows in leaderboard HTML")

        # 详情页增强：对主流厂商 + 有智能指数的行并发抓 token 单价（失败不致命）
        detail_targets = [
            r for r in rows
            if r.get("slug")
            and r.get("intelligence_index") is not None
            and _vendor_of(r["name"]) in DETAIL_VENDORS
        ]
        if detail_targets:
            with ThreadPoolExecutor(max_workers=8) as ex:
                details = list(ex.map(lambda r: _fetch_detail(r["slug"]), detail_targets))
            detail_map: dict[str, dict[str, Any]] = {}
            for r, d in zip(detail_targets, details):
                if d:
                    detail_map[r["slug"]] = d
            filled = 0
            for r in rows:
                slug = r.get("slug")
                if slug and slug in detail_map:
                    d = detail_map[slug]
                    if d.get("price_input_per_mtok") is not None:
                        r["price_input_per_mtok"] = d["price_input_per_mtok"]
                        filled += 1
                    if d.get("price_output_per_mtok") is not None:
                        r["price_output_per_mtok"] = d["price_output_per_mtok"]
                    # 开源标记（真实数据，AA 详情页 FAQ）
                    if d.get("open_source") is not None:
                        r["open_source"] = d["open_source"]
                    # per-model 源链接升级（详情页专属 URL）
                    if d.get("source_url"):
                        r["source_url"] = d["source_url"]
            log.info("AA detail fill: %d rows with real token prices", filled)

        # 能力五维增强：解密 AA 全量数据文件，按 slug 回填 dims（失败不致命）
        cap_map = _fetch_capability_index()
        dims_filled = 0
        for r in rows:
            slug = r.get("slug")
            if slug and slug in cap_map:
                r["dims"] = cap_map[slug]["dims"]
                dims_filled += 1
        log.info("AA capability fill: %d rows with real 5-dim scores", dims_filled)

        models = [
            blank_model(
                vendor=_vendor_of(r["name"]),
                name=r["name"],
                score=r["intelligence_index"],
                context_length=_ctx_to_int(r["context"]),
                cost_per_task_usd=r["cost_per_task_usd"],
                latency_s=r["latency_s"],
                source_url=r["source_url"],
                price_input_per_mtok=r.get("price_input_per_mtok"),
                price_output_per_mtok=r.get("price_output_per_mtok"),
                open_source=r.get("open_source"),
                dims=r.get("dims"),
            )
            for r in rows
        ]
        return {
            "source": "artificialanalysis",
            "url": URL,
            "fetched_at": now_iso(),
            "models": models,
            "is_mock": False,
            "error": "",
        }
    except Exception as e:  # noqa: BLE001
        log.warning("AA fetch failed: %s", e)
        return {
            "source": "artificialanalysis",
            "url": URL,
            "fetched_at": now_iso(),
            "models": [],
            "is_mock": True,
            "error": f"{type(e).__name__}: {e}",
        }
