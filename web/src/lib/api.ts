import type {
  DemoPreset,
  GetRunResponse,
  RunRequest,
  SseEvent,
  SseFinalCompleted,
  SseFinalInterrupted,
} from "../types/vedette";

export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "");

export const DEMO_PRESETS: DemoPreset[] = [
  {
    id: "backend-nyc",
    label: "Senior Backend Engineer, New York",
    tag: "Cached demo",
    request: {
      role: "Senior Backend Engineer",
      location: "New York, NY",
      seniority: "Senior",
      work_mode: "any",
      preferred_currency: "USD",
      demo_cache_key: "senior_backend_nyc",
    },
  },
  {
    id: "eng-texas",
    label: "Engineer, Texas",
    tag: "Cached demo · HITL",
    request: {
      role: "Engineer",
      location: "Texas",
      seniority: "",
      work_mode: "unspecified",
      preferred_currency: null,
      demo_cache_key: "engineer_texas",
    },
  },
];

export interface StreamHandlers {
  onNode: (node: string) => void;
  onInterrupted: (payload: SseFinalInterrupted) => void;
  onCompleted: (payload: SseFinalCompleted) => void;
  onError: (message: string) => void;
}

async function readSseStream(
  url: string,
  body: unknown,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (signal?.aborted) return;
    const msg = err instanceof Error ? err.message : "Network request failed";
    handlers.onError(`Unable to reach vedette API (${API_BASE}): ${msg}`);
    return;
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const text = await response.text();
      if (text) {
        try {
          const parsed = JSON.parse(text) as { detail?: unknown };
          detail =
            typeof parsed.detail === "string"
              ? parsed.detail
              : JSON.stringify(parsed.detail ?? text);
        } catch {
          detail = text;
        }
      }
    } catch {
      // keep status fallback
    }
    handlers.onError(`Server returned ${detail}`);
    return;
  }

  if (!response.body) {
    handlers.onError("Streaming response body was empty.");
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let receivedTerminal = false;

  const processLine = (rawLine: string) => {
    const line = rawLine.replace(/\r$/, "");
    if (!line || line.startsWith(":") || !line.startsWith("data:")) {
      return;
    }
    const payloadText = line.slice(5).trimStart();
    if (!payloadText) return;

    let parsed: SseEvent;
    try {
      parsed = JSON.parse(payloadText) as SseEvent;
    } catch {
      throw new Error(`Malformed SSE JSON payload: ${payloadText.slice(0, 120)}`);
    }

    if ("event" in parsed && parsed.event === "node") {
      handlers.onNode(parsed.node);
    } else if ("status" in parsed && parsed.status === "interrupted") {
      receivedTerminal = true;
      handlers.onInterrupted(parsed);
    } else if ("status" in parsed && parsed.status === "completed") {
      receivedTerminal = true;
      handlers.onCompleted(parsed);
    } else if ("status" in parsed && parsed.status === "error") {
      receivedTerminal = true;
      handlers.onError(parsed.error || "Run failed on the server.");
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let newlineIdx = buffer.indexOf("\n");
      while (newlineIdx !== -1) {
        const line = buffer.slice(0, newlineIdx);
        buffer = buffer.slice(newlineIdx + 1);
        processLine(line);
        newlineIdx = buffer.indexOf("\n");
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) {
      for (const tail of buffer.split("\n")) {
        processLine(tail);
      }
    }
    if (!receivedTerminal && !signal?.aborted) {
      handlers.onError("Stream ended unexpectedly before completion.");
    }
  } catch (err) {
    if (signal?.aborted) return;
    const msg = err instanceof Error ? err.message : "Stream read failed";
    handlers.onError(msg);
  } finally {
    reader.releaseLock();
  }
}

export function streamRun(
  request: RunRequest,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  return readSseStream(`${API_BASE}/runs/stream`, request, handlers, signal);
}

export function resumeRunStream(
  threadId: string,
  resume: unknown,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  return readSseStream(
    `${API_BASE}/runs/${encodeURIComponent(threadId)}/resume/stream`,
    { resume },
    handlers,
    signal,
  );
}

export async function getRun(threadId: string, signal?: AbortSignal): Promise<GetRunResponse> {
  const response = await fetch(`${API_BASE}/runs/${encodeURIComponent(threadId)}`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // ignore
    }
    throw new Error(`Failed to load run ${threadId}: ${detail}`);
  }
  return (await response.json()) as GetRunResponse;
}

export function formatCurrency(amount: number | null | undefined, currency: string): string {
  if (amount == null || Number.isNaN(amount)) return "—";
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: currency || "USD",
      maximumFractionDigits: 0,
    }).format(amount);
  } catch {
    return `${Math.round(amount).toLocaleString("en-US")} ${currency}`;
  }
}
