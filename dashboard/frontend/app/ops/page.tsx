"use client";

import { format } from "date-fns";
import { CheckCircle2, AlertTriangle, HelpCircle, CircleDot } from "lucide-react";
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
import { KpiStrip } from "@/components/dashboard/KpiStrip";
import { PlaceholderSection } from "@/components/dashboard/PlaceholderSection";
import { usePipelineStatus, useKafkaTopics } from "@/hooks/use-queries";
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

export default function OpsPage() {
  const { data: pipelineData, isLoading: pipelineLoading, isError: pipelineError } = usePipelineStatus();
  const { data: kafkaData, isLoading: kafkaLoading } = useKafkaTopics();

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
    { label: "Firing alerts", value: 0, sublabel: "Mock mode" },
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
          <PlaceholderSection label="Flink job graph — connect to flink-jobmanager:8081 in Docker network (P2-1)" />
          <PlaceholderSection label="Alert rules — available in integration phase" />
        </div>
      </div>
    </div>
  );
}
