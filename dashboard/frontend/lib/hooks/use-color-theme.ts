"use client";
import { useEffect, useState } from "react";

export type ColorTheme =
  | "ocean"
  | "sunset"
  | "forest"
  | "aurora"
  | "liquid";

export const COLOR_THEMES = [
  { id: "ocean"  as ColorTheme, label: "Ocean",  swatches: ["#60a5fa", "#3b82f6", "#1d4ed8"] },
  { id: "sunset" as ColorTheme, label: "Sunset", swatches: ["#fbbf24", "#f97316", "#fb7185"] },
  { id: "forest" as ColorTheme, label: "Forest", swatches: ["#10b981", "#14b8a6", "#84cc16"] },
  { id: "aurora" as ColorTheme, label: "Aurora", swatches: ["#a78bfa", "#22d3ee", "#34d399"] },
  { id: "liquid" as ColorTheme, label: "Liquid", swatches: ["#00d4cc", "#6677ff", "#cc44ee"] },
] as const;

const STORAGE_KEY = "dashboard-palette";
const DEFAULT: ColorTheme = "ocean";

function applyPalette(theme: ColorTheme) {
  const el = document.documentElement;
  COLOR_THEMES.forEach((t) => el.classList.remove(`palette-${t.id}`));
  el.classList.add(`palette-${theme}`);
}

export function useColorTheme() {
  const [colorTheme, setColorThemeState] = useState<ColorTheme>(DEFAULT);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
    const stored = localStorage.getItem(STORAGE_KEY) as ColorTheme | null;
    const theme =
      stored && COLOR_THEMES.find((t) => t.id === stored) ? stored : DEFAULT;
    applyPalette(theme);
    setColorThemeState(theme);
  }, []);

  function setColorTheme(theme: ColorTheme) {
    applyPalette(theme);
    setColorThemeState(theme);
    localStorage.setItem(STORAGE_KEY, theme);
  }

  return { colorTheme, setColorTheme, mounted };
}
