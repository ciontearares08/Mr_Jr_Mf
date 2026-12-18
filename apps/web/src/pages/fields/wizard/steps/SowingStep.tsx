import {
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import SowingFields from "../../SowingFields";
import type {
  SowingInput,
  SowingRange,
} from "../../validations/sowingValidation";

type SowingStepProps = {
  sowing: SowingInput;
  // null while the demo date loads
  range: SowingRange | null;
  // Why the demo date could not be loaded
  rangeError: string | null;
  onChange: (sowing: SowingInput) => void;
};

export default function SowingStep({
  sowing,
  range,
  rangeError,
  onChange,
}: SowingStepProps) {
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
          <SowingFields sowing={sowing} range={range} onChange={onChange} />
        )}
      </CardContent>
    </>
  );
}
