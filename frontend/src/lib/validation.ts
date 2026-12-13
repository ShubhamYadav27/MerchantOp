export const MAX_INT32 = 2_147_483_647;
export const DEFAULT_LOW_STOCK_THRESHOLD = 5;
export const MIN_LOW_STOCK_THRESHOLD = 0;
export const MAX_LOW_STOCK_THRESHOLD = 100;
export const MAX_PAGE_NUMBER = 10_000;

export function parsePositiveIntId(raw: string | undefined | null): number | null {
  if (!raw || typeof raw !== "string") {
    return null;
  }
  const trimmed = raw.trim();
  if (!/^[1-9]\d{0,9}$/.test(trimmed)) {
    return null;
  }
  const parsed = Number(trimmed);
  if (!Number.isSafeInteger(parsed) || parsed < 1 || parsed > MAX_INT32) {
    return null;
  }
  return parsed;
}

export function parsePageParam(raw: string | undefined | null): number {
  if (!raw || typeof raw !== "string") {
    return 1;
  }
  const trimmed = raw.trim();
  if (!/^\d+$/.test(trimmed)) {
    return 1;
  }
  const parsed = Number(trimmed);
  if (!Number.isSafeInteger(parsed) || parsed < 1) {
    return 1;
  }
  return Math.min(parsed, MAX_PAGE_NUMBER);
}

export function parseThresholdParam(
  raw: string | undefined | null,
  defaultValue: number = DEFAULT_LOW_STOCK_THRESHOLD
): number {
  if (!raw || typeof raw !== "string") {
    return defaultValue;
  }
  const trimmed = raw.trim();
  if (!/^-?\d+$/.test(trimmed)) {
    return defaultValue;
  }
  const parsed = Number(trimmed);
  if (!Number.isSafeInteger(parsed)) {
    return defaultValue;
  }
  if (parsed < MIN_LOW_STOCK_THRESHOLD) {
    return MIN_LOW_STOCK_THRESHOLD;
  }
  if (parsed > MAX_LOW_STOCK_THRESHOLD) {
    return MAX_LOW_STOCK_THRESHOLD;
  }
  return parsed;
}

export function clampThreshold(value: number): number {
  if (!Number.isFinite(value)) {
    return DEFAULT_LOW_STOCK_THRESHOLD;
  }
  const floored = Math.trunc(value);
  if (floored < MIN_LOW_STOCK_THRESHOLD) {
    return MIN_LOW_STOCK_THRESHOLD;
  }
  if (floored > MAX_LOW_STOCK_THRESHOLD) {
    return MAX_LOW_STOCK_THRESHOLD;
  }
  return floored;
}

export function formatNullableDate(
  iso: string | null | undefined,
  mode: "date" | "datetime" = "datetime"
): string {
  if (!iso || typeof iso !== "string") {
    return "—";
  }
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return "—";
  }
  return mode === "date" ? parsed.toLocaleDateString() : parsed.toLocaleString();
}
