import { FileText, Sparkles } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { formatMoment } from "@/lib/format";
import type { HealthSummary } from "@/services/fieldData";
import { cn } from "cn";

interface HealthSummaryCardProps {
  summary: HealthSummary;
}

/* Plain-language field health summary (S6-13). The API returns either an
  LLM-written text (source === "llm") or the deterministic template text
  (source === "template") while the worker is generating (pending === true) or
  when no LLM is configured. */
export default function HealthSummaryCard({ summary }: HealthSummaryCardProps) {
  const text = summary.text.trim();
  if (!text) return null;

  const isLlm = summary.source === "llm";
  const isPending = !isLlm && summary.pending === true;

  return (
    <Card className={cn(isLlm && "ring-primary/30 bg-primary/[0.03]")}>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="rounded-lg bg-primary/10 p-2 text-primary">
              {isLlm ? (
                <Sparkles className="size-5" aria-hidden="true" />
              ) : (
                <FileText className="size-5" aria-hidden="true" />
              )}
            </div>
            <div>
              <CardTitle>Health Summary</CardTitle>
              <p className="text-xs text-muted-foreground">
                {isLlm
                  ? "AI-generated from your field's simulation, weather, and alerts"
                  : "Overview of current crop stage and open alerts"}
              </p>
            </div>
          </div>

          {isLlm ? (
            <span className="inline-flex items-center gap-1 rounded-full bg-primary/15 px-2.5 py-0.5 text-xs font-medium whitespace-nowrap text-primary">
              <Sparkles className="size-3" aria-hidden="true" />
              AI summary
            </span>
          ) : isPending ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-0.5 text-xs font-medium whitespace-nowrap text-muted-foreground">
              <Spinner className="size-3" />
              Writing AI summary…
            </span>
          ) : null}
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        <p className="text-base leading-relaxed text-foreground">{text}</p>

        {isLlm && (
          <p className="text-xs text-muted-foreground">
            Generated {formatMoment(summary.updated_at)}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
