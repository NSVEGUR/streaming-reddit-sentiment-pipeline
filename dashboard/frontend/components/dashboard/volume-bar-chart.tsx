"use client";

import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { format } from "date-fns";
import type { DataPoint } from "@/lib/types";
import { VOLUME_BAR_COLOR } from "@/lib/chart-colors";

interface VolumeBarChartProps {
  data: DataPoint[];
  height?: number;
  dataKey?: string;
  xKey?: string;
  xData?: { label: string; value: number }[];
}

export function VolumeBarChart({ data, height = 200, dataKey = "total_count", xKey, xData }: VolumeBarChartProps) {
  const chartData = xData
    ? xData
    : data.map((p) => ({
        label: format(new Date(p.window_start_utc * 1000), "MMM d"),
        [dataKey]: p[dataKey as keyof DataPoint] as number,
      }));

  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={chartData} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
        <XAxis
          dataKey={xKey ?? "label"}
          tick={{ fontSize: 10, fill: "var(--muted-foreground)" }}
          interval="preserveStartEnd"
          tickLine={false}
        />
        <YAxis
          tick={{ fontSize: 10, fill: "var(--muted-foreground)" }}
          tickLine={false}
          axisLine={false}
          width={44}
        />
        <Tooltip
          contentStyle={{
            backgroundColor: "var(--card)",
            border: "1px solid var(--border)",
            borderRadius: "6px",
            fontSize: 11,
          }}
        />
        <Bar dataKey={dataKey} fill={VOLUME_BAR_COLOR} radius={[2, 2, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}
