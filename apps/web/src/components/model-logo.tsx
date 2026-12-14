"use client";

import { useState } from "react";

/** 厂商名（中文/英文） → 厂商 logo 文件 slug */
const VENDOR_SLUG: Record<string, string> = {
  OpenAI: "openai",
  Anthropic: "anthropic",
  Google: "google",
  深度求索: "deepseek",
  DeepSeek: "deepseek",
  阿里: "alibaba",
  阿里通义: "alibaba",
  Alibaba: "alibaba",
  字节跳动: "bytedance",
  Meta: "meta",
  月之暗面: "moonshot",
  Moonshot: "moonshot",
  Mistral: "mistral",
  "Mistral AI": "mistral",
  腾讯: "tencent",
  Tencent: "tencent",
  百度: "baidu",
  阶跃星辰: "stepfun",
  StepFun: "stepfun",
  MiniMax: "minimax",
  美团: "meituan",
  零一万物: "yi",
  智谱: "zhipu",
  Zhipu: "zhipu",
  Microsoft: "microsoft",
  百川: "baichuan",
  NVIDIA: "nvidia",
  Cohere: "cohere",
  // 2026-11 扩白名单新增厂商（小米用官网 favicon，其余为中性字标占位）
  Xiaomi: "xiaomi",
  "LG AI Research": "lg",
  IBM: "ibm",
  "Institute of Foundation Models": "ifm",
  "Inclusion AI": "inclusion-ai",
  // 2026-12-14 破例收录上海创智学院（Nex 系列）：AA 侧 creator 为 Shanghai Innovation Institute，
  // UI 用品牌名 Nex AGI；图标取自官网 nex.sii.edu.cn 的内联 svg favicon。
  "Nex AGI": "nex",
  "Shanghai Innovation Institute": "nex",
  // 2026-12-14 破例收录 Amazon Ergo / 百度 ERNIE 5.5 Flash Preview
  Amazon: "amazon",
  Baidu: "baidu",
};

/**
 * 厂商 logo 文件扩展名映射。
 * 直接按实际文件加载，避免先请求不存在的 .png 触发 404 裂图后再回退。
 */
const VENDOR_EXT: Record<string, "png" | "svg"> = {
  "inclusion-ai": "png",
  alibaba: "png",
  anthropic: "png",
  baichuan: "png",
  baidu: "png",
  bytedance: "png",
  deepseek: "svg",
  google: "svg",
  meituan: "png",
  meta: "svg",
  microsoft: "png",
  minimax: "png",
  mistral: "svg",
  moonshot: "png",
  openai: "svg",
  stepfun: "svg",
  tencent: "png",
  yi: "png",
  zhipu: "png",
  nvidia: "svg",
  cohere: "png",
  xiaomi: "png",
  lg: "png",
  ibm: "png",
  ifm: "png",
  nex: "svg",
  amazon: "png",
};

/**
 * 图标资源版本号：logo 文件替换 / 补齐后递增，强制客户端绕开旧的失败缓存。
 */
const LOGO_VERSION = "6";

/**
 * 模型 id → 产品 logo 家族文件名（public/product-logos/ 下）。
 * AI 模型经常迭代版本号（gpt-6-astra → gpt-6-luna 等），同一家族复用同一图标，
 * 避免每个版本号都拷贝一份 png；未映射的 id 走默认 {modelId}.png/.svg 加载。
 */
