"use client";

import { Suspense, useState, useCallback } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import {
  X,
  Plus,
  Download,
  ChevronDown,
  Layers,
  TrendingUp,
  TrendingDown,
  Check,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { KpiStrip } from "@/components/dashboard/kpi-strip";
import { SentimentLineChart } from "@/components/dashboard/sentiment-line-chart";
import { StackedAreaChart } from "@/components/dashboard/stacked-area-chart";
import { VolumeBarChart } from "@/components/dashboard/volume-bar-chart";
import { useSentimentCompare, useKeywords } from "@/hooks/use-queries";
import type { DataPoint, KeywordSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

const RANGES = ["1h", "6h", "24h", "7d", "30d"] as const;
const DEFAULT_KEYWORDS = ["Amazon", "Apple", "Google"];

function exportCsv(series: Record<string, DataPoint[]>, keywords: string[]) {
  if (keywords.length === 0) return;
  const maps: Record<string, Map<number, DataPoint>> = {};
  const allTimestamps = new Set<number>();
  keywords.forEach((kw) => {
    maps[kw] = new Map();
    (series[kw] ?? []).forEach((p) => {
      maps[kw].set(p.window_start_utc, p);
      allTimestamps.add(p.window_start_utc);
    });
  });
  const sortedTs = Array.from(allTimestamps).sort((a, b) => a - b);
  const rows = sortedTs.map((ts) => {
    const row: Record<string, string | number> = {
      window_start_utc: ts,
      window_end_utc: ts + 3600,
    };
    keywords.forEach((kw) => {
      const pt = maps[kw].get(ts);
      row[`${kw}_positive_pct`] = pt?.positive_pct ?? "";
      row[`${kw}_negative_pct`] = pt?.negative_pct ?? "";
      row[`${kw}_total_count`] = pt?.total_count ?? "";
    });
    return row;
  });
  const headers = Object.keys(rows[0] ?? {});
  const csv = [
    headers.join(","),
    ...rows.map((r) => headers.map((h) => r[h]).join(",")),
  ].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `sentiment-compare-${Date.now()}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

function ComparePageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialKws = searchParams.getAll("kw").slice(0, 6);
  const [keywords, setKeywords] = useState<string[]>(
    initialKws.length > 0 ? initialKws : DEFAULT_KEYWORDS,
  );
  const [range, setRange] = useState("7d");

  const { data: kwData } = useKeywords();
  const { data, isLoading, isError } = useSentimentCompare(keywords, range);

  const updateUrl = useCallback(
    (kws: string[]) => {
      const params = new URLSearchParams();
      kws.forEach((k) => params.append("kw", k));
      router.replace(`/compare?${params}`);
    },
    [router],
  );

  function removeKeyword(kw: string) {
    if (keywords.length <= 1) return;
    const next = keywords.filter((k) => k !== kw);
    setKeywords(next);
    updateUrl(next);
  }

  function addKeyword(kw: string) {
    if (keywords.includes(kw) || keywords.length >= 6) return;
    const next = [...keywords, kw];
    setKeywords(next);
    updateUrl(next);
  }

  function selectGroup(groupKeywords: string[]) {
    const next = groupKeywords.slice(0, 6);
    if (next.length === 0) return;
    setKeywords(next);
    updateUrl(next);
  }

  const series = data?.series ?? {};
  const allDataPoints = keywords.flatMap((kw) => series[kw] ?? []);
  const totalComments = allDataPoints.reduce((s, p) => s + p.total_count, 0);

  const volumeByTs = new Map<number, DataPoint>();
  keywords.forEach((kw) => {
    (series[kw] ?? []).forEach((p) => {
      const existing = volumeByTs.get(p.window_start_utc);
      if (existing) {
        existing.total_count += p.total_count;
      } else {
        volumeByTs.set(p.window_start_utc, { ...p });
      }
    });
  });
  const mergedForVolume: DataPoint[] = Array.from(volumeByTs.values()).sort(
    (a, b) => a.window_start_utc - b.window_start_utc,
  );

  const avgCommentsPerWindow =
    allDataPoints.length > 0
      ? Math.round(totalComments / allDataPoints.length)
      : null;

  const kpiItems = [
    { label: "Total comments", value: totalComments.toLocaleString() },
    ...keywords.map((kw) => {
      const pts = series[kw] ?? [];
      const avg =
        pts.length > 0
          ? pts.reduce((s, p) => s + p.positive_pct, 0) / pts.length
          : 0;
      return { label: `${kw} avg pos%`, value: `${avg.toFixed(1)}%` };
    }),
    {
      label: "Comments/window",
      value: avgCommentsPerWindow?.toLocaleString() ?? "-",
      sublabel: "avg per 1-hr window",
    },
  ];

  const availableToAdd = (kwData?.keywords ?? [])
    .map((k) => k.keyword)
    .filter((k) => !keywords.includes(k));

  const groups = kwData?.groups ?? {};

  const activeGroupName =
    Object.entries(groups).find(([, kws]) => {
      const capped = kws.slice(0, 6);
      return (
        capped.length === keywords.length &&
        capped.every((k) => keywords.includes(k))
      );
    })?.[0] ?? null;

  const comparableMovers = keywords
    .map((kw) => kwData?.keywords.find((k) => k.keyword === kw))
    .filter(
      (k): k is KeywordSummary =>
        !!k && k.delta_24h !== null && k.delta_24h !== undefined,
    )
    .sort((a, b) => (b.delta_24h ?? 0) - (a.delta_24h ?? 0));

  const showMovers = comparableMovers.length >= 2;
  const topGainer = comparableMovers[0];
  const topLoser = comparableMovers[comparableMovers.length - 1];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Compare</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Side-by-side keyword sentiment comparison
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap gap-2">
          {keywords.map((kw) => (
            <Badge
              key={kw}
              variant="secondary"
              className="gap-1 px-3 py-1 text-sm"
            >
              {kw}
              <button
                onClick={() => removeKeyword(kw)}
                disabled={keywords.length <= 1}
                className="ml-1 opacity-70 hover:opacity-100 disabled:opacity-30"
              >
                <X className="h-3 w-3" />
              </button>
            </Badge>
          ))}
        </div>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              variant="outline"
              size="sm"
              className="h-7 gap-1.5"
              disabled={keywords.length >= 6}
            >
              <Plus className="h-3.5 w-3.5" />
              Add
              <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-40">
            {availableToAdd.length === 0 ? (
              <p className="text-sm text-muted-foreground px-2 py-1.5">
                No more keywords
              </p>
            ) : (
              <ScrollArea className="max-h-60">
                {availableToAdd.map((kw) => (
                  <DropdownMenuItem
                    key={kw}
                    onClick={() => addKeyword(kw)}
                    className="text-sm cursor-pointer"
                  >
                    {kw}
                  </DropdownMenuItem>
                ))}
              </ScrollArea>
            )}
          </DropdownMenuContent>
        </DropdownMenu>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              variant={activeGroupName ? "secondary" : "outline"}
              size="sm"
              className={cn(
                "h-7 gap-1.5",
                activeGroupName ? "text-primary bg-primary/20" : "",
              )}
              disabled={Object.keys(groups).length === 0}
            >
              <Layers className="h-3.5 w-3.5" />
              {activeGroupName ?? "Group"}
              <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-48">
            {Object.keys(groups).length === 0 ? (
              <p className="text-sm text-muted-foreground px-2 py-1.5">
                No groups defined
              </p>
            ) : (
              <ScrollArea className="max-h-60">
                {Object.entries(groups).map(([name, kws]) => (
                  <DropdownMenuItem
                    key={name}
                    onClick={() => selectGroup(kws)}
                    className={`text-sm cursor-pointer flex items-center justify-between gap-2 ${
                      name === activeGroupName ? "bg-accent" : ""
                    }`}
                  >
                    <span className="flex items-center gap-1.5 truncate">
                      {name === activeGroupName && (
                        <Check className="h-3.5 w-3.5 shrink-0 text-primary" />
                      )}
                      <span className="truncate">{name}</span>
                    </span>
                    <span className="text-xs text-muted-foreground shrink-0">
                      {kws.length > 6 ? "6+" : kws.length}
                    </span>
                  </DropdownMenuItem>
                ))}
              </ScrollArea>
            )}
          </DropdownMenuContent>
        </DropdownMenu>

        <div className="ml-auto flex items-center gap-2">
          <Tabs value={range} onValueChange={setRange}>
            <TabsList className="h-7">
              {RANGES.map((r) => (
                <TabsTrigger key={r} value={r} className="text-xs px-2">
                  {r}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
          <Button
            variant="outline"
            size="sm"
            className="h-7 gap-1"
            onClick={() => data && exportCsv(series, keywords)}
            disabled={!data}
          >
            <Download className="h-3.5 w-3.5" /> CSV
          </Button>
        </div>
      </div>

      {isError && (
        <Alert variant="destructive">
          <AlertDescription>
            Backend unreachable - ensure FastAPI is running.
          </AlertDescription>
        </Alert>
      )}

      {isLoading ? (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
      ) : (
        <KpiStrip items={kpiItems} />
      )}

      {!isLoading && showMovers && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Card className="border-emerald-500/30">
            <CardHeader className="pb-2 pt-4">
              <CardTitle className="text-xs uppercase tracking-wide text-muted-foreground">
                Top gainer (24h)
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex items-center gap-2 min-w-0">
                <TrendingUp className="h-5 w-5 text-emerald-500 shrink-0" />
                <span className="text-lg font-semibold truncate">
                  {topGainer.keyword}
                </span>
                <span className="text-emerald-500 text-sm font-medium ml-auto shrink-0">
                  {(topGainer.delta_24h ?? 0) >= 0 ? "+" : ""}
                  {(topGainer.delta_24h ?? 0).toFixed(1)}%
                </span>
              </div>
            </CardContent>
          </Card>
          <Card className="border-red-500/30">
            <CardHeader className="pb-2 pt-4">
              <CardTitle className="text-xs uppercase tracking-wide text-muted-foreground">
                Top loser (24h)
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex items-center gap-2 min-w-0">
                <TrendingDown className="h-5 w-5 text-red-500 shrink-0" />
                <span className="text-lg font-semibold truncate">
                  {topLoser.keyword}
                </span>
                <span className="text-red-500 text-sm font-medium ml-auto shrink-0">
                  {(topLoser.delta_24h ?? 0) >= 0 ? "+" : ""}
                  {(topLoser.delta_24h ?? 0).toFixed(1)}%
                </span>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      <Card className="bg-card/50">
        <CardHeader>
          <CardTitle className="text-base">
            Positive sentiment over time
          </CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <Skeleton className="h-[280px] w-full" />
          ) : (
            <SentimentLineChart
              series={series}
              height={280}
              minWidth={Math.max(500, 300 + keywords.length * 90)}
            />
          )}
        </CardContent>
      </Card>

      <div
        className={`grid grid-cols-1 sm:grid-cols-2 gap-4 ${keywords.length === 3 || keywords.length >= 6 ? "lg:grid-cols-3" : "lg:grid-cols-2"}`}
      >
        {keywords.map((kw) => (
          <Card key={kw}>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">
                {kw} - pos vs neg composition
              </CardTitle>
            </CardHeader>
            <CardContent>
              {isLoading ? (
                <Skeleton className="h-[160px] w-full" />
              ) : (
                <StackedAreaChart
                  data={series[kw] ?? []}
                  keyword={kw}
                  height={160}
                />
              )}
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Comment volume per window</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[200px] w-full" />
            ) : (
              <VolumeBarChart data={mergedForVolume} height={200} />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Top subreddits</CardTitle>
          </CardHeader>
          <CardContent>
            {keywords.map((kw) => {
              const counts: Record<string, number> = {};
              (series[kw] ?? []).forEach((p) => {
                if (p.subreddit)
                  counts[p.subreddit] =
                    (counts[p.subreddit] ?? 0) + p.total_count;
              });
              const top = Object.entries(counts)
                .sort((a, b) => b[1] - a[1])
                .slice(0, 3);
              if (top.length === 0)
                return (
                  <p key={kw} className="text-xs text-muted-foreground mb-2">
                    {kw}: no subreddit data
                  </p>
                );
              return (
                <div key={kw} className="mb-3 last:mb-0">
                  <p className="text-xs font-medium mb-1">{kw}</p>
                  {top.map(([sub, count]) => (
                    <div
                      key={sub}
                      className="flex items-center justify-between text-xs mb-0.5"
                    >
                      <span className="font-mono text-muted-foreground truncate mr-2">
                        {sub}
                      </span>
                      <span className="shrink-0">{count.toLocaleString()}</span>
                    </div>
                  ))}
                </div>
              );
            })}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function ComparePage() {
  return (
    <Suspense>
      <ComparePageContent />
    </Suspense>
  );
}
