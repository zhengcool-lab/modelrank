#!/bin/bash
# ModelRank 线上健康巡检脚本
#
# 用法：deploy/health-check.sh           # 完整巡检，输出巡检报告
# 环境变量：MR_BASE（默认线上域名）
#
# 巡检范围：
#   - 页面可达性：首页/模型详情/新闻/对比/成本 各页面 HTTP 状态
#   - 关键资源：product-logos 图标、vendor-logos、sitemap、robots
#   - 数据完整性：seed-data.ts 模型数量、news-data.ts 新闻数量、mock 标记
#   - 性能预算：首页 HTML 体积（gzip 前后）
# 输出：deploy/logs/health-YYYY-MM-DD.txt；非零退出码 = 存在需要修复的问题
set -uo pipefail

BASE="${MR_BASE:-https://modelrank-1br.pages.dev}"
REPO="/Users/zhengyingbo/development/ModelRank"
LOG_DIR="$REPO/deploy/logs"
mkdir -p "$LOG_DIR"
OUT="$LOG_DIR/health-$(date +%Y-%m-%d).txt"
PASS=0; FAIL=0

ck() { # ck <描述> <条件>
  local desc="$1" cond="$2"
  if eval "$cond"; then
    echo "✅ $desc" | tee -a "$OUT"
    PASS=$((PASS+1))
  else
    echo "❌ $desc" | tee -a "$OUT"
    FAIL=$((FAIL+1))
  fi
}

# 单页/单资源状态码：Cloudflare 边缘偶发慢响应会让单次 curl 返回 000，
# 重试 2 次再判定，避免把网络抖动记成站点故障（2026-12-04 实测 xiaomi.png、/agent/figma 误报）。
code_of() { # code_of <url>
  local url="$1" code="" i
  for i in 1 2 3; do
    code=$(curl -s -o /dev/null -w "%{http_code}" -m 25 "$url" 2>/dev/null)
    case "$code" in 200|301|302|307|308|404) break ;; esac
    if [ "$i" -lt 3 ]; then sleep 2; fi
  done
  printf '%s' "$code"
}

echo "=== ModelRank 健康巡检 $(date '+%Y-%m-%d %H:%M:%S') ===" | tee "$OUT"
echo "目标: $BASE" | tee -a "$OUT"
echo "" | tee -a "$OUT"

# ---- 1. 页面可达性 ----
echo "--- 页面可达性 ---" | tee -a "$OUT"
for path in "/" "/detail/gpt-6-2-astra" "/detail/gemini-4-carbon" "/news" "/compare" "/cost"; do
  code=$(code_of "$BASE$path")
  ck "GET $path → HTTP ${code}" "[ \"${code}\" = \"200\" ]"
done

# ---- 1.5 已退榜/更名模型的历史链接 301 到继任模型（避免旧外链 404） ----
echo "--- 历史链接跳转 ---" | tee -a "$OUT"
for pair in "gpt-6-astra:gpt-6-2-astra" "gpt-6-1-sol:gpt-6-2-sol" "step-5-preview:step-5" "nemotron-3-ultra:nemotron-3-ultra-550b-a55b" "nemotron-3-nano-4b:nvidia-nemotron-3-nano-4b"; do
  old_id="${pair%%:*}"; new_id="${pair##*:}"
  loc=$(curl -s -o /dev/null -w "%{http_code} %{redirect_url}" -m 15 "$BASE/detail/$old_id" 2>/dev/null)
  code="${loc%% *}"; target="${loc#* }"
  ck "GET /detail/$old_id → ${code} 至 ${target##*/}" "{ [ \"$code\" = \"308\" ] || [ \"$code\" = \"301\" ]; } && [ \"$target\" = \"$BASE/detail/$new_id\" ]"
done

