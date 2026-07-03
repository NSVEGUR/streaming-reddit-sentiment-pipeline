"use client";
import { useEffect, useState } from "react";

export type ColorTheme = "ocean" | "sunset" | "forest";

export const COLOR_THEMES = [
  { id: "ocean"  as ColorTheme, label: "Ocean",  swatches: ["#2a78d6", "#1baf7a", "#eda100"] },
  { id: "sunset" as ColorTheme, label: "Sunset", swatches: ["#eb6834", "#e87ba4", "#e34948"] },
  { id: "forest" as ColorTheme, label: "Forest", swatches: ["#008300", "#4a3aa7", "#e34948"] },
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
