import { z } from "zod";
import { ENGINE_BASE } from "../../features/data/http/request";
import { authorizedFetch } from "../../shared/api/client";

/**
 * The engine API as the browser reaches it: Brain forwards `/brain/data/engine/v1` to the engine's `/api/v1`, with the
 * signed-in person's token (`authorizedFetch` adds it and renews it once on a 401).
 */
export const API = ENGINE_BASE;

export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status = 0,
    public requestId?: string,
  ) {
    super(message);
  }
}

async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    return await authorizedFetch(API + path, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init.headers as Record<string, string> | undefined),
      },
      signal: init.signal ?? AbortSignal.timeout(30000),
    });
  } catch {
    throw new ApiError(
      "connection",
      "The connection was interrupted. Your work is kept; reconnect and try again.",
    );
  }
}

async function failure(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  const detail = Array.isArray(body?.detail)
    ? body.detail.map((d: { msg: string }) => d.msg).join(". ")
    : typeof body?.detail === "string"
      ? body.detail
      : null;
  const refused = response.status === 403;
  return new ApiError(
    body?.error?.code ?? body?.code ?? (refused ? "forbidden" : response.status === 404 ? "not_found" : "request_failed"),
    body?.error?.message ??
      detail ??
      (refused ? "Your role does not include this." : "This request could not be completed."),
    response.status,
    body?.request_id ?? response.headers.get("X-Request-ID") ?? undefined,
  );
}

export async function api<T>(
  path: string,
  schema: z.ZodType<T>,
  init: RequestInit = {},
): Promise<T> {
  const response = await send(path, init);
  if (!response.ok) throw await failure(response);
  if (response.status === 204) return schema.parse(null);
  const body = await response.json().catch(() => null);
  const parsed = schema.safeParse(body);
  if (!parsed.success) {
    console.warn("Response did not match the contract", path, parsed.error.issues);
    throw new ApiError(
      "response_contract",
      "This response did not match the expected shape, so it is not shown.",
      502,
    );
  }
  return parsed.data;
}

/** A file response (CSV, PDF): returns the blob and the server's file name. */
export async function apiFile(path: string, init: RequestInit = {}) {
  const response = await send(path, init);
  if (!response.ok) throw await failure(response);
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? "download";
  return { blob: await response.blob(), name };
}

export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const jsonPost = (body: unknown, key?: string): RequestInit => ({
  method: "POST",
  body: JSON.stringify(body),
  headers: key ? { "Idempotency-Key": key } : {},
});

export const jsonPatch = (body: unknown): RequestInit => ({
  method: "PATCH",
  body: JSON.stringify(body),
});

export const nothing = z.unknown();

export function queryString(values: Record<string, string | undefined | null>) {
  const params = new URLSearchParams(
    Object.entries(values).filter((entry): entry is [string, string] => !!entry[1]),
  );
  return params.size ? "?" + params.toString() : "";
}

export const isModelUnavailable = (error: unknown) =>
  error instanceof ApiError && (error.code === "model_unavailable" || error.status === 503);

/** The engine refused the person: show a refusal, not a failure. */
export const isForbidden = (error: unknown) => error instanceof ApiError && (error.status === 403 || error.code === "forbidden");