# ---- 2. 关键资源（动态对齐 MODEL_LOGO/VENDOR_SLUG 映射，新增模型自动纳入巡检） ----
echo "--- 关键资源 ---" | tee -a "$OUT"
# product-logos：从 model-logo.tsx 的 MODEL_LOGO 映射提取文件名（去重）
PRODUCT_LOGO_LIST=$(python3 -c "
import re
t=open('$REPO/apps/web/src/components/model-logo.tsx',encoding='utf-8').read()
m=re.search(r'const MODEL_LOGO.*?\n\};',t,re.S)
names=sorted(set(re.findall(r': \"([^\"\.]+)\.(png|svg)\"',m.group(0))))
for n,e in names:
    print(n+'.'+e)
" 2>/dev/null)
# vendor-logos：VENDOR_SLUG 值 + VENDOR_EXT 扩展名
VENDOR_LOGO_LIST=$(python3 -c "
import re
t=open('$REPO/apps/web/src/components/model-logo.tsx',encoding='utf-8').read()
sb=re.search(r'const VENDOR_SLUG.*?\n\};',t,re.S)
slugs=sorted(set(re.findall(r': \"([a-z0-9]+)\",',sb.group(0))))
eb=re.search(r'const VENDOR_EXT.*?\n\};',t,re.S)
ext=dict(re.findall(r'^  ([a-z0-9]+): \"(png|svg)\",',eb.group(0),re.M))
for s in slugs:
    print(s+'.'+ext.get(s,'svg'))
" 2>/dev/null)
for f in $PRODUCT_LOGO_LIST; do
  code=$(code_of "$BASE/product-logos/$f")
  ck "GET /product-logos/$f → HTTP ${code}" "[ \"${code}\" = \"200\" ]"
done
for f in $VENDOR_LOGO_LIST; do
  code=$(code_of "$BASE/vendor-logos/$f")
  ck "GET /vendor-logos/$f → HTTP ${code}" "[ \"${code}\" = \"200\" ]"
done
for res in "/sitemap.xml" "/robots.txt"; do
  code=$(code_of "$BASE$res")
  ck "GET $res → HTTP ${code}" "[ \"${code}\" = \"200\" ]"
done

# ---- 2b. Agent 产品榜 ----
# 注：页面正文含 "$3.00" 之类字样，不能拼进 eval（会被当变量展开），
# 因此正文断言统一落临时文件后按 pattern 匹配。
echo "--- Agent 产品榜 ---" | tee -a "$OUT"
strip_html() { python3 -c "import sys,re,html; t=sys.stdin.read(); t=re.sub(r'<script.*?</script>|<style.*?</style>','',t,flags=re.S); t=re.sub(r'<[^>]+>',' ',t); print(re.sub(r'\s+',' ',html.unescape(t)))"; }
AGENT_TMP=$(mktemp -d)
trap 'rm -rf "$AGENT_TMP"' EXIT

ckf() { # ckf <描述> <文件> <pattern> [negate]
  local desc="$1" f="$2" pat="$3" neg="${4:-0}" hit=0
  grep -qE -- "$pat" "$f" 2>/dev/null && hit=1
  if { [ "$neg" = "1" ] && [ "$hit" = "0" ]; } || { [ "$neg" = "0" ] && [ "$hit" = "1" ]; }; then
    echo "✅ $desc" | tee -a "$OUT"; PASS=$((PASS+1))
  else
    echo "❌ $desc" | tee -a "$OUT"; FAIL=$((FAIL+1))
  fi
}

for id in claude-code cursor github-copilot codex devin trae windsurf kiro augment replit bolt v0 warp zed workbuddy coze notion chatgpt gemini manus claude figma framer uizard recraft lovable mastergo jsdesign; do
  code=$(code_of "$BASE/agent/$id")
  ck "GET /agent/$id → HTTP ${code}" "[ \"${code}\" = \"200\" ]"
done

# Agent 榜产品图标（编码/通用 21 家有本地图标，抽 7 个关键 id 探活；设计类暂用首字母方块回退）
for logo in windsurf kiro notion claude v0 zed codex; do
  code=$(curl -s -o /dev/null -w "%{http_code}" -m 10 "$BASE/agent-logos/$logo.png" 2>/dev/null)
  ck "图标 /agent-logos/$logo.png → HTTP ${code}" "[ \"${code}\" = \"200\" ]"
done

code=$(code_of "$BASE/agent/not-exist")
ck "不存在的 agent 返回 404（实际 ${code}）" "[ \"${code}\" = \"404\" ]"

curl -s -m 25 "$BASE/agents" 2>/dev/null | strip_html > "$AGENT_TMP/agents.txt"
ckf "列表页含「可调用强模型」列" "$AGENT_TMP/agents.txt" "可调用强模型"
ckf "列表页含询价档口径说明" "$AGENT_TMP/agents.txt" "询价"
ckf "列表页无旧文案「可调用最强模型」" "$AGENT_TMP/agents.txt" "可调用最强模型" 1
ckf "列表页标注收录 28 个 Agent" "$AGENT_TMP/agents.txt" "收录 28 个"
ckf "列表页含「设计类 Agent」标签页" "$AGENT_TMP/agents.txt" "设计类 Agent"
ckf "列表页含「站内未收录」标注（Kiro/Windsurf 型号）" "$AGENT_TMP/agents.txt" "站内未收录"
ckf "列表页含「未公开型号」标注" "$AGENT_TMP/agents.txt" "未公开型号"
ckf "列表页不再出现 WORKBUDDY 等推断式表述" "$AGENT_TMP/agents.txt" "该列为推断" 1

curl -s -m 25 "$BASE/agent/devin" 2>/dev/null | strip_html > "$AGENT_TMP/devin.txt"
ckf "Devin 页 Teams/Enterprise 显示询价（不再显示免费）" "$AGENT_TMP/devin.txt" "询价"
ckf "Devin 页强模型为 Gemini 4 Argon · 50" "$AGENT_TMP/devin.txt" "Gemini 4 Argon *（ *AA 智能指数 50"
ckf "Devin 页无 Argon·60 错配" "$AGENT_TMP/devin.txt" "Gemini 4 Argon *（ *AA 智能指数 60" 1

# 定价核对机制：列表页报最新核对日并说明各产品日期不同，详情页逐产品显示
ckf "列表页含价格核对日期" "$AGENT_TMP/agents.txt" "价格核对于 *2026-"
ckf "列表页注明各产品核对日不同" "$AGENT_TMP/agents.txt" "逐产品核对日见详情页"
curl -s -m 20 "$BASE/agent/windsurf" 2>/dev/null | strip_html > "$AGENT_TMP/windsurf.txt"
ckf "详情页显示该产品价格核对日期" "$AGENT_TMP/windsurf.txt" "核对日期 *2026-"

curl -s -m 25 "$BASE/sitemap.xml" > "$AGENT_TMP/sitemap.xml" 2>/dev/null
ckf "sitemap 指向 pages.dev 域" "$AGENT_TMP/sitemap.xml" "modelrank-1br.pages.dev"
ckf "sitemap 不含旧 workers.dev 域" "$AGENT_TMP/sitemap.xml" "zheng-cool.workers.dev" 1
ckf "sitemap 含 /agents" "$AGENT_TMP/sitemap.xml" "/agents"
ckf "sitemap 含模型详情页" "$AGENT_TMP/sitemap.xml" "/detail/"

curl -s -m 15 "$BASE/robots.txt" > "$AGENT_TMP/robots.txt" 2>/dev/null
ckf "robots.txt 指向 pages.dev 域" "$AGENT_TMP/robots.txt" "modelrank-1br.pages.dev"

curl -s -m 25 "$BASE/methodology" 2>/dev/null | strip_html > "$AGENT_TMP/methodology.txt"
ckf "方法论页含 Agent 榜口径段" "$AGENT_TMP/methodology.txt" "Agent 产品榜口径"

# ---- 2c. Agent 套餐价格（纳入自动修复：官方页比对 + 源码漂移回写） ----
# 机制：data-pipeline/reference/agent-pricing.json 是人工逐档核对的基准。
#   (a) 抓官方定价页，校验基准里的价位/档位名是否仍出现 → 页面改价则告警（不盲改，价格语义需人工确认）
#   (b) 比对 agent-data.ts 与基准 → 源码漂移直接自动回写（这是可确定的机械修复）
echo "--- Agent 套餐价格 ---" | tee -a "$OUT"
PRICING_REF="$REPO/data-pipeline/reference/agent-pricing.json"
PRICING_SYNC="$REPO/data-pipeline/scripts/sync-agent-pricing.py"
if [ -f "$PRICING_REF" ] && [ -f "$PRICING_SYNC" ]; then
  if curl -s -m 25 -A "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)" "https://claude.com/pricing" -o "$AGENT_TMP/claude-pricing.html" 2>/dev/null && [ -s "$AGENT_TMP/claude-pricing.html" ]; then
    ckf "官方定价页可达（claude.com/pricing，$(wc -c < "$AGENT_TMP/claude-pricing.html" | tr -d ' ') B）" "$AGENT_TMP/claude-pricing.html" "claude"
    python3 "$PRICING_SYNC" --verify-page "$AGENT_TMP/claude-pricing.html" > "$AGENT_TMP/pricing-page.txt" 2>&1
    page_rc=$?
    if [ "$page_rc" = "0" ]; then
      ck "官方定价页仍含全部基准价位/档位（无改价告警）" "true"
    else
      sed 's/^/    /' "$AGENT_TMP/pricing-page.txt" | tee -a "$OUT"
      ck "官方定价页出现基准外价位或档位（需人工确认后更新基准）" "false"
    fi
  else
    ck "官方定价页可达（claude.com/pricing）" "false"
  fi

  python3 "$PRICING_SYNC" --check > "$AGENT_TMP/pricing-drift.txt" 2>&1
  drift_rc=$?
  if [ "$drift_rc" = "0" ]; then
    ck "套餐价与核对基准一致（agent-data.ts ↔ agent-pricing.json）" "true"
  else
    echo "🛠 检测到套餐价漂移，自动回写 agent-data.ts：" | tee -a "$OUT"
    sed 's/^/    /' "$AGENT_TMP/pricing-drift.txt" | tee -a "$OUT"
    python3 "$PRICING_SYNC" --write > "$AGENT_TMP/pricing-fix.txt" 2>&1
    fix_rc=$?
    python3 "$PRICING_SYNC" --check > "$AGENT_TMP/pricing-recheck.txt" 2>&1
    recheck_rc=$?
    sed 's/^/    /' "$AGENT_TMP/pricing-fix.txt" | tee -a "$OUT"
    if [ "$fix_rc" = "0" ] && [ "$recheck_rc" = "0" ]; then
      ck "套餐价漂移已自动修复（源码已回写，需构建部署后线上生效）" "true"
    else
      ck "套餐价漂移自动修复失败（见上方输出）" "false"
    fi
  fi
else
  ck "套餐价基准文件与同步脚本存在" "false"
fi

# ---- 3. 数据完整性（本地源码） ----
echo "--- 数据完整性 ---" | tee -a "$OUT"
SEED="$REPO/apps/web/src/lib/seed-data.ts"
NEWS="$REPO/apps/web/src/lib/news-data.ts"
if [ -f "$SEED" ]; then
  n=$(python3 -c "
import re,sys
t=open('$SEED',encoding='utf-8').read()
m=re.search(r'export const UI_MODELS.*?\n\];',t,re.S)
print(len(re.findall(r'^    id: \"',m.group(0),re.M)) if m else 0)
" 2>/dev/null); n="${n:-0}"
  ck "UI_MODELS 模型数量 ≥ 30（实际 ${n}）" "[ \"${n}\" -ge 30 ]"
  # 价格分级应真实分布（AA 每任务成本接入后 high/mid/low 并存，而非全 low）
  hi=$(grep -c 'priceLevel: "high"' "$SEED" 2>/dev/null); hi="${hi:-0}"
  ck "priceLevel 存在 high 级（实际 ${hi} 个，非 0 说明价格分级真实）" "[ \"${hi}\" -gt 0 ]"
  mock_n=$(grep -c 'priceEstimated: true' "$SEED" 2>/dev/null); mock_n="${mock_n:-0}"
  ck "priceEstimated=true 标注 ≤ 模型数（实际 ${mock_n}，属诚实占位标注，非错误）" "[ \"${mock_n}\" -le 40 ]"
  # 新发布标记：seed 里必须有 30 天内发布的模型，且线上首页真的渲染出 NEW 徽章
  newn=$(python3 -c "
import re,datetime
t=open('$SEED',encoding='utf-8').read()
m=re.search(r'export const UI_MODELS.*?\n\];',t,re.S)
if not m:
    print(0); raise SystemExit
blocks=re.split(r'\n  \{\n', m.group(0))[1:]
asof=max(re.findall(r'priceUpdatedAt: \"(\d{4}-\d{2}-\d{2})\"', m.group(0)))
d0=datetime.date.fromisoformat(asof)
c=0
for b in blocks:
    r=re.search(r'releaseDate: \"(\d{4}-\d{2}-\d{2})\"', b)
    if r and (d0-datetime.date.fromisoformat(r.group(1))).days<=30: c+=1
print(c)
" 2>/dev/null); newn="${newn:-0}"
  ck "seed 内 30 天内新发布模型 ≥ 1（实际 ${newn} 个）" "[ \"${newn}\" -ge 1 ]"
  live_new=$(curl -s -m 25 "$BASE/" 2>/dev/null | grep -o '>NEW<' | wc -l | tr -d ' ')
  ck "线上首页渲染 NEW 徽章（实际 ${live_new:-0} 个，桌面表+移动卡各一份）" "[ \"${live_new:-0}\" -ge 1 ]"
else
  ck "seed-data.ts 存在" "false"
fi
if [ -f "$NEWS" ]; then
  m=$(grep -c '"category"' "$NEWS" 2>/dev/null || echo 0)
  ck "news-data.ts 新闻条数 ≥ 10（实际 ${m}）" "[ \"${m}\" -ge 10 ]"
else
  ck "news-data.ts 存在" "false"
fi

# ---- 4. 首页体积（性能预算：以真实传输体积为准） ----
# 说明：首页把完整榜单做 SSR + RSC 序列化，raw HTML 随收录模型数线性增长（50 个模型已到 417KB），
# 但 Cloudflare 以 br/gzip 传输，实际只有 16.6 / 18.5KB。因此预算改判「压缩后传输体积」，
# 不再用一个固定的 raw 字节数误判；raw 体积仅作为观察项输出。
echo "--- 性能预算 ---" | tee -a "$OUT"
raw=$(curl -s -m 20 "$BASE/" 2>/dev/null | wc -c | tr -d ' ')
wire=$(curl -s -m 20 -H 'Accept-Encoding: gzip' -o /dev/null -w '%{size_download}' "$BASE/" 2>/dev/null | tr -d ' ')
ck "首页传输体积（gzip）< 60000 字节（实际 ${wire}；raw ${raw}）" "[ \"${wire}\" -lt 60000 ]"

echo "" | tee -a "$OUT"
echo "=== 巡检结果：通过 $PASS / 失败 $FAIL ===" | tee -a "$OUT"

if [ "$FAIL" -gt 0 ]; then
  exit 1
fi
exit 0
