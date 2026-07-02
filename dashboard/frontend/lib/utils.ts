import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function sentimentBg(pct: number): string {
  if (pct >= 60) return "bg-emerald-500";
  if (pct >= 45) return "bg-yellow-500";
  return "bg-red-500";
}

export function sentimentBadgeClass(pct: number): string {
  if (pct >= 60)
    return "bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 border-emerald-500/30";
  if (pct >= 45)
    return "bg-yellow-500/20 text-yellow-600 dark:text-yellow-400 border-yellow-500/30";
  return "bg-red-500/20 text-red-600 dark:text-red-400 border-red-500/30";
}

export function senColor(s: number): string {
  const t = Math.max(0, Math.min(100, s)) / 100;
  const lerp = (a: number, b: number, x: number) =>
    Math.round(a + (b - a) * x);
  const hex = (r: number, g: number, b: number) =>
    "#" +
    [r, g, b]
      .map((v) => Math.max(0, Math.min(255, v)).toString(16).padStart(2, "0"))
      .join("");
  if (t < 0.5) {
    const u = t / 0.5;
    return hex(lerp(0xdb, 0x6e, u), lerp(0x6b, 0x76, u), lerp(0x5c, 0x88, u));
  }
  const u = (t - 0.5) / 0.5;
  return hex(lerp(0x6e, 0x53, u), lerp(0x76, 0xb0, u), lerp(0x88, 0x86, u));
}

export function decodeHtmlEntities(text: string): string {
  return text
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'");
}