const MODEL_LOGO: Record<string, string> = {
  "gemini-4-carbon": "gemini.png",
  "gemini-4-hydrogen": "gemini.png",
  "gemini-4-argon": "gemini.png",
  "gemini-3-8-flash": "gemini.png",
  "gemini-3-5-flash-lite": "gemini.png",
  "claude-opus-5-5": "claude.png",
  "claude-sonnet-5-5": "claude.png",
  "claude-fable-5-1": "claude.png",
  "claude-fable-5-2": "claude.png",
  "claude-haiku-5-5": "claude.png",
  "gpt-6-astra": "openai.png",
  "gpt-6-1-sol": "openai.png",
  "gpt-6-1-terra": "openai.png",
  "gpt-6-luna": "openai.png",
  "gpt-oss-120b": "openai.png",
  "kimi-k3-1-pro": "kimi.png",
  "kimi-k3": "kimi.png",
  "kimi-k3-low": "kimi.png",
  "kimi-k2": "kimi-k2.png",
  "kimi-k2-5": "kimi-k2.png",
  "kimi-k2-6": "kimi-k2.png",
  "kimi-k2-7-code": "kimi-k2.png",
  "kimi-k2-thinking": "kimi-k2.png",
  "kimi-k2-0905": "kimi-k2.png",
  "kimi-linear-48b-a3b-instruct": "kimi.png",
  "qwen3-8-max": "qwen.png",
  "qwen3-8-flash-next": "qwen.png",
  "qwen3-8-27b": "qwen.png",
  "deepseek-v4-1-flash-1017": "deepseek.png",
  "deepseek-v4-pro-0813": "deepseek.png",
  "glm-5-3": "glm.png",
  "glm-5-3-flash": "glm.png",
  "minimax-m3-1-flash": "minimax.png",
  "minimax-m4": "minimax.png",
  "minimax-m3": "minimax.png",
  "step-5-preview": "step.png",
  "tencent-hy4": "hunyuan.png",
  "mistral-large-4": "mistral.png",
  "mistral-small-4": "mistral.png",
  "mistral-medium-3-5": "mistral.png",
  "nemotron-3-5-super-vl": "nvidia.svg",
  "nemotron-3-ultra": "nvidia.svg",
  "nemotron-3-5-lightning": "nvidia.svg",
  "nemotron-3-nano-4b": "nvidia.svg",
  "command-a": "cohere.png",
  "grok-4-7": "grok.png",
  // Inclusion AI（蚂蚁集团百灵 Ling / Inkling 家族）：官方站点 logo 裁出的方形标记
  "ling-3-1-flash-1019": "inclusion-ai.png",
  "inkling": "inclusion-ai.png",
  "inkling-small": "inclusion-ai.png",
  "inkling-2-small": "inclusion-ai.png",
  // Meta 2026-10 起前沿模型改名 Muse 家族，共用 Meta 家族标（meta.svg）；
  // Reflection AI 用官网 icon（reflection.png，96×96）；Nanbeige 无独立品牌标，用中性占位图（nanbeige.svg）。
  "muse-wonder": "meta.svg",
  "muse-ember": "meta.svg",
  "muse-wonder-full": "meta.svg",
  "muse-spark-open": "meta.svg",
  "muse-glimmer": "meta.svg",
  "beam-1-0": "reflection.png",
  "nanbeige4-3-33b": "nanbeige.svg",
  // 2026-11 扩白名单新增厂商：小米用官网 favicon（橙底 MI，96×96）；
  // IBM / LG AI Research / IFM 无可用独立品牌标，用中性字标占位（非官方 logo）。
  "mimo-v2-6-pro": "xiaomi.png",
  "mimo-v2-6-flash": "xiaomi.png",
  "granite-4-2-3b": "ibm.png",
  "granite-4-2-8b": "ibm.png",
  "k-exaone-2-0": "lg.png",
  "k2-horizon-375b-a23b": "ifm.png",
  "gemma-4-31b": "gemini.png",
  "north-mini-code": "cohere.png",

  // 2026-12-04 AA 改版后新入选模型的家族复用（图标文件均在 product-logos 下已存在）。
  // JT-4.1 / Solar Pro 4 / Apodex 1.1 无可用品牌标，走首字母方块兜底，不做占位图。
  "gemini-4-neon": "gemini.png",
  "gpt-6-2-astra": "openai.png",
  "gpt-6-2-sol": "openai.png",
  "qwen4-max": "qwen.png",
  "qwen4-35b-a3b": "qwen.png",
  "glm-5-4": "glm.png",
  "step-5": "step.png",
  "tencent-hy4-flash": "hunyuan.png",
  "ling-3-2-air": "inclusion-ai.png",
  "inkling-2-mini": "inclusion-ai.png",
  "k2-horizon-32b": "ifm.png",
  "k2-horizon-mova-36b-a4b": "ifm.png",
  "k2-horizon-7b": "ifm.png",
  "k2-horizon-3-7b": "ifm.png",
  "k2-horizon-0-9b": "ifm.png",
  "nemotron-3-ultra-550b-a55b": "nvidia.svg",
  "nvidia-nemotron-3-nano-4b": "nvidia.svg",
  "gemma-4-e4b": "gemini.png",
  "gemma-4-26b-a4b": "gemini.png",

  // 2026-12-14：补上 12-04 之后新入选但漏映射的家族图标（此前线上显示首字母方块）。
  // 上海创智学院 Nex N3 破例收录，图标为官网内联 svg；Solar Mini 4.5（Upstage）无品牌标，仍走首字母兜底。
  "gpt-6-3-astra": "openai.png",
  "muse-ember-1-1": "meta.svg",
  "ling-3-2-flash": "inclusion-ai.png",
  "beam-2-0": "reflection.png",
  "nanbeige4-3-3b": "nanbeige.svg",
  "nex-n3-flash-preview": "nex.svg",
  // 2026-12-14 收录：Amazon Ergo 用 AWS 官网图标；百度 ERNIE 5.5 复用 ERNIE 家族六边形标。
  "amazon-ergo": "amazon.png",
  "ernie-5-5-flash-preview": "ernie-4-0-turbo.png",
};

/**
 * Agent 产品 logo：产品 id → /agent-logos/{file}
 * 与模型榜图标同一套规范：512×512 透明底、内容占画布 90%、白瓷片渲染。
 * 图标均取自各产品官网的官方 favicon / app icon，未做重绘。
 */
