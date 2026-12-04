/**
 * 已更名/退榜模型 id → 继任模型 id。
 *
 * 背景：UI_MODELS 每日由 AA 榜单重新生成，AA 给模型换 slug（例如加了参数量后缀，
 * 或去掉 preview 后缀）后，站内旧详情页链接会 404。这里只收录「同一个模型换了 id」
 * 的情况，命中后做永久重定向（308）到继任页；跨代际的替换（如 Qwen3.8 Max → Qwen4 Max）
 * 不做跳转，避免把用户引到不同代的模型页。
 *
 * 新增一条时，同步在 deploy/health-check.sh 的「历史链接跳转」段落加断言。
 */
export const LEGACY_MODEL_IDS: Record<string, string> = {
  "gpt-6-astra": "gpt-6-2-astra",
  "gpt-6-1-sol": "gpt-6-2-sol",
  "step-5-preview": "step-5",
  "nemotron-3-ultra": "nemotron-3-ultra-550b-a55b",
  "nemotron-3-nano-4b": "nvidia-nemotron-3-nano-4b",
};

export function legacyModelTarget(id: string): string | undefined {
  return LEGACY_MODEL_IDS[id];
}
