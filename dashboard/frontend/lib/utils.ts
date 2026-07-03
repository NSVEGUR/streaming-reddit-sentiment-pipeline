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

export function decodeHtmlEntities(text: string): string {
  return text
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'");
}
