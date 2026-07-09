"use client";

import { use } from "react";
import { useRouter } from "next/navigation";
import { format } from "date-fns";
import {
  PieChart,
  Pie,
  Cell,
  Tooltip,
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Label,
} from "recharts";
import { ChevronDown } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { KpiStrip } from "@/components/dashboard/kpi-strip";
import { SentimentLineChart } from "@/components/dashboard/sentiment-line-chart";
import { useSentiment, useKeywords } from "@/hooks/use-queries";
import { decodeHtmlEntities } from "@/lib/utils";
import { VOLUME_BAR_COLOR, sentimentColor, monochromeShades } from "@/lib/chart-colors";
import type { DataPoint } from "@/lib/types";

function TimeOfDayChart({ dataPoints }: { dataPoints: DataPoint[] }) {
  if (dataPoints.length === 0) return null;

  const hours = Array.from({ length: 24 }, (_, h) => ({
    hour: h,
    totalPos: 0,
    count: 0,
    comments: 0,
  }));

  dataPoints.forEach((p) => {
    const h = new Date(p.window_start_utc * 1000).getUTCHours();
    hours[h].totalPos += p.positive_pct;
    hours[h].count += 1;
    hours[h].comments += p.total_count;
  });

  return (
    <ResponsiveContainer width="100%" height={140}>
      <BarChart
        data={hours}
        margin={{ top: 4, right: 4, left: 0, bottom: 0 }}
      >
        <CartesianGrid
          strokeDasharray="3 3"
          vertical={false}
          stroke="var(--border)"
          strokeOpacity={0.5}
        />
        <XAxis
          dataKey="hour"
          axisLine={false}
          tickLine={false}
          tick={{ fontSize: 9, fill: "var(--muted-foreground)", fillOpacity: 0.6 }}
          tickFormatter={(h) =>
            h % 6 === 0 ? String(h).padStart(2, "0") : ""
          }
          interval={0}
        />
        <YAxis
          axisLine={false}
          tickLine={false}
          tick={{ fontSize: 9, fill: "var(--muted-foreground)", fillOpacity: 0.5 }}
          tickFormatter={(v: number) =>
            v >= 1000 ? `${(v / 1000).toFixed(0)}k` : String(v)
          }
          width={32}
          tickCount={4}
        />
        <Bar dataKey="comments" radius={[3, 3, 0, 0]}>
          {hours.map((entry) => (
            <Cell
              key={entry.hour}
              fill={VOLUME_BAR_COLOR}
              fillOpacity={entry.count > 0 ? 0.85 : 0.1}
            />
          ))}
        </Bar>
        <Tooltip
          cursor={{ fill: "var(--muted)", fillOpacity: 0.4 }}
          content={({ active, payload }) => {
            if (!active || !payload?.length) return null;
            const d = payload[0].payload as (typeof hours)[0];
            const avg = d.count > 0 ? d.totalPos / d.count : null;
            return (
              <div className="rounded-lg border border-border bg-card px-3 py-2 text-xs shadow-lg">
                <p className="font-mono text-muted-foreground">
                  {String(d.hour).padStart(2, "0")}:00 UTC
                </p>
                {avg !== null ? (
                  <>
                    <p
                      className="font-semibold mt-0.5"
                      style={{ color: sentimentColor(avg) }}
                    >
                      {avg.toFixed(1)}% positive
                    </p>
                    <p className="text-muted-foreground">
                      {d.comments.toLocaleString()} comments
                    </p>
                  </>
                ) : (
                  <p className="text-muted-foreground/50">no data</p>
                )}
              </div>
            );
          }}
        />
      </BarChart>
    </ResponsiveContainer>
  );
}

function computeStats(data: DataPoint[]) {
  if (data.length === 0) return null;
  const totalComments = data.reduce((s, p) => s + p.total_count, 0);
  const avgPos = data.reduce((s, p) => s + p.positive_pct, 0) / data.length;
  const latestTs = data[data.length - 1].window_end_utc;
  const sevenDaysAgo = latestTs - 7 * 86400;
  const last7d = data.filter((p) => p.window_start_utc >= sevenDaysAgo);
  const last7dComments = last7d.reduce((s, p) => s + p.total_count, 0);

  const mean = avgPos;
  const spikeCount = data.filter(
    (p) => Math.abs(p.positive_pct - mean) > 15,
  ).length;

  return { totalComments, avgPos, last7dComments, spikeCount };
}

