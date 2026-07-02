"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { format } from "date-fns";
import { TrendingUp, TrendingDown, Tags, ArrowRight } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { KpiStrip } from "@/components/dashboard/kpi-strip";
import { WatchlistTable } from "@/components/dashboard/watchlist-table";
import { GroupLeaderboard } from "@/components/dashboard/group-leaderboard";
import { useOverview, useKeywords } from "@/hooks/use-queries";

export default function OverviewPage() {
  const router = useRouter();
  const {
    data: overview,
    isLoading: overviewLoading,
    isError: overviewError,
  } = useOverview();
  const {
    data: kwData,
    isLoading: kwLoading,
    isError: kwError,
  } = useKeywords();

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.target instanceof HTMLInputElement) return;
      if (e.key === "c") router.push("/compare");
      if (e.key === "s") router.push("/stream");
      if (e.key === "o") router.push("/ops");
      if (e.key === "m") router.push("/models");
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router]);

  const kpiItems = overview
    ? [
        { label: "Keywords tracked", value: overview.total_keywords },
        {
          label: "Avg positive %",
          value: `${overview.avg_positive_pct.toFixed(1)}%`,
        },
        {
          label: "Comments (24h)",
          value: overview.total_comments_24h.toLocaleString(),
        },
        {
          label: "Active since",
          value: overview.active_since_utc
            ? format(new Date(overview.active_since_utc * 1000), "MMM d, yyyy")
            : "-",
        },
      ]
    : [];

  const groups = kwData?.groups ?? {};
  const groupNames = Object.keys(groups);
  const activeKeywords = kwData?.keywords ?? [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Overview</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          What changed in the last 24 hours
        </p>
      </div>

      {(overviewError || kwError) && (
        <Alert variant="destructive">
          <AlertDescription>
            Backend unreachable - ensure FastAPI is running on port 8000.
          </AlertDescription>
        </Alert>
      )}

      {overviewLoading ? (
        <div className="grid grid-cols-4 gap-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
      ) : (
        <KpiStrip items={kpiItems} />
      )}

      {overview && overview.movers.length > 0 && (
        <div className="grid grid-cols-2 gap-3">
          {overview.movers[0] && (
            <Card className="border-emerald-500/30">
              <CardHeader className="pb-2 pt-4">
                <CardTitle className="text-xs uppercase tracking-wide text-muted-foreground">
                  Top gainer (24h)
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center gap-2">
                  <TrendingUp className="h-5 w-5 text-emerald-500" />
                  <span className="text-lg font-semibold">
                    {overview.movers[0].keyword}
                  </span>
                  <span className="text-emerald-500 text-sm font-medium ml-auto">
                    +{overview.movers[0].delta_24h.toFixed(1)}%
                  </span>
                </div>
              </CardContent>
            </Card>
          )}
          {overview.movers[overview.movers.length - 1] && (
            <Card className="border-red-500/30">
              <CardHeader className="pb-2 pt-4">
                <CardTitle className="text-xs uppercase tracking-wide text-muted-foreground">
                  Top loser (24h)
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center gap-2">
                  <TrendingDown className="h-5 w-5 text-red-500" />
                  <span className="text-lg font-semibold">
                    {overview.movers[overview.movers.length - 1].keyword}
                  </span>
                  <span className="text-red-500 text-sm font-medium ml-auto">
                    {overview.movers[overview.movers.length - 1].delta_24h.toFixed(1)}%
                  </span>
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      )}

      <GroupLeaderboard
        keywords={kwData?.keywords}
        groups={kwData?.groups}
        isLoading={kwLoading}
      />

      <div className="grid grid-cols-3 gap-6">
        <Card className="col-span-2">
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="text-base">Watchlist</CardTitle>
              <span className="text-xs text-muted-foreground">
                Click a row to deep-dive →
              </span>
            </div>
          </CardHeader>
          <CardContent>
            <WatchlistTable
              keywords={activeKeywords}
              isLoading={kwLoading}
            />
          </CardContent>
        </Card>

        {/* Compact keyword summary card */}
        <Card>
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <CardTitle className="text-base">Keywords</CardTitle>
              <Button variant="ghost" size="sm" className="h-7 gap-1 text-xs" asChild>
                <Link href="/keywords">
                  Manage <ArrowRight className="h-3 w-3" />
                </Link>
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {kwLoading ? (
              <div className="space-y-2">
                {Array.from({ length: 4 }).map((_, i) => (
                  <Skeleton key={i} className="h-5 w-full" />
                ))}
              </div>
            ) : (
              <div className="space-y-3">
                <div className="flex items-center gap-2">
                  <Tags className="h-4 w-4 text-muted-foreground" />
                  <span className="text-2xl font-bold tabular-nums">{activeKeywords.length}</span>
                  <span className="text-sm text-muted-foreground">/ 50 active</span>
                </div>
                <div className="space-y-1.5">
                  {groupNames.map((g) => {
                    const count = activeKeywords.filter(
                      (k) => groups[g]?.includes(k.keyword)
                    ).length;
                    return (
                      <div key={g} className="flex items-center justify-between text-xs">
                        <span className="text-muted-foreground truncate">{g}</span>
                        <span className="tabular-nums font-medium shrink-0 ml-2">{count}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
