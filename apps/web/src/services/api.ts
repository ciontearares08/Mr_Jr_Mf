import { apiFetch, errorDetail } from "./auth";
import { ApiError, getDemoDate } from "./fields";

export { ApiError, getDemoDate };

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const message =
      response.status === 401
        ? "You are logged out. Log in again."
        : await errorDetail(response);
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

export async function setDemoDate(demoDate: string): Promise<string> {
  return json<string>(
    await apiFetch("/settings/demo-date", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(demoDate),
    }),
  );
}