export default function KeywordDeepDivePage({
  params,
}: {
  params: Promise<{ name: string }>;
}) {
  const { name } = use(params);
  const keyword = decodeURIComponent(name);
  const router = useRouter();
  const { data, isLoading, isError } = useSentiment(keyword);
  const { data: kwData } = useKeywords();
  const activeKeywords = (kwData?.keywords ?? []).map((k) => k.keyword).sort();
  const allKeywords = activeKeywords.includes(keyword)
    ? activeKeywords
    : [keyword, ...activeKeywords].sort();

  const dataPoints = data?.data_points ?? [];
  const stats = computeStats(dataPoints);
  const firstPoint = dataPoints[0];
  const lastPoint = dataPoints[dataPoints.length - 1];

  const kpiItems = stats
    ? [
        {
          label: "Total comments",
          value: stats.totalComments.toLocaleString(),
        },
        {
          label: "Last 7d comments",
          value: stats.last7dComments.toLocaleString(),
        },
        { label: "Spike events", value: stats.spikeCount },
        { label: "Windows tracked", value: dataPoints.length.toLocaleString() },
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-bold">{keyword}</h1>
            {lastPoint && (
              <Badge variant="outline" className="text-xs">
                {lastPoint.model_version}
              </Badge>
            )}
          </div>
          {firstPoint && (
            <p className="text-sm text-muted-foreground mt-1">
              Tracking since{" "}
              {format(
                new Date(firstPoint.window_start_utc * 1000),
                "MMM d, yyyy",
              )}
            </p>
          )}
        </div>
        {allKeywords.length > 1 && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="sm" className="gap-1.5 h-8 text-sm">
                {keyword}
                <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-40">
              <ScrollArea className="max-h-60">
                {allKeywords.map((kw) => (
                  <DropdownMenuItem
                    key={kw}
                    onClick={() => router.push(`/keyword/${encodeURIComponent(kw)}`)}
                    className={`text-sm cursor-pointer${kw === keyword ? " bg-accent" : ""}`}
                  >
                    {kw}
                  </DropdownMenuItem>
                ))}
              </ScrollArea>
            </DropdownMenuContent>
          </DropdownMenu>
        )}
      </div>

      {isError && (
        <Alert variant="destructive">
          <AlertDescription>
            Failed to load data for &quot;{keyword}&quot;.
          </AlertDescription>
        </Alert>
      )}

      {isLoading ? (
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-20" />
          ))}
        </div>
      ) : (
        <KpiStrip items={kpiItems} />
      )}

      <Card className="bg-card/50">
        <CardHeader>
          <CardTitle className="text-base">30-day sentiment timeline</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <Skeleton className="h-[280px] w-full" />
          ) : (
            <SentimentLineChart
              series={{ [keyword]: dataPoints }}
              height={280}
              showAnnotations={keyword === "Android"}
              minWidth={Math.min(1400, Math.max(500, dataPoints.length * 4))}
            />
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Time-of-day pattern</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[140px] w-full" />
            ) : (
              <TimeOfDayChart dataPoints={dataPoints} />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Sentiment composition</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[180px] w-full" />
            ) : stats ? (
              <div className="flex flex-col items-center gap-2">
                <ResponsiveContainer width="100%" height={160}>
                  <PieChart>
                    <Pie
                      data={[
                        { name: "Positive", value: stats.avgPos },
                        { name: "Negative", value: 100 - stats.avgPos },
                      ]}
                      cx="50%"
                      cy="50%"
                      innerRadius={50}
                      outerRadius={66}
                      startAngle={90}
                      endAngle={-270}
                      dataKey="value"
                      strokeWidth={0}
                    >
                      <Cell fill="var(--chart-1)" />
                      <Cell fill="color-mix(in oklch, var(--chart-1) 40%, var(--card))" />
                      <Label
                        content={({ viewBox }) => {
                          if (
                            !viewBox ||
                            !("cx" in viewBox) ||
                            !("cy" in viewBox)
                          )
                            return null;
                          const cx = viewBox.cx as number;
                          const cy = viewBox.cy as number;
                          return (
                            <g>
                              <text
                                x={cx}
                                y={cy - 5}
                                textAnchor="middle"
                                style={{
                                  fill: "var(--chart-1)",
                                  fontSize: 22,
                                  fontWeight: 700,
                                  fontFamily: "var(--font-mono, monospace)",
                                }}
                              >
                                {stats.avgPos.toFixed(1)}%
                              </text>
                              <text
                                x={cx}
                                y={cy + 13}
                                textAnchor="middle"
                                style={{
                                  fill: "var(--muted-foreground)",
                                  fontSize: 10,
                                }}
                              >
                                positive
                              </text>
                            </g>
                          );
                        }}
                      />
                    </Pie>
                    <Tooltip
                      content={({ active, payload }) => {
                        if (!active || !payload?.length) return null;
                        return (
                          <div className="rounded-lg border border-border bg-card px-3 py-2 text-xs shadow-lg">
                            <p className="font-semibold">{payload[0].name}</p>
                            <p className="text-muted-foreground">
                              {Number(payload[0].value).toFixed(1)}%
                            </p>
                          </div>
                        );
                      }}
                    />
                  </PieChart>
                </ResponsiveContainer>
                <div className="flex gap-5 text-xs text-muted-foreground">
                  <div className="flex items-center gap-1.5">
                    <div
                      className="w-2.5 h-2.5 rounded-sm"
                      style={{ background: "var(--chart-1)" }}
                    />
                    <span>Pos {stats.avgPos.toFixed(1)}%</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <div
                      className="w-2.5 h-2.5 rounded-sm"
                      style={{ background: "color-mix(in oklch, var(--chart-1) 40%, var(--card))" }}
                    />
                    <span>Neg {(100 - stats.avgPos).toFixed(1)}%</span>
                  </div>
                </div>
              </div>
            ) : null}
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Top subreddits</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[200px] w-full" />
            ) : (
              (() => {
                const counts: Record<string, number> = {};
                dataPoints.forEach((p) => {
                  if (p.subreddit)
                    counts[p.subreddit] =
                      (counts[p.subreddit] ?? 0) + p.total_count;
                });
                const top = Object.entries(counts)
                  .sort((a, b) => b[1] - a[1])
                  .slice(0, 5);
                if (top.length === 0)
                  return (
                    <p className="text-xs text-muted-foreground">
                      Subreddit data flows in production
                    </p>
                  );
                const pieData = top.map(([name, value]) => ({ name, value }));
                const shades = monochromeShades(pieData.length);
                return (
                  <ResponsiveContainer width="100%" height={200}>
                    <PieChart>
                      <Pie
                        data={pieData}
                        cx="50%"
                        cy="50%"
                        outerRadius={70}
                        dataKey="value"
                        label={({ name, percent }) =>
                          `${name} ${((percent ?? 0) * 100).toFixed(0)}%`
                        }
                        labelLine={false}
                      >
                        {pieData.map((_, i) => (
                          <Cell key={i} fill={shades[i]} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "var(--card)",
                          border: "1px solid var(--border)",
                          borderRadius: "6px",
                          fontSize: 11,
                        }}
                        formatter={(v) => [
                          Number(v).toLocaleString(),
                          "comments",
                        ]}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                );
              })()
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Sample comments</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {isLoading ? (
              <Skeleton className="h-[200px] w-full" />
            ) : dataPoints
                .slice(-5)
                .reverse()
                .filter((p) => p.original_body).length === 0 ? (
              <p className="text-xs text-muted-foreground">
                Comment bodies flow in production
              </p>
            ) : (
              dataPoints
                .slice(-5)
                .reverse()
                .filter((p) => p.original_body)
                .map((p, i) => (
                  <div key={i} className="border-l-2 border-muted pl-3">
                    <p className="text-xs text-muted-foreground mb-0.5">
                      {p.subreddit && (
                        <span className="font-mono mr-2">{p.subreddit}</span>
                      )}
                      {format(
                        new Date(p.window_start_utc * 1000),
                        "MMM d, HH:mm",
                      )}
                    </p>
                    <p className="text-xs line-clamp-2">
                      {decodeHtmlEntities(p.original_body!)}
                    </p>
                  </div>
                ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
