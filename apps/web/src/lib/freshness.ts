import { UI_MODELS } from "./seed-data";

/**
 * 「30 天内新发布」判定。
 *
 * 基准日不能取 Date.now()：页面是静态导出，服务端渲染与客户端水合会算出不同的 now，
 * 导致同一张卡片在两边的徽章状态不一致（hydration mismatch）。这里取数据本身的
 * 最后核对日（各模型 priceUpdatedAt 的最大值）作为基准日，纯函数、可复现。
 */
export const NEW_WINDOW_DAYS = 30;

export const DATA_AS_OF: string =
  UI_MODELS.map((m) => m.priceUpdatedAt)
    .filter((d): d is string => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d))
    .sort()
    .pop() ?? "";

function toUtcMs(date: string): number | null {
  const t = Date.parse(`${date}T00:00:00Z`);
  return Number.isNaN(t) ? null : t;
}

/** 距基准日已发布天数。缺日期返回 null；发布日期晚于基准日按 0 计（当次抓取刚到的新模型）。 */
export function daysSinceRelease(releaseDate?: string | null): number | null {
  if (!releaseDate) return null;
  const released = toUtcMs(releaseDate);
  const base = toUtcMs(DATA_AS_OF);
  if (released === null || base === null) return null;
  return Math.max(0, Math.round((base - released) / 86_400_000));
}

export function isNewRelease(
  releaseDate?: string | null,
  days: number = NEW_WINDOW_DAYS,
): boolean {
  const d = daysSinceRelease(releaseDate);
  return d !== null && d <= days;
}

/** 当前榜单里处于「新发布」窗口的模型数，供首页副标题与筛选提示复用。 */
export const NEW_MODEL_COUNT = UI_MODELS.filter((m) => isNewRelease(m.releaseDate)).length;
