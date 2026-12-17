import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/services/fields";
import { joinField } from "@/services/sharing";

/**
 * Join a shared field with a code (/fields/join, S6-41). The owner of the
 * field gives the code and puts the user's email on the field's list. On
 * success the user goes to the field.
 */
export default function JoinField() {
  const navigate = useNavigate();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [joining, setJoining] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setJoining(true);
    try {
      const result = await joinField(code.trim());
      navigate(`/fields/${result.field_id}`);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not reach the server. Try again.",
      );
      setJoining(false);
    }
  }

  return (
    <section className="mx-auto max-w-xl px-6 py-12">
      <h1 className="mb-8 text-3xl font-bold text-primary">Join a field</h1>
      <Card>
        <CardHeader>
          <CardTitle>Enter a join code</CardTitle>
          <CardDescription>
            Ask the owner of the field for the code. The owner must also add
            your email address to the field.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit}>
            <FieldGroup>
              {error && (
                <p className="text-sm text-destructive" role="alert">
                  {error}
                </p>
              )}
              <Field>
                <FieldLabel htmlFor="join-code">Join code</FieldLabel>
                <Input
                  id="join-code"
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={64}
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  required
                />
                <FieldDescription>
                  You join with the role that the owner gave your email. Other
                  members of the field will be able to see your email address.
                </FieldDescription>
              </Field>
              <Field>
                <Button
                  type="submit"
                  disabled={joining || !code.trim()}
                  className="sm:w-fit"
                >
                  {joining ? "Joining..." : "Join field"}
                </Button>
              </Field>
            </FieldGroup>
          </form>
        </CardContent>
      </Card>
    </section>
  );
}
