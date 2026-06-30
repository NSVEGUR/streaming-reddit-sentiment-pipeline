"use client";

import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";

interface KpiItem {
  label: string;
  value: string | number;
  delta?: number;
  unit?: string;
  sublabel?: string;
}

interface KpiStripProps {
  items: KpiItem[];
  className?: string;
}

export function KpiStrip({ items, className }: KpiStripProps) {
  return (
    <div
      className={cn("grid gap-3", className)}
      style={{ gridTemplateColumns: `repeat(${items.length}, minmax(0, 1fr))` }}
    >
      {items.map((item) => (
        <Card key={item.label} className="py-3">
          <CardContent className="px-4 py-0">
            <p className="text-xs text-muted-foreground uppercase tracking-wide mb-1">
              {item.label}
            </p>
            <div className="flex items-baseline gap-1">
              <span className="text-2xl font-semibold tabular-nums">
                {item.value}
              </span>
              {item.unit && (
                <span className="text-sm text-muted-foreground">
                  {item.unit}
                </span>
              )}
            </div>
            {item.delta !== undefined && (
              <p
                className={cn(
                  "text-xs mt-0.5 font-medium",
                  item.delta > 0
                    ? "text-emerald-500"
                    : item.delta < 0
                      ? "text-red-500"
                      : "text-muted-foreground",
                )}
              >
                {item.delta > 0 ? "↑" : item.delta < 0 ? "↓" : "-"}{" "}
                {Math.abs(item.delta).toFixed(1)}%
              </p>
            )}
            {item.sublabel && (
              <p className="text-xs text-muted-foreground mt-0.5">
                {item.sublabel}
              </p>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
