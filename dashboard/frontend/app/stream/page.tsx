"use client";

import { useState } from "react";
import { format } from "date-fns";
import { AreaChart, Area, ResponsiveContainer, Tooltip } from "recharts";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { KpiStrip } from "@/components/dashboard/kpi-strip";
import { useStreamSentiment, useKeywords } from "@/hooks/use-queries";
import { decodeHtmlEntities } from "@/lib/utils";
import type { DataPoint } from "@/lib/types";

function sentimentColor(pct: number) {
  if (pct >= 65)
    return "bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 border-emerald-500/30";
  if (pct >= 50)
    return "bg-yellow-500/20 text-yellow-600 dark:text-yellow-400 border-yellow-500/30";
  return "bg-red-500/20 text-red-600 dark:text-red-400 border-red-500/30";
}

function WindowCard({ point, keyword }: { point: DataPoint; keyword: string }) {
  return (
    <div className="flex flex-col gap-2 p-3 rounded-lg border bg-card/50 hover:bg-card transition-colors">
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium">{keyword}</span>
        {point.subreddit && (
          <span className="text-xs font-mono text-muted-foreground">
            {point.subreddit}
          </span>
        )}
        <span className="text-xs text-muted-foreground ml-auto">
          {format(new Date(point.window_start_utc * 1000), "MMM d, HH:mm")}
        </span>
      </div>
      <div className="w-full h-1.5 rounded-full bg-muted overflow-hidden">
        <div
          className="h-full rounded-full bg-emerald-500"
          style={{ width: `${point.positive_pct}%` }}
        />
      </div>
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-muted-foreground">
          {point.total_count} comments
        </span>
        <Badge
          variant="outline"
          className={`shrink-0 text-xs ${sentimentColor(point.positive_pct)}`}
        >
          {point.positive_pct.toFixed(0)}% pos
        </Badge>
      </div>
      {point.original_body && (
        <p className="text-xs text-muted-foreground italic line-clamp-1 border-t pt-1.5">
          &ldquo;{decodeHtmlEntities(point.original_body).slice(0, 120)}
          {point.original_body.length > 120 ? "…" : ""}&rdquo;
        </p>
      )}
    </div>
  );
}

export default function StreamPage() {
  const { data: kwData } = useKeywords();
  const availableKeywords = (kwData?.keywords ?? []).map((k) => k.keyword);
  const [selectedKeyword, setSelectedKeyword] = useState<string | null>(null);

  const keyword = selectedKeyword ?? availableKeywords[0] ?? "Android";
  const { data, isLoading, isError } = useStreamSentiment(keyword);

  const points = (data?.data_points ?? []).slice(-20);
  const last5 = points.slice(-5);

  const windowsPerHr =
    last5.length >= 2
      ? (
          (last5.length - 1) /
          ((last5[last5.length - 1].window_start_utc -
            last5[0].window_start_utc) /
            3600)
        ).toFixed(1)
      : "-";

  const totalProcessed = points.reduce((s, p) => s + p.total_count, 0);

  const avgCommentsPerWindow =
    points.length > 0 ? Math.round(totalProcessed / points.length) : null;

  const kpiItems = [
    { label: "Windows/hr", value: windowsPerHr },
    { label: "Comments in view", value: totalProcessed.toLocaleString() },
    { label: "Active keywords", value: availableKeywords.length },
    {
      label: "Comments/window",
      value: avgCommentsPerWindow?.toLocaleString() ?? "-",
      sublabel: "avg per 1-hr window",
    },
  ];

  const sparklineData = points.map((p) => ({ v: p.total_count }));

  return (
    <div className="space-y-6 max-w-7xl">
      <div>
        <h1 className="text-2xl font-bold">Live Stream</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Recent sentiment windows · polling every 5s
        </p>
      </div>

      {isError && (
        <Alert variant="destructive">
          <AlertDescription>Backend unreachable.</AlertDescription>
        </Alert>
      )}

      {isLoading ? (
        <div className="grid grid-cols-4 gap-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
      ) : (
        <KpiStrip items={kpiItems} />
      )}

      {/* Filter chips */}
      <div className="flex flex-wrap gap-2">
        <span className="text-xs text-muted-foreground self-center">
          Keyword:
        </span>
        {availableKeywords.map((kw) => (
          <Badge
            key={kw}
            variant={keyword === kw ? "default" : "outline"}
            className="cursor-pointer"
            onClick={() => setSelectedKeyword(kw)}
          >
            {kw}
          </Badge>
        ))}
      </div>

      <div className="grid grid-cols-3 gap-4">
        <div className="col-span-2 space-y-2">
          <h2 className="text-sm font-medium">Recent windows - {keyword}</h2>
          {isLoading ? (
            <div className="space-y-2">
              {Array.from({ length: 8 }).map((_, i) => (
                <Skeleton key={i} className="h-16" />
              ))}
            </div>
          ) : (
            <div className="space-y-2 max-h-[520px] overflow-y-auto">
              {[...points].reverse().map((p) => (
                <WindowCard
                  key={p.window_start_utc}
                  point={p}
                  keyword={keyword}
                />
              ))}
              {points.length === 0 && (
                <p className="text-sm text-muted-foreground py-8 text-center">
                  No data yet for &quot;{keyword}&quot;.
                </p>
              )}
            </div>
          )}
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Throughput sparkline</CardTitle>
            </CardHeader>
            <CardContent>
              <ResponsiveContainer width="100%" height={120}>
                <AreaChart data={sparklineData}>
                  <Area
                    type="monotone"
                    dataKey="v"
                    stroke="var(--chart-1)"
                    fill="var(--chart-1)"
                    fillOpacity={0.3}
                    dot={false}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--card)",
                      border: "1px solid var(--border)",
                      borderRadius: "6px",
                      fontSize: 11,
                    }}
                    formatter={(v) => [v, "comments"]}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Recent comments</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 max-h-[220px] overflow-y-auto">
              {[...points]
                .reverse()
                .filter((p) => p.original_body)
                .slice(0, 6).length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  Comment bodies flow in production
                </p>
              ) : (
                [...points]
                  .reverse()
                  .filter((p) => p.original_body)
                  .slice(0, 6)
                  .map((p, i) => (
                    <div key={i} className="border-l-2 border-muted pl-2">
                      <p className="text-xs text-muted-foreground mb-0.5">
                        {p.subreddit && (
                          <span className="font-mono mr-1">{p.subreddit}</span>
                        )}
                        {format(new Date(p.window_start_utc * 1000), "HH:mm")}
                      </p>
                      <p className="text-xs line-clamp-2">{decodeHtmlEntities(p.original_body!)}</p>
                    </div>
                  ))
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
