/**
 * The state of data a page loads once, as one value instead of three
 * (`loading`, `error` and the data), so "loading and failed at once" or
 * "old rows under a new error" cannot happen.
 *
 *   loading --> ready (with the data)
 *   loading --> error (with a message)
 */
export type Load<T> =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; data: T };
