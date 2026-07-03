"use client";

import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { SystemModelsTab } from "@/components/dashboard/system-models-tab";
import { SystemOpsTab } from "@/components/dashboard/system-ops-tab";
import { SystemStreamTab } from "@/components/dashboard/system-stream-tab";

type SystemTab = "ops" | "models" | "stream";

function SystemPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const rawTab = searchParams.get("tab");
  const tab: SystemTab =
    rawTab === "models" || rawTab === "stream" ? rawTab : "ops";

  function onTabChange(next: string) {
    router.replace(`/system?tab=${next}`);
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">System</h1>
        <p className="text-sm text-muted-foreground mt-0.5">
          Pipeline health, model registry, and the live comment stream
        </p>
      </div>

      <Tabs value={tab} onValueChange={onTabChange}>
        <TabsList>
          <TabsTrigger value="ops">Ops</TabsTrigger>
          <TabsTrigger value="models">Models</TabsTrigger>
          <TabsTrigger value="stream">Stream</TabsTrigger>
        </TabsList>

        <TabsContent value="ops" className="mt-4">
          <SystemOpsTab />
        </TabsContent>
        <TabsContent value="models" className="mt-4">
          <SystemModelsTab />
        </TabsContent>
        <TabsContent value="stream" className="mt-4">
          <SystemStreamTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}

export default function SystemPage() {
  return (
    <Suspense>
      <SystemPageContent />
    </Suspense>
  );
}
