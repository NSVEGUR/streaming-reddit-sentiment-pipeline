"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import {
  ArrowUpDown,
  TrendingUp,
  TrendingDown,
  Minus,
  ChevronRight,
  Loader2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type { KeywordSummary } from "@/lib/types";
import { format } from "date-fns";
import { groupColor, sentimentColor } from "@/lib/chart-colors";

type SortKey =
  | "keyword"
  | "latest_positive_pct"
  | "delta_24h"
  | "total_count_24h";

interface WatchlistTableProps {
  keywords: KeywordSummary[];
  groups?: Record<string, string[]>;
  isLoading?: boolean;
}

export function WatchlistTable({ keywords, groups, isLoading }: WatchlistTableProps) {
  const groupNames = Object.keys(groups ?? {});
  const router = useRouter();
  const [sortKey, setSortKey] = useState<SortKey>("latest_positive_pct");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  function toggleSort(key: SortKey) {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("desc");
    }
  }

  const sorted = [...keywords].sort((a, b) => {
    const av = a[sortKey];
    const bv = b[sortKey];
    if (typeof av === "string" && typeof bv === "string") {
      return sortDir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av);
    }
    const an = av ?? (sortDir === "asc" ? Infinity : -Infinity);
    const bn = bv ?? (sortDir === "asc" ? Infinity : -Infinity);
    return sortDir === "asc"
      ? (an as number) - (bn as number)
      : (bn as number) - (an as number);
  });

  function SortButton({ col }: { col: SortKey }) {
    return (
      <Button
        variant="ghost"
        size="sm"
        className="h-7 px-1 -ml-1"
        onClick={() => toggleSort(col)}
      >
        <ArrowUpDown className="h-3.5 w-3.5" />
      </Button>
    );
  }

  if (isLoading) {
    return (
      <div className="space-y-2">
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>
            Keyword <SortButton col="keyword" />
          </TableHead>
          <TableHead>
            Positive % <SortButton col="latest_positive_pct" />
          </TableHead>
          <TableHead>
            24h Δ <SortButton col="delta_24h" />
          </TableHead>
          <TableHead className="hidden sm:table-cell">
            24h Comments <SortButton col="total_count_24h" />
          </TableHead>
          <TableHead className="hidden md:table-cell">Last seen</TableHead>
          <TableHead className="w-6" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {sorted.map((kw) => (
          <TableRow
            key={kw.keyword}
            className="cursor-pointer hover:bg-muted/50 group/row"
            onClick={() =>
              router.push(`/keyword/${encodeURIComponent(kw.keyword)}`)
            }
          >
            <TableCell className="font-medium">
              <div className="flex items-center gap-2">
                {kw.keyword}
                {kw.group && (
                  <Badge
                    variant="outline"
                    className="hidden sm:inline-flex text-[10px] py-0 px-1.5 font-normal"
                    style={{
                      borderColor: groupColor(kw.group, groupNames) + "60",
                      color: groupColor(kw.group, groupNames),
                    }}
                  >
                    {kw.group}
                  </Badge>
                )}
                {kw.backfill_status === "running" && (
                  <Badge
                    variant="outline"
                    className="text-[10px] py-0 px-1.5 font-normal gap-1 text-muted-foreground"
                  >
                    <Loader2 className="h-2.5 w-2.5 animate-spin" />
                    Backfilling…
                  </Badge>
                )}
                {kw.backfill_status === "failed" && (
                  <Badge
                    variant="outline"
                    className="text-[10px] py-0 px-1.5 font-normal text-destructive border-destructive/40"
                  >
                    Backfill failed
                  </Badge>
                )}
              </div>
            </TableCell>
            <TableCell>
              <div className="flex items-center gap-2">
                <div className="w-10 sm:w-16 h-1.5 rounded-full bg-muted overflow-hidden shrink-0">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${kw.latest_positive_pct}%`,
                      background: sentimentColor(kw.latest_positive_pct),
                    }}
                  />
                </div>
                <span>{kw.latest_positive_pct.toFixed(1)}%</span>
              </div>
            </TableCell>
            <TableCell>
              {kw.delta_24h == null ? (
                <span className="text-muted-foreground text-xs">-</span>
              ) : (
                <span
                  className={
                    kw.delta_24h > 0
                      ? "text-emerald-500 flex items-center gap-0.5"
                      : kw.delta_24h < 0
                        ? "text-red-500 flex items-center gap-0.5"
                        : "text-muted-foreground flex items-center gap-0.5"
                  }
                >
                  {kw.delta_24h > 0 ? (
                    <TrendingUp className="h-3.5 w-3.5" />
                  ) : kw.delta_24h < 0 ? (
                    <TrendingDown className="h-3.5 w-3.5" />
                  ) : (
                    <Minus className="h-3.5 w-3.5" />
                  )}
                  {kw.delta_24h > 0 ? "+" : ""}
                  {kw.delta_24h.toFixed(1)}%
                </span>
              )}
            </TableCell>
            <TableCell className="hidden sm:table-cell">
              {kw.total_count_24h.toLocaleString()}
            </TableCell>
            <TableCell className="hidden md:table-cell text-muted-foreground text-sm">
              {kw.last_seen_utc ? (
                format(new Date(kw.last_seen_utc * 1000), "MMM d, HH:mm")
              ) : (
                <span className="italic text-xs">waiting for data…</span>
              )}
            </TableCell>
            <TableCell>
              <ChevronRight className="h-4 w-4 text-muted-foreground opacity-0 group-hover/row:opacity-100 transition-opacity" />
            </TableCell>
          </TableRow>
        ))}
        {sorted.length === 0 && (
          <TableRow>
            <TableCell
              colSpan={5}
              className="text-center text-muted-foreground py-8"
            >
              No keywords tracked yet. Add some below.
            </TableCell>
          </TableRow>
        )}
      </TableBody>
    </Table>
    </div>
  );
}
