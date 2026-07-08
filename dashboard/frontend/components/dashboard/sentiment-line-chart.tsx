"use client";

import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  ReferenceLine,
} from "recharts";
import { format } from "date-fns";
import type { DataPoint } from "@/lib/types";
import { CATEGORICAL as CHART_COLORS } from "@/lib/chart-colors";

interface SentimentLineChartProps {
  series: Record<string, DataPoint[]>;
  height?: number;
  showAnnotations?: boolean;
  minWidth?: number;
}

function buildChartData(series: Record<string, DataPoint[]>) {
  const keywords = Object.keys(series);
  if (keywords.length === 0) return [];

  const byKeyword: Record<string, Map<number, DataPoint>> = {};
  const allTimestamps = new Set<number>();
  keywords.forEach((kw) => {
    byKeyword[kw] = new Map();
    (series[kw] ?? []).forEach((p) => {
      byKeyword[kw].set(p.window_start_utc, p);
      allTimestamps.add(p.window_start_utc);
    });
  });

  return Array.from(allTimestamps)
    .sort((a, b) => a - b)
    .map((ts) => {
      const entry: Record<string, number | string> = {
        ts,
        label: format(new Date(ts * 1000), "MMM d HH:mm"),
      };
      keywords.forEach((kw) => {
        const p = byKeyword[kw].get(ts);
        if (p) entry[kw] = Math.round(p.positive_pct * 10) / 10;
      });
      return entry;
    });
}

export function SentimentLineChart({
  series,
  height = 280,
  showAnnotations = false,
  minWidth,
}: SentimentLineChartProps) {
  const keywords = Object.keys(series);
  const data = buildChartData(series);

  const spikeIndices: number[] = [];
  if (showAnnotations && series["Android"]) {
    series["Android"].forEach((p, i) => {
      if (p.positive_pct < 50) spikeIndices.push(i);
    });
  }

  const chart = (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 24, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
        <XAxis
          dataKey="label"
          tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
          interval="preserveStartEnd"
          tickLine={false}
        />
        <YAxis
          domain={[0, 100]}
          tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
          tickLine={false}
          axisLine={false}
          unit="%"
          width={40}
        />
        <Tooltip
          contentStyle={{
            backgroundColor: "var(--card)",
            border: "1px solid var(--border)",
            borderRadius: "6px",
            fontSize: 12,
          }}
          formatter={(v, name) => [`${v}%`, String(name)]}
          labelFormatter={(label) => label}
        />
        {keywords.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
        {spikeIndices.length > 0 && (
          <ReferenceLine
            x={data[spikeIndices[0]]?.label}
            stroke="var(--destructive)"
            strokeDasharray="4 2"
            label={{ value: "Controversy spike", position: "top", fontSize: 11, fill: "var(--destructive)" }}
          />
        )}
        {keywords.map((kw, idx) => (
          <Line
            key={kw}
            type="monotone"
            dataKey={kw}
            stroke={CHART_COLORS[idx % CHART_COLORS.length]}
            dot={false}
            strokeWidth={2}
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );

  if (!minWidth) return chart;

  return (
    <div className="overflow-x-auto">
      <div style={{ minWidth }}>{chart}</div>
    </div>
  );
}
