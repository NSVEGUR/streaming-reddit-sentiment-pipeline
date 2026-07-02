"use client";

import { useState } from "react";
import { X, Plus, Settings2, Pencil, Trash2, Check } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useSetKeywords } from "@/hooks/use-queries";
import type { KeywordSummary, KeywordsResponse } from "@/lib/types";

const MAX_KEYWORDS = 50;

// Maps group index → CSS variable for consistent coloring
const GROUP_COLORS = [
  "var(--chart-1)",
  "var(--chart-2)",
  "var(--chart-3)",
  "var(--chart-4)",
  "var(--chart-5)",
  "oklch(0.7 0.15 300)",
  "oklch(0.7 0.15 30)",
];

function groupColor(groupName: string, allGroups: string[]): string {
  const idx = allGroups.indexOf(groupName);
  return GROUP_COLORS[idx % GROUP_COLORS.length];
}

interface KeywordManagerProps {
  data: KeywordsResponse | undefined;
}

export function KeywordManager({ data }: KeywordManagerProps) {
  const keywords: KeywordSummary[] = data?.keywords ?? [];
  const groups: Record<string, string[]> = data?.groups ?? {};
  const groupNames = Object.keys(groups);
  const activeKeywords = keywords.map((k) => k.keyword);

  const { mutate, isPending } = useSetKeywords();

  const [customDraft, setCustomDraft] = useState("");
  const [customGroup, setCustomGroup] = useState<string>("");
  const [renamingGroup, setRenamingGroup] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [newGroupDraft, setNewGroupDraft] = useState("");

  function saveKeywordsAndGroups(nextKeywords: string[], nextGroups: Record<string, string[]>) {
    mutate({ keywords: nextKeywords, groups: nextGroups });
  }

  function removeKeyword(kw: string) {
    const next = activeKeywords.filter((k) => k !== kw);
    if (next.length === 0) return;
    // Remove from group membership too
    const nextGroups = { ...groups };
    for (const g of Object.keys(nextGroups)) {
      nextGroups[g] = nextGroups[g].filter((k) => k !== kw);
    }
    saveKeywordsAndGroups(next, nextGroups);
  }

  function addKeyword(kw: string, targetGroup?: string) {
    if (!kw || activeKeywords.includes(kw)) return;
    if (activeKeywords.length >= MAX_KEYWORDS) return;
    const nextKeywords = [...activeKeywords, kw];
    const nextGroups = { ...groups };
    if (targetGroup && nextGroups[targetGroup]) {
      if (!nextGroups[targetGroup].includes(kw)) {
        nextGroups[targetGroup] = [...nextGroups[targetGroup], kw];
      }
    }
    saveKeywordsAndGroups(nextKeywords, nextGroups);
  }

  function createGroup() {
    const name = newGroupDraft.trim();
    if (!name || groups[name]) return;
    const nextGroups = { ...groups, [name]: [] };
    mutate({ keywords: activeKeywords, groups: nextGroups });
    setNewGroupDraft("");
  }

  function renameGroup(oldName: string, newName: string) {
    const trimmed = newName.trim();
    if (!trimmed || trimmed === oldName || groups[trimmed]) return;
    const nextGroups: Record<string, string[]> = {};
    for (const [g, kws] of Object.entries(groups)) {
      nextGroups[g === oldName ? trimmed : g] = kws;
    }
    mutate({ keywords: activeKeywords, groups: nextGroups });
    setRenamingGroup(null);
  }

  function deleteGroup(name: string) {
    const nextGroups = { ...groups };
    delete nextGroups[name];
    mutate({ keywords: activeKeywords, groups: nextGroups });
  }

  // Keywords organized by group for the main display
  const grouped: Array<{ group: string | null; keywords: string[] }> = [];
  const assignedKws = new Set<string>();
  for (const g of groupNames) {
    const gKws = activeKeywords.filter((kw) => groups[g]?.includes(kw));
    if (gKws.length > 0) {
      grouped.push({ group: g, keywords: gKws });
      gKws.forEach((k) => assignedKws.add(k));
    }
  }
  const ungrouped = activeKeywords.filter((kw) => !assignedKws.has(kw));
  if (ungrouped.length > 0) grouped.push({ group: null, keywords: ungrouped });

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium">Active Keywords</p>
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground tabular-nums">
            {activeKeywords.length}/{MAX_KEYWORDS}
          </span>
          <Sheet>
            <SheetTrigger asChild>
              <Button variant="outline" size="sm" className="h-7 gap-1.5 text-xs">
                <Settings2 className="h-3.5 w-3.5" />
                Manage
              </Button>
            </SheetTrigger>
            <SheetContent className="w-[420px] sm:w-[480px] flex flex-col">
              <SheetHeader>
                <SheetTitle>Keyword & Group Manager</SheetTitle>
              </SheetHeader>
              <Tabs defaultValue="keywords" className="flex-1 flex flex-col mt-4">
                <TabsList className="grid grid-cols-2">
                  <TabsTrigger value="keywords">Keywords</TabsTrigger>
                  <TabsTrigger value="groups">Groups</TabsTrigger>
                </TabsList>

                {/* ── Keywords tab ── */}
                <TabsContent value="keywords" className="flex-1 flex flex-col gap-4 mt-4">
                  <ScrollArea className="flex-1 pr-1">
                    <div className="space-y-4">
                      {groupNames.map((g) => {
                        const inactive = (groups[g] ?? []).filter((kw) => !activeKeywords.includes(kw));
                        if (inactive.length === 0) return null;
                        return (
                          <div key={g}>
                            <p className="text-xs font-semibold text-muted-foreground mb-2 uppercase tracking-wide">
                              {g} · quick add
                            </p>
                            <div className="flex flex-wrap gap-1.5">
                              {inactive.map((kw) => (
                                <button
                                  key={kw}
                                  onClick={() => addKeyword(kw, g)}
                                  disabled={isPending || activeKeywords.length >= MAX_KEYWORDS}
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs border border-dashed border-muted-foreground/40 hover:border-primary hover:bg-primary/5 transition-colors disabled:opacity-40"
                                >
                                  <Plus className="h-2.5 w-2.5" />
                                  {kw}
                                </button>
                              ))}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </ScrollArea>
                  <div className="border-t pt-3 space-y-2">
                    <p className="text-xs text-muted-foreground font-medium">Add custom keyword</p>
                    <div className="flex gap-2">
                      <Input
                        placeholder="keyword…"
                        value={customDraft}
                        onChange={(e) => setCustomDraft(e.target.value)}
                        onKeyDown={(e) => e.key === "Enter" && (addKeyword(customDraft.trim(), customGroup), setCustomDraft(""))}
                        className="h-8 text-sm flex-1"
                        disabled={isPending || activeKeywords.length >= MAX_KEYWORDS}
                      />
                      <select
                        value={customGroup}
                        onChange={(e) => setCustomGroup(e.target.value)}
                        className="h-8 text-xs rounded-md border border-input bg-background px-2 text-muted-foreground"
                        disabled={isPending}
                      >
                        <option value="">No group</option>
                        {groupNames.map((g) => <option key={g} value={g}>{g}</option>)}
                      </select>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => { addKeyword(customDraft.trim(), customGroup); setCustomDraft(""); }}
                        disabled={isPending || !customDraft.trim() || activeKeywords.length >= MAX_KEYWORDS}
                        className="h-8 px-2"
                      >
                        <Plus className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                </TabsContent>

                {/* ── Groups tab ── */}
                <TabsContent value="groups" className="flex-1 flex flex-col gap-4 mt-4">
                  <ScrollArea className="flex-1 pr-1">
                    <div className="space-y-3">
                      {groupNames.map((g, gi) => (
                        <div key={g} className="rounded-lg border p-3 space-y-2">
                          <div className="flex items-center gap-2">
                            <span
                              className="w-2.5 h-2.5 rounded-full shrink-0"
                              style={{ backgroundColor: GROUP_COLORS[gi % GROUP_COLORS.length] }}
                            />
                            {renamingGroup === g ? (
                              <div className="flex items-center gap-1 flex-1">
                                <Input
                                  value={renameDraft}
                                  onChange={(e) => setRenameDraft(e.target.value)}
                                  onKeyDown={(e) => e.key === "Enter" && renameGroup(g, renameDraft)}
                                  className="h-6 text-xs flex-1"
                                  autoFocus
                                />
                                <button onClick={() => renameGroup(g, renameDraft)} className="text-primary hover:opacity-80">
                                  <Check className="h-3.5 w-3.5" />
                                </button>
                              </div>
                            ) : (
                              <span className="text-sm font-medium flex-1">{g}</span>
                            )}
                            <button
                              onClick={() => { setRenamingGroup(g); setRenameDraft(g); }}
                              className="text-muted-foreground hover:text-foreground"
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </button>
                            <button
                              onClick={() => deleteGroup(g)}
                              className="text-muted-foreground hover:text-destructive"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                          {activeKeywords.filter((kw) => groups[g]?.includes(kw)).length > 0 && (
                            <div className="flex flex-wrap gap-1">
                              {activeKeywords.filter((kw) => groups[g]?.includes(kw)).map((kw) => (
                                <Badge key={kw} variant="secondary" className="text-xs py-0 px-1.5">
                                  {kw}
                                </Badge>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </ScrollArea>
                  <div className="border-t pt-3 space-y-2">
                    <p className="text-xs text-muted-foreground font-medium">Create new group</p>
                    <div className="flex gap-2">
                      <Input
                        placeholder="Group name…"
                        value={newGroupDraft}
                        onChange={(e) => setNewGroupDraft(e.target.value)}
                        onKeyDown={(e) => e.key === "Enter" && createGroup()}
                        className="h-8 text-sm flex-1"
                        disabled={isPending}
                      />
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={createGroup}
                        disabled={isPending || !newGroupDraft.trim() || !!groups[newGroupDraft.trim()]}
                        className="h-8 px-2"
                      >
                        <Plus className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>
                </TabsContent>
              </Tabs>
            </SheetContent>
          </Sheet>
        </div>
      </div>

      {/* Grouped chips display */}
      <ScrollArea className="max-h-64">
        <div className="space-y-2 pr-1">
          {grouped.map(({ group, keywords: gKws }) => (
            <div key={group ?? "__ungrouped"}>
              {group && (
                <p
                  className="text-[10px] font-semibold uppercase tracking-wide mb-1"
                  style={{ color: groupColor(group, groupNames) }}
                >
                  {group}
                </p>
              )}
              {!group && <p className="text-[10px] font-semibold uppercase tracking-wide mb-1 text-muted-foreground">Ungrouped</p>}
              <div className="flex flex-wrap gap-1.5">
                {gKws.map((kw) => (
                  <Badge
                    key={kw}
                    variant="secondary"
                    className="gap-1 py-0.5 pl-2 pr-1 text-xs"
                    style={group ? { borderColor: groupColor(group, groupNames) + "60" } : undefined}
                  >
                    {kw}
                    <button
                      onClick={() => removeKeyword(kw)}
                      disabled={isPending || activeKeywords.length <= 1}
                      className="ml-0.5 rounded-sm opacity-60 hover:opacity-100 disabled:opacity-20"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </Badge>
                ))}
              </div>
            </div>
          ))}
        </div>
      </ScrollArea>
    </div>
  );
}
