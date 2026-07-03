"use client";

import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";
import { format } from "date-fns";
import type { DataPoint } from "@/lib/types";

interface StackedAreaChartProps {
  data: DataPoint[];
  keyword: string;
  height?: number;
}

export function StackedAreaChart({ data, height = 200 }: StackedAreaChartProps) {
  const chartData = data.map((p) => ({
    label: format(new Date(p.window_start_utc * 1000), "MMM d"),
    positive_pct: Math.round(p.positive_pct * 10) / 10,
    negative_pct: Math.round(p.negative_pct * 10) / 10,
  }));

  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={chartData} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
        <XAxis
          dataKey="label"
          tick={{ fontSize: 10, fill: "var(--muted-foreground)" }}
          interval="preserveStartEnd"
          tickLine={false}
        />
        <YAxis
          domain={[0, 100]}
          tick={{ fontSize: 10, fill: "var(--muted-foreground)" }}
          tickLine={false}
          axisLine={false}
          unit="%"
          width={36}
        />
        <Tooltip
          contentStyle={{
            backgroundColor: "var(--card)",
            border: "1px solid var(--border)",
            borderRadius: "6px",
            fontSize: 11,
          }}
          formatter={(v, name) => [
            `${v}%`,
            name === "positive_pct" ? "Positive" : "Negative",
          ]}
        />
        <Legend wrapperStyle={{ fontSize: 11 }} />
        <Area
          type="monotone"
          dataKey="positive_pct"
          name="Positive"
          stackId="1"
          stroke="var(--chart-1)"
          fill="var(--chart-1)"
          fillOpacity={0.75}
        />
        <Area
          type="monotone"
          dataKey="negative_pct"
          name="Negative"
          stackId="1"
          stroke="color-mix(in oklch, var(--chart-1) 40%, var(--card))"
          fill="color-mix(in oklch, var(--chart-1) 40%, var(--card))"
          fillOpacity={0.85}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
