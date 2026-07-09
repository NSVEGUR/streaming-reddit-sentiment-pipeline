"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { BarChart2 } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { sentimentColor, sentimentTileColor } from "@/lib/chart-colors";
import type { KeywordSummary } from "@/lib/types";

const SENTIMENT_GRADIENT =
  "linear-gradient(to right, var(--sentiment-negative), var(--sentiment-neutral), var(--sentiment-positive))";

function GroupLabelButton({
  name,
  onClick,
  className = "",
}: {
  name: string;
  onClick: () => void;
  className?: string;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          onClick={onClick}
          className={`w-30 shrink-0 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground truncate text-left rounded-md px-1.5 py-1 -mx-1.5 hover:bg-secondary hover:text-foreground transition-colors cursor-pointer ${className}`}
        >
          <span className="truncate">{name}</span>
          <BarChart2 className="h-3 w-3 shrink-0 opacity-60" />
        </button>
      </TooltipTrigger>
      <TooltipContent>Compare all keywords in {name}</TooltipContent>
    </Tooltip>
  );
}

interface GroupLeaderboardProps {
  keywords: KeywordSummary[] | undefined;
  groups: Record<string, string[]> | undefined;
  isLoading: boolean;
}

export function GroupLeaderboard({
  keywords,
  groups,
  isLoading,
}: GroupLeaderboardProps) {
  const router = useRouter();
  const [view, setView] = useState<"dots" | "heat">("dots");

  if (isLoading) {
    return (
      <Card>
        <CardHeader className="pb-2">
          <Skeleton className="h-4 w-36" />
        </CardHeader>
        <CardContent className="space-y-2 pt-2">
          <Skeleton className="h-3 w-full mb-3" />
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </CardContent>
      </Card>
    );
  }

  if (!groups || !keywords) return null;

  const groupEntries = Object.entries(groups)
    .map(([name, kwNames]) => {
      const kws = keywords.filter((k) => kwNames.includes(k.keyword));
      if (kws.length === 0) return null;
      const avg =
        kws.reduce((s, k) => s + k.latest_positive_pct, 0) / kws.length;
      return { name, kws, avg };
    })
    .filter(Boolean)
    .sort((a, b) => b!.avg - a!.avg) as {
    name: string;
    kws: KeywordSummary[];
    avg: number;
  }[];

  if (groupEntries.length === 0) return null;

  function goToGroupCompare(kws: KeywordSummary[]) {
    const params = new URLSearchParams();
    kws
      .slice(0, 6)
      .map((k) => k.keyword)
      .forEach((n) => params.append("kw", n));
    router.push(`/compare?${params}`);
  }

  const allVolumes = keywords
    .map((k) => k.total_count_24h)
    .filter((v) => v > 0);
  const vmin = allVolumes.length > 0 ? Math.min(...allVolumes) : 0;
  const vmax = allVolumes.length > 0 ? Math.max(...allVolumes) : 1;
  const dotSize = (v: number): number => {
    if (vmax === vmin || v <= 0) return 16;
    return Math.round(
      11 +
        ((Math.sqrt(v) - Math.sqrt(vmin)) /
          (Math.sqrt(vmax) - Math.sqrt(vmin))) *
          21,
    );
  };

  const tileWeight = (v: number): number => {
    if (vmax === vmin || v <= 0) return 0.4;
    return (
      0.4 +
      ((Math.sqrt(v) - Math.sqrt(vmin)) / (Math.sqrt(vmax) - Math.sqrt(vmin))) *
        1.4
    );
  };

  return (
    <Card>
      <CardHeader className="pb-1 flex flex-row items-center justify-between space-y-0">
        <div className="flex flex-col gap-0.5">
          <CardTitle className="text-base">Sentiment by Topic</CardTitle>
          <span className="text-xs text-muted-foreground">
            Click on group to compare
          </span>
        </div>
        <div className="flex items-center gap-1">
          {(["dots", "heat"] as const).map((v) => (
            <button
              key={v}
              onClick={() => setView(v)}
              className={`text-xs px-2 py-0.5 rounded transition-colors capitalize ${
                view === v
                  ? "bg-secondary text-secondary-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {v}
            </button>
          ))}
        </div>
      </CardHeader>

      <CardContent className="pt-2">
        {view === "dots" ? (
          <>
            <div className="overflow-x-auto">
              <div style={{ minWidth: 480 }}>
                <div className="flex items-center gap-3 mb-0.5">
                  <span className="w-30 shrink-0" />
                  <div className="flex-1 flex justify-between">
                    {["0", "50", "100"].map((v) => (
                      <span
                        key={v}
                        className="text-[10px] font-mono text-muted-foreground/50"
                      >
                        {v}
                      </span>
                    ))}
                  </div>
                  <span className="w-12 shrink-0" />
                </div>

                {groupEntries.map(({ name, kws, avg }) => (
                  <div key={name} className="flex items-center gap-3 h-10">
                    <GroupLabelButton
                      name={name}
                      onClick={() => goToGroupCompare(kws)}
                    />
                    <div
                      className="relative flex-1 h-10"
                      style={{ overflow: "visible" }}
                    >
                      <div className="absolute inset-x-0 top-1/2 h-px bg-border" />
                      <div
                        className="absolute top-[18%] bottom-[18%] w-px bg-muted-foreground/20"
                        style={{ left: "50%" }}
                      />
                      <div
                        className="absolute top-[12%] bottom-[12%] w-0.5 rounded-full bg-foreground/60"
                        style={{
                          left: `${avg}%`,
                          transform: "translateX(-50%)",
                        }}
                      />
                      {kws.map((kw) => {
                        const size = dotSize(kw.total_count_24h);
                        return (
                          <Tooltip key={kw.keyword}>
                            <TooltipTrigger asChild>
                              <button
                                onClick={() =>
                                  router.push(
                                    `/keyword/${encodeURIComponent(kw.keyword)}`,
                                  )
                                }
                                className="absolute rounded-full border border-black/25 opacity-85 hover:opacity-100 hover:scale-110 transition-all cursor-pointer"
                                style={{
                                  width: size,
                                  height: size,
                                  left: `${kw.latest_positive_pct}%`,
                                  top: "50%",
                                  transform: "translate(-50%, -50%)",
                                  background: sentimentColor(
                                    kw.latest_positive_pct,
                                  ),
                                }}
                              />
                            </TooltipTrigger>
                            <TooltipContent>
                              {kw.keyword} · {kw.latest_positive_pct.toFixed(1)}
                              % positive · {kw.total_count_24h.toLocaleString()}{" "}
                              comments
                            </TooltipContent>
                          </Tooltip>
                        );
                      })}
                    </div>
                    <span
                      className="w-12 shrink-0 text-right text-xs font-mono tabular-nums"
                      style={{ color: sentimentColor(avg) }}
                    >
                      {avg.toFixed(1)}%
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex items-center gap-3 mt-2 pt-2 border-t">
              <p className="flex items-center gap-1.5 text-[10px] text-muted-foreground/60">
                color = sentiment
                <span
                  className="inline-block w-8 h-1.5 rounded-full shrink-0"
                  style={{ background: SENTIMENT_GRADIENT }}
                />
                · dot size = 24h volume · | = group avg
              </p>
            </div>
          </>
        ) : (
          <>
            <div className="overflow-x-auto">
              <div style={{ minWidth: 480 }}>
                {groupEntries.map(({ name, kws }, gi) => (
                  <div
                    key={name}
                    className={`flex items-start gap-3${gi > 0 ? " mt-2.5" : ""}`}
                  >
                    <GroupLabelButton
                      name={name}
                      onClick={() => goToGroupCompare(kws)}
                      className="pt-1.5"
                    />
                    <div className="flex flex-1 gap-1.5">
                      {kws
                        .slice()
                        .sort(
                          (a, b) => b.latest_positive_pct - a.latest_positive_pct,
                        )
                        .map((kw) => (
                          <Tooltip key={kw.keyword}>
                            <TooltipTrigger asChild>
                              <button
                                onClick={() =>
                                  router.push(
                                    `/keyword/${encodeURIComponent(kw.keyword)}`,
                                  )
                                }
                                className="min-w-0 rounded-lg px-2 py-1.5 text-left cursor-pointer opacity-90 hover:opacity-100 hover:scale-105 transition-all"
                                style={{
                                  background: sentimentTileColor(
                                    kw.latest_positive_pct,
                                  ),
                                  flexGrow: tileWeight(kw.total_count_24h),
                                  flexBasis: 0,
                                  minWidth: 44,
                                }}
                              >
                                <p className="text-[11px] font-semibold leading-tight text-white/90 truncate">
                                  {kw.keyword}
                                </p>
                                <p className="text-[10px] font-mono text-white/65 leading-tight mt-0.5">
                                  {kw.latest_positive_pct.toFixed(1)}%
                                </p>
                              </button>
                            </TooltipTrigger>
                            <TooltipContent>
                              {kw.keyword} · {kw.latest_positive_pct.toFixed(1)}
                              % positive · {kw.total_count_24h.toLocaleString()}{" "}
                              comments
                            </TooltipContent>
                          </Tooltip>
                        ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="flex items-center gap-1.5 mt-3 pt-2 border-t text-[10px] text-muted-foreground/60">
              color = sentiment
              <span
                className="inline-block w-8 h-1.5 rounded-full shrink-0"
                style={{ background: SENTIMENT_GRADIENT }}
              />
              · tile width = 24h volume
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
