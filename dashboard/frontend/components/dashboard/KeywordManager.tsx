"use client";

import { useState } from "react";
import { X, Plus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useSetKeywords } from "@/hooks/use-queries";
import type { KeywordSummary } from "@/lib/types";

interface KeywordManagerProps {
  keywords: KeywordSummary[];
}

export function KeywordManager({ keywords }: KeywordManagerProps) {
  const [draft, setDraft] = useState("");
  const { mutate, isPending } = useSetKeywords();

  const activeKeywords = keywords.map((k) => k.keyword);

  function remove(keyword: string) {
    const next = activeKeywords.filter((k) => k !== keyword);
    if (next.length === 0) return;
    mutate(next);
  }

  function add() {
    const kw = draft.trim();
    if (!kw || activeKeywords.includes(kw)) {
      setDraft("");
      return;
    }
    if (activeKeywords.length >= 10) return;
    mutate([...activeKeywords, kw]);
    setDraft("");
  }

  return (
    <div className="space-y-3">
      <p className="text-sm font-medium">Keyword Manager</p>
      <div className="flex flex-wrap gap-2">
        {activeKeywords.map((kw) => (
          <Badge
            key={kw}
            variant="secondary"
            className="gap-1 pr-1 pl-2 py-1 text-sm"
          >
            {kw}
            <button
              onClick={() => remove(kw)}
              disabled={isPending || activeKeywords.length <= 1}
              className="ml-0.5 rounded-sm opacity-70 hover:opacity-100 disabled:opacity-30"
            >
              <X className="h-3 w-3" />
            </button>
          </Badge>
        ))}
      </div>
      <div className="flex gap-2 max-w-xs">
        <Input
          placeholder="Add keyword…"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && add()}
          disabled={isPending || activeKeywords.length >= 10}
          className="h-8 text-sm"
        />
        <Button
          size="sm"
          variant="outline"
          onClick={add}
          disabled={isPending || !draft.trim() || activeKeywords.length >= 10}
          className="h-8 px-2"
        >
          <Plus className="h-3.5 w-3.5" />
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        {activeKeywords.length}/10 keywords · click a keyword row to deep-dive
      </p>
    </div>
  );
}
