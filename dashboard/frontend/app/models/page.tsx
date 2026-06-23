"use client";

import { format } from "date-fns";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Progress } from "@/components/ui/progress";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { KpiStrip } from "@/components/dashboard/KpiStrip";
import { PlaceholderSection } from "@/components/dashboard/PlaceholderSection";
import { VolumeBarChart } from "@/components/dashboard/VolumeBarChart";
import { useModels } from "@/hooks/use-queries";

export default function ModelsPage() {
  const { data, isLoading, isError } = useModels();

  const versions = data?.versions ?? [];
  const latest = versions.find((v) => v.is_latest);

  const kpiItems = [
    { label: "Versions", value: versions.length },
    { label: "Production model", value: latest?.version ?? "—" },
    { label: "Prod accuracy", value: latest ? `${(latest.accuracy * 100).toFixed(1)}%` : "—" },
    { label: "Embedding", value: latest?.embedding ?? "—" },
    { label: "Retrain schedule", value: "Weekly" },
  ];

  const accuracyChartData = versions.map((v) => ({
    label: v.version,
    value: Math.round(v.accuracy * 1000) / 10,
  }));

  return (
    <div className="space-y-6 max-w-7xl">
      <div>
        <h1 className="text-2xl font-bold">Model Registry</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          P4 model versions, accuracy history, and A/B routing
        </p>
      </div>

      {isError && (
        <Alert variant="destructive">
          <AlertDescription>Failed to load model registry.</AlertDescription>
        </Alert>
      )}

      {isLoading ? (
        <div className="grid grid-cols-5 gap-3">
          {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-20" />)}
        </div>
      ) : (
        <KpiStrip items={kpiItems} />
      )}

      <div className="grid grid-cols-3 gap-4">
        <Card className="col-span-2">
          <CardHeader>
            <CardTitle className="text-sm">Model versions</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-40 w-full" />
            ) : versions.length === 0 ? (
              <p className="text-sm text-muted-foreground py-6 text-center">
                No model versions available. Mount the /models volume or wait for P4 to commit metadata.json.
              </p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Version</TableHead>
                    <TableHead>Trained</TableHead>
                    <TableHead>Samples</TableHead>
                    <TableHead>Accuracy</TableHead>
                    <TableHead>Embedding</TableHead>
                    <TableHead>Notes</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {versions.map((v) => (
                    <TableRow key={v.version}>
                      <TableCell className="font-medium">
                        <div className="flex items-center gap-2">
                          {v.version}
                          {v.is_latest && (
                            <Badge className="text-xs bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 border-emerald-500/40">
                              prod
                            </Badge>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="text-sm text-muted-foreground">
                        {format(new Date(v.trained_at_utc * 1000), "MMM d, yyyy")}
                      </TableCell>
                      <TableCell>{v.training_samples.toLocaleString()}</TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <Progress value={v.accuracy * 100} className="w-16 h-1.5" />
                          <span className="text-sm tabular-nums">
                            {(v.accuracy * 100).toFixed(1)}%
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-sm">{v.embedding}</TableCell>
                      <TableCell className="text-sm text-muted-foreground">{v.notes}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">Accuracy by version</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[200px] w-full" />
            ) : accuracyChartData.length === 0 ? (
              <div className="h-[200px] flex items-center justify-center">
                <p className="text-sm text-muted-foreground">No data</p>
              </div>
            ) : (
              <VolumeBarChart
                data={[]}
                xData={accuracyChartData}
                xKey="label"
                dataKey="value"
                height={200}
              />
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <PlaceholderSection label="Confusion matrix — pending P4-2 (add confusion_matrix to metadata.json)" />
        <PlaceholderSection label="Drift index — pending P5 drift metric in Schema C" />
      </div>
    </div>
  );
}