const AGENT_LOGO: Record<string, string> = {
  "claude-code": "claude-code.png",
  cursor: "cursor.png",
  "github-copilot": "github-copilot.png",
  codex: "codex.png",
  devin: "devin.png",
  trae: "trae.png",
  workbuddy: "workbuddy.png",
  chatgpt: "chatgpt.png",
  gemini: "gemini.png",
  coze: "coze.png",
  manus: "manus.png",
  windsurf: "windsurf.png",
  kiro: "kiro.png",
  augment: "augment.png",
  replit: "replit.png",
  bolt: "bolt.png",
  v0: "v0.png",
  warp: "warp.png",
  zed: "zed.png",
  notion: "notion.png",
  claude: "claude.png",
};

export function vendorSlug(vendor: string): string | null {
  return VENDOR_SLUG[vendor] ?? null;
}

/**
 * 产品 logo：从 /product-logos/{modelId}.png 加载，失败回退首字母方块。
 */
export function ProductLogo({
  modelId,
  modelName,
  size = 32,
  radius = 8,
  strict = false,
  kind = "model",
}: {
  modelId: string;
  modelName: string;
  size?: number;
  radius?: number;
  /** 兼容旧调用方保留：现在无映射一律用首字母方块，strict 不再改变行为 */
  strict?: boolean;
  /** model：模型榜图标（/product-logos）；agent：Agent 榜图标（/agent-logos） */
  kind?: "model" | "agent";
}) {
  const [error, setError] = useState(false);
  const isAgent = kind === "agent";
  const mapped = isAgent ? AGENT_LOGO[modelId] : MODEL_LOGO[modelId];
  const base = isAgent ? "/agent-logos" : "/product-logos";

  const src = mapped ? `${base}/${mapped}?v=${LOGO_VERSION}` : "";
  // 未映射的 id 直接渲染首字母方块：静态产物里 img 的 404 会在 hydration 之前完成，
  // onError 回退链不可靠（曾导致 Muse Wonder Full 长期显示碎图），所以不再猜 {modelId}.png。
  const showFallback = error || !mapped;

  if (showFallback) {
    return (
      <span
        style={{
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          width: size,
          height: size,
          borderRadius: radius,
          background: "var(--mr-primary)",
          color: "#fff",
          fontSize: Math.max(10, size * 0.32),
          fontWeight: 600,
          flex: "none",
        }}
      >
        {modelName.slice(0, 2).toUpperCase()}
      </span>
    );
  }

  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        width: size,
        height: size,
        flex: "none",
        /* 瓷片化：白底 + 发丝边框，深色卡片上不再是突兀的裸白底方块 */
        background: "#fff",
        border: "0.5px solid var(--mr-hairline)",
        borderRadius: radius,
        boxSizing: "border-box",
        /* 资源已统一归一化（内容占画布 90%），瓷片内边距收紧让视觉与其它图标一致 */
        padding: Math.max(1, size * 0.04),
      }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={src}
        alt={modelName}
        onError={() => setError(true)}
        style={{
          width: size * 0.84,
          height: size * 0.84,
          objectFit: "contain",
        }}
      />
    </span>
  );
}

/**
 * 厂商 logo：按 VENDOR_EXT 映射直接加载正确扩展名，失败回退另一种，再失败回退厂商文字首字母。
 */
export function VendorLogo({
  vendor,
  size = 48,
  radius = 8,
}: {
  vendor: string;
  size?: number;
  radius?: number;
}) {
  const [error, setError] = useState(false);
  const slug = vendorSlug(vendor);
  const [triedExt, setTriedExt] = useState<"png" | "svg" | null>(null);

  if (!slug || error) {
    return (
      <span
        style={{
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          width: size,
          height: size,
          borderRadius: radius,
          background: "var(--mr-card-2)",
          color: "var(--mr-text-3)",
          fontSize: Math.max(12, size * 0.35),
          fontWeight: 600,
          flex: "none",
        }}
      >
        {vendor.slice(0, 1)}
      </span>
    );
  }

  const primaryExt = VENDOR_EXT[slug] ?? "png";
  const ext = triedExt ?? primaryExt;
  const fallbackExt = primaryExt === "png" ? "svg" : "png";

  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        width: size,
        height: size,
        flex: "none",
        /* 瓷片化：白底 + 发丝边框，深色卡片上不再是突兀的裸白底方块 */
        background: "#fff",
        border: "0.5px solid var(--mr-hairline)",
        borderRadius: radius,
        boxSizing: "border-box",
        padding: Math.max(1, size * 0.04),
      }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={`/vendor-logos/${slug}.${ext}`}
        onError={() => {
          if (triedExt !== fallbackExt) {
            setTriedExt(fallbackExt);
          } else {
            setError(true);
          }
        }}
        alt={vendor}
        style={{
          width: size * 0.84,
          height: size * 0.84,
          objectFit: "contain",
        }}
      />
    </span>
  );
}
