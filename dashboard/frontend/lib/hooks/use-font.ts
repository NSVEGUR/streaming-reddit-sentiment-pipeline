"use client";
import { useEffect, useState } from "react";

export type FontChoice = "sans" | "serif" | "mono";

export const FONTS = [
  { id: "sans"  as FontChoice, label: "Sans",  description: "Geist Sans" },
  { id: "serif" as FontChoice, label: "Serif", description: "Noto Serif" },
  { id: "mono"  as FontChoice, label: "Mono",  description: "JetBrains Mono" },
] as const;

const STORAGE_KEY = "dashboard-font";
const DEFAULT: FontChoice = "sans";

function applyFont(font: FontChoice) {
  const el = document.documentElement;
  FONTS.forEach((f) => el.classList.remove(`font-choice-${f.id}`));
  el.classList.add(`font-choice-${font}`);
}

export function useFont() {
  const [font, setFontState] = useState<FontChoice>(DEFAULT);

  useEffect(() => {
    const stored = localStorage.getItem(STORAGE_KEY) as FontChoice | null;
    const choice = stored && FONTS.find((f) => f.id === stored) ? stored : DEFAULT;
    applyFont(choice);
    setFontState(choice);
  }, []);

  function setFont(choice: FontChoice) {
    applyFont(choice);
    setFontState(choice);
    localStorage.setItem(STORAGE_KEY, choice);
  }

  return { font, setFont };
}
