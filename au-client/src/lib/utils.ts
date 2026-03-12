export function currency(value: number): string {
  return `$${Math.round(value || 0).toLocaleString()}`;
}

export function titleize(value: string): string {
  return String(value || "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (m) => m.toUpperCase());
}

export function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

export function groupBy<T>(items: T[], fn: (item: T) => string): Record<string, T[]> {
  return items.reduce<Record<string, T[]>>((acc, item) => {
    const key = fn(item);
    acc[key] = acc[key] || [];
    acc[key].push(item);
    return acc;
  }, {});
}

export function arrayRange(count: number): number[] {
  return Array.from({ length: count }, (_, i) => i);
}
