// UI 展示层数据（AUTO-GENERATED：data-pipeline/scripts/gen-ui-models.py 从 AA 真实抓取生成）。
// 前端页面与 /api/* 统一从这里取数；原型期的 SEED_MODELS / SEED_NEWS / SEED_BENCHMARKS 已删除。
import type { UIModelRecord, UINewsItem } from "./types";

// 缺图标映射的模型由 gen-ui-models.py 每日输出到巡检日志；grok-4-7 为已知无官方图标源的例外（保留首字母方块）。
export const UI_MODELS: UIModelRecord[] = [
];



/** 按 id 查 UI 模型（详情页用） */
export const getUIModel = (id: string): UIModelRecord | undefined =>
  UI_MODELS.find((m) => m.id === id);

