
import type {
  AnalyzeRequest,
  AnalyzeResponse,
  GeocodeResult,
  HeatmapResponse,
  LatLon,
  RulesResponse,
} from "./types";

const API_URL = import.meta.env.VITE_API_URL?.trim();

if (import.meta.env.PROD && !API_URL) {
  throw new Error(
    "VITE_API_URL is missing. Configure your production backend URL in Vercel.",
  );
}

const BASE = (
  API_URL || "http://localhost:8000/api"
).replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

/** Flatten DRF validation details into one readable sentence. */
function describeDetails(details: unknown, prefix = ""): string[] {
  if (typeof details === "string") {
    return [prefix ? `${prefix}: ${details}` : details];
  }

  if (Array.isArray(details)) {
    return details.flatMap((d) => describeDetails(d, prefix));
  }

  if (details && typeof details === "object") {
    return Object.entries(details).flatMap(([k, v]) =>
      describeDetails(
        v,
        k === "non_field_errors"
          ? prefix
          : prefix
            ? `${prefix} ${k}`
            : k,
      ),
    );
  }

  return [];
}

async function request<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  let res: Response;

  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...init?.headers,
      },
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;

    throw new ApiError(
      "Cannot reach the server. Check your connection and try again.",
      0,
    );
  }

  const body = await res.json().catch(() => null);

  if (!res.ok) {
    const detail = describeDetails(body?.details).join(" ");

    const msg = body?.error
      ? detail
        ? `${body.error}. ${detail}`
        : body.error
      : `Request failed (${res.status})`;

    throw new ApiError(msg, res.status);
  }

  return body as T;
}

export const api = {
  geocode: async (q: string, signal?: AbortSignal) =>
    (
      await request<{ results: GeocodeResult[] }>(
        `/geocode/?q=${encodeURIComponent(q)}`,
        { signal },
      )
    ).results,

  analyze: (body: AnalyzeRequest) =>
    request<AnalyzeResponse>("/analyze/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  rules: () => request<RulesResponse>("/rules/"),

  heatmap: (
    body: {
      points: LatLon[];
      departure_time: string;
      load_weight: number;
    },
  ) =>
    request<HeatmapResponse>("/heatmap/", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
