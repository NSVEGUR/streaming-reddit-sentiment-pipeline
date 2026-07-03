// Single source of truth for chart color roles (categorical identity vs.
// sentiment polarity). Theme (Ocean/Sunset/Forest) reorders which hue sits in
// which categorical slot via the CSS vars below — the roles here never change.

// Categorical: series/group identity. Fixed slot order, 8 hues wide.
// `--chart-N` values are re-pointed per active `.palette-*` theme class in
// globals.css; this array just names the slots in order.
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

// Sentiment polarity (0-100 positive %): a diverging blue<->red scale with a
// neutral gray midpoint at 50%, fixed across all themes since it's a
// semantic, not decorative, encoding (mirrors how status colors are fixed).
export function sentimentColor(pct: number): string {
  const clamped = Math.max(0, Math.min(100, pct));
  if (clamped >= 50) {
    const t = (clamped - 50) * 2;
    return `color-mix(in oklch, var(--sentiment-positive) ${t}%, var(--sentiment-neutral))`;
  }
  const t = (50 - clamped) * 2;
  return `color-mix(in oklch, var(--sentiment-negative) ${t}%, var(--sentiment-neutral))`;
}

// Same diverging poles as sentimentColor, but mixed toward a fixed dark
// anchor instead of the theme-aware neutral - for solid tiles that always
// carry light/white text regardless of the app's light/dark mode (e.g. the
// group heatmap), where mixing toward a light neutral would break contrast.
export function sentimentTileColor(pct: number): string {
  const clamped = Math.max(0, Math.min(100, pct));
  if (clamped >= 50) {
    const t = Math.max(15, (clamped - 50) * 2);
    return `color-mix(in oklch, var(--sentiment-positive) ${t}%, oklch(0.22 0 0))`;
  }
  const t = Math.max(15, (50 - clamped) * 2);
  return `color-mix(in oklch, var(--sentiment-negative) ${t}%, oklch(0.22 0 0))`;
}

// Plain magnitude (no polarity) bars, e.g. comment volume - always the
// active theme's primary categorical hue (slot 1), never sentiment-colored.
export const VOLUME_BAR_COLOR = "var(--chart-1)";

// A ramp of shades of the theme's primary hue (--chart-1) instead of
// distinct categorical hues - for charts where slices are already
// distinguished another way (labels, borders, gaps) and a single-color
// "family" look reads better than a multi-hue palette, e.g. a small pie
// with few slices. Lightest slice never goes fully transparent.
export function monochromeShades(count: number): string[] {
  return Array.from({ length: Math.max(count, 1) }, (_, i) => {
    const t = count <= 1 ? 100 : 100 - (i * 70) / (count - 1);
    return `color-mix(in oklch, var(--chart-1) ${t}%, var(--card))`;
  });
}
