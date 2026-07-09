export const CATEGORICAL: string[] = [
  "var(--chart-1)",
  "var(--chart-2)",
  "var(--chart-3)",
  "var(--chart-4)",
  "var(--chart-5)",
  "var(--chart-6)",
  "var(--chart-7)",
  "var(--chart-8)",
];

export function groupColor(groupName: string, allGroups: string[]): string {
  const idx = allGroups.indexOf(groupName);
  return CATEGORICAL[idx % CATEGORICAL.length];
}

export function sentimentColor(pct: number): string {
  const clamped = Math.max(0, Math.min(100, pct));
  if (clamped >= 50) {
    const t = (clamped - 50) * 2;
    return `color-mix(in oklch, var(--sentiment-positive) ${t}%, var(--sentiment-neutral))`;
  }
  const t = (50 - clamped) * 2;
  return `color-mix(in oklch, var(--sentiment-negative) ${t}%, var(--sentiment-neutral))`;
}

export function sentimentTileColor(pct: number): string {
  const clamped = Math.max(0, Math.min(100, pct));
  if (clamped >= 50) {
    const t = Math.max(15, (clamped - 50) * 2);
    return `color-mix(in oklch, var(--sentiment-positive) ${t}%, oklch(0.22 0 0))`;
  }
  const t = Math.max(15, (50 - clamped) * 2);
  return `color-mix(in oklch, var(--sentiment-negative) ${t}%, oklch(0.22 0 0))`;
}

export const VOLUME_BAR_COLOR = "var(--chart-1)";

export function monochromeShades(count: number): string[] {
  return Array.from({ length: Math.max(count, 1) }, (_, i) => {
    const t = count <= 1 ? 100 : 100 - (i * 70) / (count - 1);
    return `color-mix(in oklch, var(--chart-1) ${t}%, var(--card))`;
  });
}
