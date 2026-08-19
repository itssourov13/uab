/**
 * SSE for Control API task events.
 * Prefer same-origin BFF when available; optional access_token only as last resort for local dev.
 */

export type SseHandlers = {
  onMessage?: (data: unknown) => void;
  onError?: (err: Event) => void;
  onOpen?: () => void;
};

export type SseConnectionState = "connecting" | "open" | "error" | "closed";

export function connectTaskEvents(
  baseUrl: string,
  taskId: string,
  options: {
    token?: string | null;
    /** Same-origin path e.g. /api/sse/tasks/{id} if BFF exists */
    proxyPath?: string;
    lastEventId?: string | null;
  },
  handlers: SseHandlers
): () => void {
  let url: URL;
  if (options.proxyPath) {
    url = new URL(options.proxyPath, typeof window !== "undefined" ? window.location.origin : baseUrl);
  } else {
    url = new URL(
      `${baseUrl.replace(/\/$/, "")}/agent/v1/tasks/${encodeURIComponent(taskId)}/events`
    );
    // Dev-only fallback; production should use BFF/cookie (documented limitation).
    if (options.token && process.env.NODE_ENV === "development") {
      url.searchParams.set("access_token", options.token);
    }
  }
  if (options.lastEventId) {
    url.searchParams.set("cursor", options.lastEventId);
  }

  const es = new EventSource(url.toString());
  es.onopen = () => handlers.onOpen?.();
  es.onerror = (e) => handlers.onError?.(e);
  es.onmessage = (ev) => {
    try {
      handlers.onMessage?.(JSON.parse(ev.data));
    } catch {
      handlers.onMessage?.(ev.data);
    }
  };
  return () => {
    es.close();
  };
}
