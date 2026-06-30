"use client";

import { use } from "react";
import { useRouter } from "next/navigation";
import { format } from "date-fns";
import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer, Legend } from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { KpiStrip } from "@/components/dashboard/kpi-strip";
import { SentimentLineChart } from "@/components/dashboard/sentiment-line-chart";
import { useSentiment, useKeywords } from "@/hooks/use-queries";
import { decodeHtmlEntities } from "@/lib/utils";
import type { DataPoint } from "@/lib/types";

function computeStats(data: DataPoint[]) {
  if (data.length === 0) return null;
  const totalComments = data.reduce((s, p) => s + p.total_count, 0);
  const avgPos = data.reduce((s, p) => s + p.positive_pct, 0) / data.length;
  const latestTs = data[data.length - 1].window_end_utc;
  const sevenDaysAgo = latestTs - 7 * 86400;
  const last7d = data.filter((p) => p.window_start_utc >= sevenDaysAgo);
  const last7dComments = last7d.reduce((s, p) => s + p.total_count, 0);

  const mean = avgPos;
  const spikeCount = data.filter((p) => Math.abs(p.positive_pct - mean) > 15).length;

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
  const allKeywords = (kwData?.keywords ?? []).map((k) => k.keyword);

  const dataPoints = data?.data_points ?? [];
  const stats = computeStats(dataPoints);
  const firstPoint = dataPoints[0];
  const lastPoint = dataPoints[dataPoints.length - 1];

  const langCounts: Record<string, number> = {};
  dataPoints.forEach((p) => {
    const lang = p.language ?? "unknown";
    langCounts[lang] = (langCounts[lang] ?? 0) + 1;
  });
  const langEntries = Object.entries(langCounts).sort((a, b) => b[1] - a[1]);
  const dominantLang = langEntries[0]?.[0] ?? "N/A";
  const langCount = langEntries.length;

  const kpiItems = stats
    ? [
        { label: "Total comments", value: stats.totalComments.toLocaleString() },
        { label: "Last 7d comments", value: stats.last7dComments.toLocaleString() },
        { label: "Spike events", value: stats.spikeCount },
        { label: "Windows tracked", value: dataPoints.length.toLocaleString() },
        { label: "Language", value: dominantLang === "N/A" ? "N/A" : dominantLang.toUpperCase(), sublabel: langCount > 1 ? `${langCount} detected` : "primary" },
      ]
    : [];

  const donutData = stats
    ? [
        { name: "Positive", value: Math.round(stats.avgPos * 10) / 10 },
        { name: "Negative", value: Math.round((100 - stats.avgPos) * 10) / 10 },
      ]
    : [];

  return (
    <div className="space-y-6 max-w-7xl">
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
              {format(new Date(firstPoint.window_start_utc * 1000), "MMM d, yyyy")}
            </p>
          )}
        </div>
        {allKeywords.length > 1 && (
          <div className="flex flex-wrap gap-2 pt-1">
            {allKeywords.map((kw) => (
              <Badge
                key={kw}
                variant={kw === keyword ? "default" : "outline"}
                className="cursor-pointer"
                onClick={() => router.push(`/keyword/${encodeURIComponent(kw)}`)}
              >
                {kw}
              </Badge>
            ))}
          </div>
        )}
      </div>

      {isError && (
        <Alert variant="destructive">
          <AlertDescription>Failed to load data for &quot;{keyword}&quot;.</AlertDescription>
        </Alert>
      )}

      {isLoading ? (
        <div className="grid grid-cols-5 gap-3">
          {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20" />)}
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
            />
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-3 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Sentiment composition</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[200px] w-full" />
            ) : (
              <ResponsiveContainer width="100%" height={200}>
                <PieChart>
                  <Pie
                    data={donutData}
                    cx="50%"
                    cy="50%"
                    innerRadius={55}
                    outerRadius={80}
                    dataKey="value"
                  >
                    <Cell fill="var(--chart-1)" />
                    <Cell fill="var(--chart-3)" />
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--card)",
                      border: "1px solid var(--border)",
                      borderRadius: "6px",
                      fontSize: 11,
                    }}
                    formatter={(v) => [`${v}%`]}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                </PieChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card className="col-span-2">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Sentiment by language</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[200px] w-full" />
            ) : langEntries.length === 0 ? (
              <p className="text-xs text-muted-foreground">No language data available</p>
            ) : (() => {
              const LANG_LABEL: Record<string, string> = { en: "English", de: "German", fr: "French", es: "Spanish", unknown: "Unknown" };
              const langSentiment: Record<string, { totalPct: number; count: number }> = {};
              dataPoints.forEach((p) => {
                const lang = p.language ?? "unknown";
                if (!langSentiment[lang]) langSentiment[lang] = { totalPct: 0, count: 0 };
                langSentiment[lang].totalPct += p.positive_pct;
                langSentiment[lang].count += 1;
              });
              const entries = Object.entries(langSentiment)
                .map(([lang, { totalPct, count }]) => ({ lang, avgPct: Math.round(totalPct / count * 10) / 10, count }))
                .sort((a, b) => b.count - a.count);
              return (
                <div className="space-y-3">
                  <p className="text-xs text-muted-foreground mb-4">
                    Avg positive sentiment per language · {dataPoints.length} windows
                  </p>
                  {entries.map(({ lang, avgPct, count }) => (
                    <div key={lang} className="flex items-center gap-3">
                      <span className="text-xs font-medium w-20 shrink-0">
                        {LANG_LABEL[lang] ?? lang.toUpperCase()}
                      </span>
                      <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full ${avgPct >= 60 ? "bg-emerald-500" : avgPct >= 45 ? "bg-yellow-500" : "bg-red-500"}`}
                          style={{ width: `${avgPct}%` }}
                        />
                      </div>
                      <span className="text-xs tabular-nums w-20 text-right text-muted-foreground">
                        {avgPct}% · {count}w
                      </span>
                    </div>
                  ))}
                </div>
              );
            })()}
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Top subreddits</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[200px] w-full" />
            ) : (() => {
              const counts: Record<string, number> = {};
              dataPoints.forEach((p) => {
                if (p.subreddit) counts[p.subreddit] = (counts[p.subreddit] ?? 0) + p.total_count;
              });
              const top = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 5);
              if (top.length === 0) return (
                <p className="text-xs text-muted-foreground">Subreddit data flows in production</p>
              );
              const COLORS = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)"];
              const pieData = top.map(([name, value]) => ({ name, value }));
              return (
                <ResponsiveContainer width="100%" height={200}>
                  <PieChart>
                    <Pie data={pieData} cx="50%" cy="50%" outerRadius={70} dataKey="value" label={({ name, percent }) => `${name} ${((percent ?? 0) * 100).toFixed(0)}%`} labelLine={false}>
                      {pieData.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                    </Pie>
                    <Tooltip
                      contentStyle={{ backgroundColor: "var(--card)", border: "1px solid var(--border)", borderRadius: "6px", fontSize: 11 }}
                      formatter={(v) => [Number(v).toLocaleString(), "comments"]}
                    />
                  </PieChart>
                </ResponsiveContainer>
              );
            })()}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Sample comments</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {isLoading ? (
              <Skeleton className="h-[200px] w-full" />
            ) : (
              dataPoints.slice(-5).reverse().filter((p) => p.original_body).length === 0 ? (
                <p className="text-xs text-muted-foreground">Comment bodies flow in production</p>
              ) : (
                dataPoints.slice(-5).reverse().filter((p) => p.original_body).map((p, i) => (
                  <div key={i} className="border-l-2 border-muted pl-3">
                    <p className="text-xs text-muted-foreground mb-0.5">
                      {p.subreddit && <span className="font-mono mr-2">{p.subreddit}</span>}
                      {format(new Date(p.window_start_utc * 1000), "MMM d, HH:mm")}
                    </p>
                    <p className="text-xs line-clamp-2">{decodeHtmlEntities(p.original_body!)}</p>
                  </div>
                ))
              )
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
