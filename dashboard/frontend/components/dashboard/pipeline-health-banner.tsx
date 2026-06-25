"use client";

import { usePipelineStatus } from "@/hooks/use-queries";
import { cn } from "@/lib/utils";

export function PipelineHealthBanner() {
  const { data, isError } = usePipelineStatus();

  if (isError) {
    return (
      <div className="flex items-center gap-2 px-4 py-1.5 text-xs bg-destructive/10 border-b border-destructive/20 text-destructive">
        <span className="h-2 w-2 rounded-full bg-destructive shrink-0" />
        Backend unreachable - check that FastAPI is running on port 8000
      </div>
    );
  }

  if (!data) return null;

  const services = data.services;
  const allMock = services.every((s) => s.status === "mock");
  const degraded = services.filter((s) => s.status === "degraded").length;
  const unknown = services.filter((s) => s.status === "unknown").length;
  const ok = services.filter((s) => s.status === "ok").length;

  const status = allMock ? "mock" : degraded > 0 || unknown > 0 ? "warn" : "ok";

  return (
    <div
      className={cn(
        "flex items-center gap-2 px-4 py-1.5 text-xs border-b",
        status === "ok" &&
          "bg-emerald-500/10 border-emerald-500/20 text-emerald-600 dark:text-emerald-400",
        status === "warn" &&
          "bg-yellow-500/10 border-yellow-500/20 text-yellow-600 dark:text-yellow-400",
        status === "mock" && "bg-muted/50 border-border text-muted-foreground",
      )}
    >
      <span
        className={cn(
          "h-2 w-2 rounded-full shrink-0",
          status === "ok" && "bg-emerald-500",
          status === "warn" && "bg-yellow-500",
          status === "mock" && "bg-muted-foreground",
        )}
      />
      {status === "ok" && `All systems operational · ${ok} services healthy`}
      {status === "warn" &&
        degraded > 0 &&
        unknown === 0 &&
        `${degraded} service${degraded > 1 ? "s" : ""} degraded`}
      {status === "warn" &&
        degraded === 0 &&
        unknown > 0 &&
        `${unknown} service${unknown > 1 ? "s" : ""} unreachable · pipeline may be incomplete`}
      {status === "warn" &&
        degraded > 0 &&
        unknown > 0 &&
        `${degraded} degraded, ${unknown} unreachable`}
      {status === "mock" && "Mock mode - no live service probes"}
    </div>
  );
}
