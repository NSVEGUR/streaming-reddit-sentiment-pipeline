"use client";

import { useState } from "react";
import { Settings2, X, Pencil, Trash2, Check, ChevronDown } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import {
  Drawer,
  DrawerContent,
  DrawerHeader,
  DrawerTitle,
  DrawerTrigger,
} from "@/components/ui/drawer";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useSetKeywords } from "@/hooks/use-queries";
import { useIsMobile } from "@/hooks/use-mobile";
import type { KeywordSummary, KeywordsResponse } from "@/lib/types";
import { CATEGORICAL as GROUP_COLORS, groupColor } from "@/lib/chart-colors";

const MAX_KEYWORDS = 50;

interface KeywordManagerProps {
  data: KeywordsResponse | undefined;
  variant?: "outline" | "default";
  size?: "sm" | "default";
}

export function KeywordManager({
  data,
  variant = "outline",
  size = "sm",
}: KeywordManagerProps) {
  const keywords: KeywordSummary[] = data?.keywords ?? [];
  const groups: Record<string, string[]> = data?.groups ?? {};
  const groupNames = Object.keys(groups);
  const activeKeywords = keywords.map((k) => k.keyword);

  const { mutate, isPending } = useSetKeywords();
  const isMobile = useIsMobile();

  const [customDraft, setCustomDraft] = useState("");
  const [customGroup, setCustomGroup] = useState<string>("");
  const [renamingGroup, setRenamingGroup] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [newGroupDraft, setNewGroupDraft] = useState("");

  function saveKeywordsAndGroups(
    nextKeywords: string[],
    nextGroups: Record<string, string[]>,
  ) {
    mutate({ keywords: nextKeywords, groups: nextGroups });
  }

  function removeKeyword(kw: string) {
    if (activeKeywords.length <= 1) return;
    const next = activeKeywords.filter((k) => k !== kw);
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
    if (
      targetGroup &&
      nextGroups[targetGroup] &&
      !nextGroups[targetGroup].includes(kw)
    ) {
      nextGroups[targetGroup] = [...nextGroups[targetGroup], kw];
    }
    saveKeywordsAndGroups(nextKeywords, nextGroups);
  }

  function createGroup() {
    const name = newGroupDraft.trim();
    if (!name || groups[name]) return;
    mutate({ keywords: activeKeywords, groups: { ...groups, [name]: [] } });
    setNewGroupDraft("");
  }

  function renameGroup(oldName: string, newName: string) {
    const trimmed = newName.trim();
    if (trimmed && trimmed !== oldName && !groups[trimmed]) {
      const nextGroups: Record<string, string[]> = {};
      for (const [g, kws] of Object.entries(groups)) {
        nextGroups[g === oldName ? trimmed : g] = kws;
      }
      mutate({ keywords: activeKeywords, groups: nextGroups });
    }
    setRenamingGroup(null);
  }

  function deleteGroup(name: string) {
    const nextGroups = { ...groups };
    delete nextGroups[name];
    mutate({ keywords: activeKeywords, groups: nextGroups });
  }

  function addKeywordToGroup(group: string, kw: string) {
    if (!kw || groups[group]?.includes(kw)) return;
    const nextGroups = { ...groups, [group]: [...(groups[group] ?? []), kw] };
    mutate({ keywords: activeKeywords, groups: nextGroups });
  }

  function removeKeywordFromGroup(group: string, kw: string) {
    const nextGroups = {
      ...groups,
      [group]: (groups[group] ?? []).filter((k) => k !== kw),
    };
    mutate({ keywords: activeKeywords, groups: nextGroups });
  }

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

  const triggerButton = (
    <Button
      variant={variant}
      size={size}
      className={size === "sm" ? "h-7 gap-1.5 text-xs" : "gap-2"}
    >
      <Settings2 className={size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4"} />
      Manage Keywords
    </Button>
  );

  const managerBody = (
        <Tabs defaultValue="keywords">
          <TabsList>
            <TabsTrigger value="keywords">
              Keywords
              <span className="ml-2 text-xs text-muted-foreground tabular-nums">
                {activeKeywords.length}/{MAX_KEYWORDS}
              </span>
            </TabsTrigger>
            <TabsTrigger value="groups">
              Groups
              <span className="ml-2 text-xs text-muted-foreground tabular-nums">
                {groupNames.length}
              </span>
            </TabsTrigger>
          </TabsList>

          <TabsContent value="keywords" className="space-y-4 mt-4">
            <p className="text-xs text-muted-foreground -mt-1">
              Removing a keyword here stops tracking it entirely. It is no
              longer scored live or backfilled.
            </p>
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">Active keywords</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                {grouped.map(({ group, keywords: gKws }) => (
                  <div key={group ?? "__ungrouped"}>
                    {group ? (
                      <p
                        className="text-xs font-semibold uppercase tracking-wider mb-2"
                        style={{ color: groupColor(group, groupNames) }}
                      >
                        {group}
                      </p>
                    ) : (
                      <p className="text-xs font-semibold uppercase tracking-wider mb-2 text-muted-foreground">
                        Ungrouped
                      </p>
                    )}
                    <div className="flex flex-wrap gap-2">
                      {gKws.map((kw) => (
                        <Badge
                          key={kw}
                          variant="secondary"
                          className="gap-1.5 py-1 pl-3 pr-2 text-sm"
                        >
                          {kw}
                          <button
                            onClick={() => removeKeyword(kw)}
                            disabled={isPending || activeKeywords.length <= 1}
                            className="rounded-sm opacity-50 hover:opacity-100 disabled:opacity-20 transition-opacity"
                          >
                            <X className="h-3 w-3" />
                          </button>
                        </Badge>
                      ))}
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">Add custom keyword</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex flex-col sm:flex-row gap-2">
                  <Input
                    placeholder="e.g. OpenAI"
                    value={customDraft}
                    onChange={(e) => setCustomDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        addKeyword(customDraft.trim(), customGroup);
                        setCustomDraft("");
                      }
                    }}
                    className="flex-1 min-w-0"
                    disabled={
                      isPending || activeKeywords.length >= MAX_KEYWORDS
                    }
                  />
                  <div className="flex gap-2">
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button
                          variant="outline"
                          size="sm"
                          className="gap-1.5 h-9 flex-1 sm:flex-none min-w-0 text-sm text-muted-foreground"
                          disabled={isPending}
                        >
                          <span className="truncate">
                            {customGroup || "No group"}
                          </span>
                          <ChevronDown className="h-3.5 w-3.5 shrink-0" />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end" className="w-44">
                        <DropdownMenuItem
                          onClick={() => setCustomGroup("")}
                          className={`text-sm cursor-pointer${customGroup === "" ? " bg-accent" : ""}`}
                        >
                          No group
                        </DropdownMenuItem>
                        {groupNames.map((g) => (
                          <DropdownMenuItem
                            key={g}
                            onClick={() => setCustomGroup(g)}
                            className={`text-sm cursor-pointer${customGroup === g ? " bg-accent" : ""}`}
                          >
                            {g}
                          </DropdownMenuItem>
                        ))}
                      </DropdownMenuContent>
                    </DropdownMenu>
                    <Button
                      onClick={() => {
                        addKeyword(customDraft.trim(), customGroup);
                        setCustomDraft("");
                      }}
                      disabled={
                        isPending ||
                        !customDraft.trim() ||
                        activeKeywords.length >= MAX_KEYWORDS
                      }
                    >
                      Add
                    </Button>
                  </div>
                </div>
                {activeKeywords.length >= MAX_KEYWORDS && (
                  <p className="text-xs text-destructive mt-2">
                    Keyword limit reached ({MAX_KEYWORDS}).
                  </p>
                )}
              </CardContent>
            </Card>
          </TabsContent>

          <TabsContent value="groups" className="space-y-4 mt-4">
            <p className="text-xs text-muted-foreground -mt-1">
              Groups are just for organizing and comparing keywords you are
              already tracking. Adding or removing a keyword from a group only
              reshuffles it, it keeps being tracked either way.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {groupNames.map((g, gi) => (
                <Card
                  key={g}
                  style={{
                    borderLeft: `3px solid ${GROUP_COLORS[gi % GROUP_COLORS.length]}`,
                  }}
                >
                  <CardContent className="pt-4 space-y-3">
                    <div className="flex items-center gap-2">
                      <span
                        className="w-2.5 h-2.5 rounded-full shrink-0"
                        style={{
                          backgroundColor:
                            GROUP_COLORS[gi % GROUP_COLORS.length],
                        }}
                      />
                      {renamingGroup === g ? (
                        <div className="flex items-center gap-1.5 flex-1">
                          <Input
                            value={renameDraft}
                            onChange={(e) => setRenameDraft(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") renameGroup(g, renameDraft);
                              if (e.key === "Escape") setRenamingGroup(null);
                            }}
                            onBlur={() => renameGroup(g, renameDraft)}
                            className="h-7 text-sm flex-1"
                            autoFocus
                          />
                          <button
                            onMouseDown={(e) => e.preventDefault()}
                            onClick={() => renameGroup(g, renameDraft)}
                            className="text-primary hover:opacity-70"
                          >
                            <Check className="h-4 w-4" />
                          </button>
                        </div>
                      ) : (
                        <span className="font-medium flex-1">{g}</span>
                      )}
                      <button
                        onClick={() => {
                          setRenamingGroup(g);
                          setRenameDraft(g);
                        }}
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
                    <div className="flex flex-wrap gap-1.5">
                      {(groups[g] ?? []).map((kw) => (
                        <Badge
                          key={kw}
                          variant="secondary"
                          className="gap-1 pr-1.5 text-xs"
                        >
                          {kw}
                          <button
                            onClick={() => removeKeywordFromGroup(g, kw)}
                            disabled={isPending}
                            className="rounded-sm opacity-50 hover:opacity-100 disabled:opacity-20 transition-opacity"
                          >
                            <X className="h-2.5 w-2.5" />
                          </button>
                        </Badge>
                      ))}
                      {(groups[g] ?? []).length === 0 && (
                        <span className="text-xs text-muted-foreground italic">
                          Empty group
                        </span>
                      )}
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-xs text-muted-foreground">
                        {(groups[g] ?? []).length}{" "}
                        {(groups[g] ?? []).length === 1
                          ? "keyword"
                          : "keywords"}
                      </p>
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button
                            variant="outline"
                            size="sm"
                            className="h-6 gap-1 px-2 text-xs"
                            disabled={
                              isPending ||
                              activeKeywords.every((kw) =>
                                groups[g]?.includes(kw),
                              )
                            }
                          >
                            + Add keyword
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent
                          align="end"
                          className="w-44 max-h-64 overflow-y-auto"
                        >
                          {activeKeywords
                            .filter((kw) => !groups[g]?.includes(kw))
                            .map((kw) => (
                              <DropdownMenuItem
                                key={kw}
                                onClick={() => addKeywordToGroup(g, kw)}
                                className="text-sm cursor-pointer"
                              >
                                {kw}
                              </DropdownMenuItem>
                            ))}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  </CardContent>
                </Card>
              ))}

              {ungrouped.length > 0 && (
                <Card className="border-dashed">
                  <CardContent className="pt-4 space-y-3">
                    <div className="flex items-center gap-2">
                      <span className="w-2.5 h-2.5 rounded-full shrink-0 bg-muted-foreground/40" />
                      <span className="font-medium flex-1 text-muted-foreground">
                        Ungrouped
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {ungrouped.map((kw) => (
                        <Badge key={kw} variant="outline" className="text-xs">
                          {kw}
                        </Badge>
                      ))}
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {ungrouped.length}{" "}
                      {ungrouped.length === 1 ? "keyword" : "keywords"} not in
                      any group
                    </p>
                  </CardContent>
                </Card>
              )}
            </div>

            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">Create new group</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex gap-2">
                  <Input
                    placeholder="Group name…"
                    value={newGroupDraft}
                    onChange={(e) => setNewGroupDraft(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && createGroup()}
                    className="flex-1"
                    disabled={isPending}
                  />
                  <Button
                    onClick={createGroup}
                    disabled={
                      isPending ||
                      !newGroupDraft.trim() ||
                      !!groups[newGroupDraft.trim()]
                    }
                  >
                    Create
                  </Button>
                </div>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
  );

  if (isMobile) {
    return (
      <Drawer>
        <DrawerTrigger asChild>{triggerButton}</DrawerTrigger>
        <DrawerContent className="max-h-[85vh]">
          <DrawerHeader>
            <DrawerTitle>Keyword & Group Manager</DrawerTitle>
          </DrawerHeader>
          <div className="overflow-y-auto px-4 pb-4">{managerBody}</div>
        </DrawerContent>
      </Drawer>
    );
  }

  return (
    <Dialog>
      <DialogTrigger asChild>{triggerButton}</DialogTrigger>
      <DialogContent className="sm:max-w-2xl max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Keyword & Group Manager</DialogTitle>
        </DialogHeader>
        {managerBody}
      </DialogContent>
    </Dialog>
  );
}
