import type { components } from "@/shared/api-types";
import { apiFetch, errorDetail } from "./auth";
import { ApiError } from "./fields";

type Schemas = components["schemas"];

export type EventType = Schemas["EventType"];
export type FieldEventRead = Schemas["FieldEventRead"];
export type FieldEventCreate = Schemas["FieldEventCreate"];
export type FieldEventCreated = Schemas["FieldEventCreated"];
export type FieldEventDeleted = Schemas["FieldEventDeleted"];

async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const response = await apiFetch(path, init);
  if (!response.ok) {
    const message =
      response.status === 401
        ? "You are logged out. Log in again."
        : await errorDetail(response);
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

export function listFieldEvents(fieldId: string): Promise<FieldEventRead[]> {
  return requestJson<FieldEventRead[]>(
    `/fields/${encodeURIComponent(fieldId)}/events`,
  );
}

export function createFieldEvent(
  fieldId: string,
  body: FieldEventCreate,
): Promise<FieldEventCreated> {
  return requestJson<FieldEventCreated>(
    `/fields/${encodeURIComponent(fieldId)}/events`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function deleteFieldEvent(
  fieldId: string,
  eventId: number,
): Promise<FieldEventDeleted> {
  return requestJson<FieldEventDeleted>(
    `/fields/${encodeURIComponent(fieldId)}/events/${eventId}`,
    { method: "DELETE" },
  );
}
