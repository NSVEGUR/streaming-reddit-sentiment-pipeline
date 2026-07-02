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
import { KpiStrip } from "@/components/dashboard/kpi-strip";
import { VolumeBarChart } from "@/components/dashboard/volume-bar-chart";
import { useModels, useDrift } from "@/hooks/use-queries";

function driftColor(score: number) {
  if (score < 3)
    return "text-emerald-600 dark:text-emerald-400 border-emerald-500/40 bg-emerald-500/10";
  if (score < 6)
    return "text-yellow-600 dark:text-yellow-400 border-yellow-500/40 bg-yellow-500/10";
  return "text-destructive border-destructive/40 bg-destructive/10";
}

export default function ModelsPage() {
  const { data, isLoading, isError } = useModels();
  const { data: driftData } = useDrift();

  const versions = data?.versions ?? [];
  const latest = versions.find((v) => v.is_latest);

  const kpiItems = [
    { label: "Versions", value: versions.length },
    { label: "Production model", value: latest?.version ?? "-" },
    {
      label: "Prod accuracy",
      value: latest ? `${(latest.accuracy * 100).toFixed(1)}%` : "-",
    },
    { label: "Embedding", value: latest?.embedding ?? "-" },
    { label: "Retrain schedule", value: "Weekly" },
  ];

  const accuracyChartData = versions.map((v) => ({
    label: v.version,
    value: Math.round(v.accuracy * 1000) / 10,
  }));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Model Registry</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Trained model versions, accuracy history, and performance comparison
        </p>
      </div>

      {isError && (
        <Alert variant="destructive">
          <AlertDescription>Failed to load model registry.</AlertDescription>
        </Alert>
      )}

      {isLoading ? (
        <div className="grid grid-cols-5 gap-3">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-20" />
          ))}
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
                No model versions available. Ensure the model registry volume is
                mounted and training has completed.
              </p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Version</TableHead>
                    <TableHead>Trained</TableHead>
                    <TableHead>Samples</TableHead>
                    <TableHead>Accuracy</TableHead>
                    <TableHead>Precision</TableHead>
                    <TableHead>Recall</TableHead>
                    <TableHead>F1</TableHead>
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
                        {format(
                          new Date(v.trained_at_utc * 1000),
                          "MMM d, yyyy",
                        )}
                      </TableCell>
                      <TableCell>
                        {v.training_samples.toLocaleString()}
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <Progress
                            value={v.accuracy * 100}
                            className="w-16 h-1.5"
                          />
                          <span className="text-sm tabular-nums">
                            {(v.accuracy * 100).toFixed(1)}%
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="text-sm tabular-nums">
                        {v.precision != null
                          ? `${(v.precision * 100).toFixed(1)}%`
                          : "-"}
                      </TableCell>
                      <TableCell className="text-sm tabular-nums">
                        {v.recall != null
                          ? `${(v.recall * 100).toFixed(1)}%`
                          : "-"}
                      </TableCell>
                      <TableCell className="text-sm tabular-nums">
                        {v.f1 != null ? `${(v.f1 * 100).toFixed(1)}%` : "-"}
                      </TableCell>
                      <TableCell className="text-sm">{v.embedding}</TableCell>
                      <TableCell className="text-sm text-muted-foreground">
                        {v.notes}
                      </TableCell>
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

      {/* Model comparison - only shown when 2+ versions exist */}
      {versions.length >= 2 &&
        (() => {
          const prev = versions[versions.length - 2];
          const curr = versions[versions.length - 1];
          const accDelta =
            Math.round((curr.accuracy - prev.accuracy) * 1000) / 10;
          const sampleDelta =
            Math.round((curr.training_samples / prev.training_samples) * 10) /
            10;
          const prevFn = prev.confusion_matrix?.[1]?.[0] ?? null;
          const currFn = curr.confusion_matrix?.[1]?.[0] ?? null;
          const fnDelta =
            prevFn !== null && currFn !== null ? prevFn - currFn : null;
          const precDelta =
            prev.precision != null && curr.precision != null
              ? Math.round((curr.precision - prev.precision) * 1000) / 10
              : null;
          const recDelta =
            prev.recall != null && curr.recall != null
              ? Math.round((curr.recall - prev.recall) * 1000) / 10
              : null;
          const f1Delta =
            prev.f1 != null && curr.f1 != null
              ? Math.round((curr.f1 - prev.f1) * 1000) / 10
              : null;
          return (
            <Card className="border-primary/20 bg-primary/5">
              <CardHeader className="pb-2">
                <CardTitle className="text-sm flex items-center gap-2">
                  Retraining improvement - {prev.version} → {curr.version}
                  <Badge className="text-xs bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 border-emerald-500/40">
                    +{accDelta}% accuracy
                  </Badge>
                </CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-3 gap-4 text-sm">
                  <div>
                    <p className="text-xs text-muted-foreground mb-1">
                      Accuracy
                    </p>
                    <p className="font-medium">
                      {(prev.accuracy * 100).toFixed(1)}% →{" "}
                      {(curr.accuracy * 100).toFixed(1)}%
                    </p>
                    <p className="text-xs text-emerald-600 dark:text-emerald-400">
                      +{accDelta}%
                    </p>
                  </div>
                  <div>
                    <p className="text-xs text-muted-foreground mb-1">
                      Training samples
                    </p>
                    <p className="font-medium">
                      {prev.training_samples.toLocaleString()} →{" "}
                      {curr.training_samples.toLocaleString()}
                    </p>
                    <p className="text-xs text-emerald-600 dark:text-emerald-400">
                      {sampleDelta}× more data
                    </p>
                  </div>
                  {fnDelta !== null && (
                    <div>
                      <p className="text-xs text-muted-foreground mb-1">
                        False negatives reduced
                      </p>
                      <p className="font-medium">
                        {prevFn?.toLocaleString()} → {currFn?.toLocaleString()}
                      </p>
                      <p className="text-xs text-emerald-600 dark:text-emerald-400">
                        {fnDelta > 0
                          ? `−${fnDelta.toLocaleString()} fewer`
                          : "same"}
                      </p>
                    </div>
                  )}
                  {precDelta !== null && (
                    <div>
                      <p className="text-xs text-muted-foreground mb-1">
                        Precision
                      </p>
                      <p className="font-medium">
                        {(prev.precision! * 100).toFixed(1)}% →{" "}
                        {(curr.precision! * 100).toFixed(1)}%
                      </p>
                      <p
                        className={`text-xs ${precDelta >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-destructive"}`}
                      >
                        {precDelta >= 0 ? `+${precDelta}%` : `${precDelta}%`}
                      </p>
                    </div>
                  )}
                  {recDelta !== null && (
                    <div>
                      <p className="text-xs text-muted-foreground mb-1">
                        Recall
                      </p>
                      <p className="font-medium">
                        {(prev.recall! * 100).toFixed(1)}% →{" "}
                        {(curr.recall! * 100).toFixed(1)}%
                      </p>
                      <p
                        className={`text-xs ${recDelta >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-destructive"}`}
                      >
                        {recDelta >= 0 ? `+${recDelta}%` : `${recDelta}%`}
                      </p>
                    </div>
                  )}
                  {f1Delta !== null && (
                    <div>
                      <p className="text-xs text-muted-foreground mb-1">
                        F1 Score
                      </p>
                      <p className="font-medium">
                        {(prev.f1! * 100).toFixed(1)}% →{" "}
                        {(curr.f1! * 100).toFixed(1)}%
                      </p>
                      <p
                        className={`text-xs ${f1Delta >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-destructive"}`}
                      >
                        {f1Delta >= 0 ? `+${f1Delta}%` : `${f1Delta}%`}
                      </p>
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          );
        })()}

      <div className="grid grid-cols-3 gap-4">
        {/* Confusion Matrix */}
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">
              Confusion matrix - {latest?.version ?? "latest"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <Skeleton className="h-[160px] w-full" />
            ) : !latest?.confusion_matrix ? (
              <p className="text-xs text-muted-foreground py-4 text-center">
                Not yet available - waiting for model training output
              </p>
            ) : (
              (() => {
                const [[tn, fp], [fn, tp]] = latest.confusion_matrix;
                const total = tn + fp + fn + tp;
                const cells = [
                  {
                    label: "TN",
                    value: tn,
                    sub: "True Negative",
                    color: "bg-emerald-500/25 text-emerald-600 dark:text-emerald-300 border border-emerald-500/30",
                  },
                  {
                    label: "FP",
                    value: fp,
                    sub: "False Positive",
                    color: "bg-amber-500/20 text-amber-600 dark:text-amber-300 border border-amber-500/30",
                  },
                  {
                    label: "FN",
                    value: fn,
                    sub: "False Negative",
                    color: "bg-amber-500/20 text-amber-600 dark:text-amber-300 border border-amber-500/30",
                  },
                  {
                    label: "TP",
                    value: tp,
                    sub: "True Positive",
                    color: "bg-emerald-500/25 text-emerald-600 dark:text-emerald-300 border border-emerald-500/30",
                  },
                ];
                return (
                  <div className="space-y-2">
                    <div className="flex gap-2 text-xs text-muted-foreground mb-1">
                      <span className="w-1/2 text-center">Predicted Neg</span>
                      <span className="w-1/2 text-center">Predicted Pos</span>
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      {cells.map((c) => (
                        <div
                          key={c.label}
                          className={`rounded-lg p-3 text-center ${c.color}`}
                        >
                          <div className="text-lg font-bold">
                            {c.value.toLocaleString()}
                          </div>
                          <div className="text-xs font-medium">{c.label}</div>
                          <div className="text-xs opacity-75">{c.sub}</div>
                          <div className="text-xs opacity-60">
                            {((c.value / total) * 100).toFixed(1)}%
                          </div>
                        </div>
                      ))}
                    </div>
                    <p className="text-xs text-muted-foreground text-center">
                      Total test samples: {total.toLocaleString()}
                    </p>
                  </div>
                );
              })()
            )}
          </CardContent>
        </Card>

        {/* Drift Index */}
        <Card className="col-span-2">
          <CardHeader className="pb-2">
            <CardTitle className="text-sm flex items-center gap-2">
              Drift index
              {driftData && (
                <Badge
                  variant="outline"
                  className={`text-xs ${driftColor(driftData.drift_score)}`}
                >
                  {driftData.drift_score.toFixed(2)} σ
                </Badge>
              )}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {!driftData ? (
              <Skeleton className="h-[160px] w-full" />
            ) : (
              <div className="space-y-2">
                <p className="text-xs text-muted-foreground mb-3">
                  Std deviation of positive_pct over last 7 days. Low = stable
                  predictions.
                </p>
                {driftData.keywords.map((k) => (
                  <div
                    key={k.keyword}
                    className="flex items-center justify-between gap-2 text-xs"
                  >
                    <span className="font-medium w-28 shrink-0 truncate">
                      {k.keyword}
                    </span>
                    <div className="flex-1 h-1.5 bg-muted rounded-full overflow-hidden">
                      <div
                        className="h-full bg-chart-1 rounded-full"
                        style={{
                          width: `${Math.min(100, (k.std_dev / 10) * 100)}%`,
                        }}
                      />
                    </div>
                    <span className="tabular-nums w-20 shrink-0 text-right text-muted-foreground">
                      {k.mean_pct}% ±{k.std_dev}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
