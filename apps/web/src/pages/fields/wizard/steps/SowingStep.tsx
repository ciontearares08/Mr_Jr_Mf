import {
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "cn";
import {
  formatDate,
  sowingError,
  type SowingInput,
  type SowingMode,
  type SowingRange,
} from "../../validations/sowingValidation";

type SowingStepProps = {
  sowing: SowingInput;
  // null while the demo date loads
  range: SowingRange | null;
  // Why the demo date could not be loaded
  rangeError: string | null;
  onChange: (sowing: SowingInput) => void;
};

const MODES: ReadonlyArray<{
  mode: SowingMode;
  label: string;
  description: string;
}> = [
  {
    mode: "window",
    label: "Sowing window",
    description:
      "You plan to sow between two days. The simulation picks the day from the weather.",
  },
  {
    mode: "date",
    label: "Sowing date",
    description: "You know the day you sow, or sowed, the field.",
  },
];

export default function SowingStep({
  sowing,
  range,
  rangeError,
  onChange,
}: SowingStepProps) {
  const error = range === null ? null : sowingError(sowing, range);

  return (
    <>
      <CardHeader>
        <CardTitle>Step 3: Sowing</CardTitle>
        <CardDescription>
          When is the wheat sown? Give the day, or a window to sow in.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {rangeError !== null && (
          <p className="text-sm text-destructive" role="alert">
            {rangeError}
          </p>
        )}
        {range === null && rangeError === null && (
          <div className="flex min-h-20 items-center justify-center">
            <Spinner className="size-6 text-primary" />
          </div>
        )}
        {range !== null && (
          <>
            <fieldset className="grid gap-2 sm:grid-cols-2">
              <legend className="sr-only">Sowing date or window</legend>
              {MODES.map(({ mode, label, description }) => (
                <label
                  key={mode}
                  className={cn(
                    "flex cursor-pointer gap-3 rounded-lg border p-3 text-sm transition-colors",
                    sowing.mode === mode
                      ? "border-primary bg-primary/10"
                      : "border-border hover:bg-muted",
                  )}
                >
                  <input
                    type="radio"
                    name="sowingMode"
                    value={mode}
                    checked={sowing.mode === mode}
                    onChange={() => onChange({ ...sowing, mode })}
                    className="mt-0.5 accent-primary"
                  />
                  <span>
                    <span className="block font-medium">{label}</span>
                    <span className="block text-muted-foreground">
                      {description}
                    </span>
                  </span>
                </label>
              ))}
            </fieldset>

            {sowing.mode === "date" ? (
              <div className="space-y-1.5">
                <Label htmlFor="sowing-date">Sowing date</Label>
                <Input
                  id="sowing-date"
                  type="date"
                  min={range.min}
                  max={range.max}
                  value={sowing.date}
                  aria-invalid={error !== null}
                  aria-describedby="sowing-help"
                  onChange={(e) => onChange({ ...sowing, date: e.target.value })}
                />
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="sowing-start">First day</Label>
                  <Input
                    id="sowing-start"
                    type="date"
                    min={range.min}
                    max={range.max}
                    value={sowing.start}
                    aria-invalid={error !== null}
                    aria-describedby="sowing-help"
                    onChange={(e) =>
                      onChange({ ...sowing, start: e.target.value })
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="sowing-end">Last day</Label>
                  <Input
                    id="sowing-end"
                    type="date"
                    min={range.min}
                    max={range.max}
                    value={sowing.end}
                    aria-invalid={error !== null}
                    aria-describedby="sowing-help"
                    onChange={(e) =>
                      onChange({ ...sowing, end: e.target.value })
                    }
                  />
                </div>
              </div>
            )}

            <p
              id="sowing-help"
              className={cn(
                "text-sm",
                error === null ? "text-muted-foreground" : "text-destructive",
              )}
              aria-live="polite"
            >
              {error ??
                `Winter wheat is sown in autumn: ${formatDate(range.min)} to ${formatDate(range.max)}.`}
            </p>
          </>
        )}
      </CardContent>
    </>
  );
}
