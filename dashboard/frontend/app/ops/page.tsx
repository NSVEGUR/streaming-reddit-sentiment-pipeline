"use client";

import { format } from "date-fns";
import { CheckCircle2, AlertTriangle, HelpCircle, CircleDot, XCircle } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { KpiStrip } from "@/components/dashboard/kpi-strip";
import { usePipelineStatus, useKafkaTopics, useFlinkJobs, useAlerts } from "@/hooks/use-queries";
import type { ServiceStatus } from "@/lib/types";

function StatusIcon({ status }: { status: ServiceStatus["status"] }) {
  if (status === "ok") return <CheckCircle2 className="h-4 w-4 text-emerald-500" />;
  if (status === "degraded") return <AlertTriangle className="h-4 w-4 text-yellow-500" />;
  if (status === "mock") return <CircleDot className="h-4 w-4 text-muted-foreground" />;
  return <HelpCircle className="h-4 w-4 text-muted-foreground" />;
}

function statusBadgeVariant(status: ServiceStatus["status"]) {
  if (status === "ok") return "text-emerald-600 dark:text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
  if (status === "degraded") return "text-yellow-600 dark:text-yellow-400 border-yellow-500/40 bg-yellow-500/10";
  return "text-muted-foreground";
}

function flinkStateBadgeClass(state: string) {
  if (state === "RUNNING") return "text-emerald-600 dark:text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
  if (state === "FINISHED") return "text-blue-600 dark:text-blue-400 border-blue-500/40 bg-blue-500/10";
  if (state === "FAILED" || state === "CANCELED") return "text-destructive border-destructive/40 bg-destructive/10";
  return "text-muted-foreground";
}

function formatDuration(ms: number): string {
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

export default function OpsPage() {
  const { data: pipelineData, isLoading: pipelineLoading, isError: pipelineError } = usePipelineStatus();
  const { data: kafkaData, isLoading: kafkaLoading } = useKafkaTopics();
  const { data: flinkData } = useFlinkJobs();
  const { data: alertsData } = useAlerts();

  const services = pipelineData?.services ?? [];
  const topics = kafkaData?.topics ?? [];

  const okCount = services.filter((s) => s.status === "ok").length;
  const mockCount = services.filter((s) => s.status === "mock").length;
  const degradedCount = services.filter((s) => s.status === "degraded").length;
  const unknownCount = services.filter((s) => s.status === "unknown").length;

  const kpiItems = [
    { label: "Services ok", value: okCount, sublabel: `of ${services.length} total` },
    { label: "Mock services", value: mockCount },
    { label: "Degraded", value: degradedCount },
    { label: "Unknown", value: unknownCount },
    { label: "Firing alerts", value: alertsData?.alerts.length ?? 0 },
  ];

  return (
    <div className="space-y-6 max-w-7xl">
      <div>
        <h1 className="text-2xl font-bold">Ops & Pipeline</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Service health, Kafka topics, and infrastructure status
        </p>
      </div>

      {pipelineError && (
        <Alert variant="destructive">
          <AlertDescription>Failed to reach pipeline status endpoint.</AlertDescription>
        </Alert>
      )}

      {pipelineLoading ? (
        <div className="grid grid-cols-5 gap-3">
          {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20" />)}
        </div>
      ) : (
        <KpiStrip items={kpiItems} />
      )}

      {/* Service cards */}
      <div>
        <h2 className="text-sm font-medium mb-3">Services</h2>
        {pipelineLoading ? (
          <div className="grid grid-cols-4 gap-3">
            {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-24" />)}
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
            {services.map((svc) => (
              <Card key={svc.name} className="py-3">
                <CardContent className="px-4 py-0">
                  <div className="flex items-center gap-2 mb-2">
                    <StatusIcon status={svc.status} />
                    <span className="text-sm font-medium truncate">{svc.name}</span>
                  </div>
                  <Badge
                    variant="outline"
                    className={`text-xs ${statusBadgeVariant(svc.status)}`}
                  >
                    {svc.status}
                  </Badge>
                  <p className="text-xs text-muted-foreground mt-1.5">
                    {format(new Date(svc.checked_at_utc * 1000), "HH:mm:ss")}
                  </p>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-cols-3 gap-4">
        <Card className="col-span-2">
          <CardHeader>
            <CardTitle className="text-sm">Kafka topics</CardTitle>
          </CardHeader>
          <CardContent>
            {kafkaLoading ? (
              <Skeleton className="h-32 w-full" />
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Topic</TableHead>
                    <TableHead>Partitions</TableHead>
                    <TableHead>Lag</TableHead>
                    <TableHead>Msg in/s</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {topics.map((t) => (
                    <TableRow key={t.name}>
                      <TableCell className="font-mono text-xs">{t.name}</TableCell>
                      <TableCell>{t.partitions}</TableCell>
                      <TableCell>{t.lag}</TableCell>
                      <TableCell>{t.msg_in_rate.toFixed(1)}</TableCell>
                    </TableRow>
                  ))}
                  {topics.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={4} className="text-center text-muted-foreground">
                        No topics available
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <div className="space-y-4">
          {/* Flink jobs */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm flex items-center gap-2">
                Flink jobs
                {flinkData && !flinkData.reachable && (
                  <Badge variant="outline" className="text-xs text-muted-foreground">unreachable</Badge>
                )}
              </CardTitle>
            </CardHeader>
            <CardContent className="px-4 pb-4">
              {!flinkData ? (
                <Skeleton className="h-16 w-full" />
              ) : flinkData.jobs.length === 0 ? (
                <p className="text-xs text-muted-foreground">No jobs found</p>
              ) : (
                <div className="space-y-2">
                  {flinkData.jobs.map((job) => (
                    <div key={job.id} className="flex items-center justify-between gap-2">
                      <span className="text-xs truncate flex-1">{job.name}</span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <Badge variant="outline" className={`text-xs ${flinkStateBadgeClass(job.state)}`}>
                          {job.state}
                        </Badge>
                        <span className="text-xs text-muted-foreground">{formatDuration(job.duration_ms)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Alert rules */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm flex items-center gap-2">
                Alert rules
                {alertsData && alertsData.alerts.length > 0 && (
                  <Badge variant="outline" className="text-xs text-destructive border-destructive/40 bg-destructive/10">
                    {alertsData.alerts.length} firing
                  </Badge>
                )}
              </CardTitle>
            </CardHeader>
            <CardContent className="px-4 pb-4">
              {!alertsData ? (
                <Skeleton className="h-12 w-full" />
              ) : alertsData.alerts.length === 0 ? (
                <div className="flex items-center gap-2 text-xs text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  No alerts firing · all thresholds within range
                </div>
              ) : (
                <div className="space-y-2">
                  {alertsData.alerts.map((alert, i) => (
                    <div key={i} className="flex items-start gap-2">
                      {alert.level === "critical"
                        ? <XCircle className="h-3.5 w-3.5 text-destructive shrink-0 mt-0.5" />
                        : <AlertTriangle className="h-3.5 w-3.5 text-yellow-500 shrink-0 mt-0.5" />
                      }
                      <span className="text-xs">{alert.message}</span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
