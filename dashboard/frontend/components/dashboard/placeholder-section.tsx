import { Card, CardContent } from "@/components/ui/card";
import { Lock } from "lucide-react";
import { cn } from "@/lib/utils";

interface PlaceholderSectionProps {
  label: string;
  className?: string;
}

export function PlaceholderSection({ label, className }: PlaceholderSectionProps) {
  return (
    <Card className={cn("flex items-center justify-center min-h-[120px] opacity-50 border-dashed", className)}>
      <CardContent className="flex flex-col items-center gap-2 py-6 text-center">
        <Lock className="h-5 w-5 text-muted-foreground" />
        <p className="text-sm text-muted-foreground max-w-[220px]">{label}</p>
      </CardContent>
    </Card>
  );
}
