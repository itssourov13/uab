"use client";

import { useEffect, useRef, useState } from "react";
import { connectTaskEvents, type SseConnectionState } from "@/lib/sse/taskEvents";
import { getControlApiUrl } from "@/lib/api/config";
import { loadSession } from "@/lib/auth/session";
import { Badge } from "@/components/ui/Badge";

const MAX_EVENTS = 200;

type Ev = {
  id?: string;
  type?: string;
  event?: string;
  ts?: string;
  timestamp?: string;
  sequence?: number;
  [key: string]: unknown;
};

function eventKey(e: Ev, i: number) {
  return String(e.id || e.sequence || `${e.ts}-${e.type}-${i}`);
}

export function EventTimeline({ taskId }: { taskId: string }) {
  const [events, setEvents] = useState<Ev[]>([]);
  const [conn, setConn] = useState<SseConnectionState>("connecting");
  const seen = useRef(new Set<string>());

  useEffect(() => {
    seen.current.clear();
    setEvents([]);
    setConn("connecting");
    const session = loadSession();
    const close = connectTaskEvents(
      getControlApiUrl(),
      taskId,
      {
        token: session.token || process.env.NEXT_PUBLIC_CONTROL_API_TOKEN,
        proxyPath: `/api/sse/tasks/${encodeURIComponent(taskId)}`,
      },
      {
        onOpen: () => setConn("open"),
        onError: () => setConn("error"),
        onMessage: (data) => {
          const e = (typeof data === "object" && data ? data : { type: "message", raw: data }) as Ev;
          const k = eventKey(e, seen.current.size);
          if (seen.current.has(k)) return;
          seen.current.add(k);
          setEvents((prev) => {
            const next = [...prev, e];
            return next.length > MAX_EVENTS ? next.slice(-MAX_EVENTS) : next;
          });
        },
      }
    );
    return () => {
      close();
      setConn("closed");
    };
  }, [taskId]);

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium text-ink" id="live-events-heading">
          Live events
        </h3>
        <Badge
          status={conn === "open" ? "running" : conn === "error" ? "failed" : "pending"}
        >
          <span className="sr-only">SSE connection: </span>
          SSE {conn}
        </Badge>
      </div>
      <p className="sr-only" aria-live="polite">
        {conn === "open"
          ? "Live event stream connected."
          : conn === "error"
            ? "Live event stream error."
            : conn === "connecting"
              ? "Connecting to event stream."
              : "Event stream closed."}
      </p>
      {events.length === 0 ? (
        <p className="text-sm text-ink-muted">
          {conn === "connecting" ? "Connecting…" : "No events yet."}
        </p>
      ) : (
        <ol className="max-h-96 space-y-2 overflow-y-auto overflow-x-auto border-l border-surface-border pl-4 break-words" aria-labelledby="live-events-heading">
          {events.map((e, i) => (
            <li key={eventKey(e, i)} className="relative text-sm">
              <span className="absolute -left-[1.15rem] top-1.5 h-2 w-2 rounded-full bg-status-info" />
              <div className="flex flex-wrap gap-2">
                <span className="font-mono text-xs text-ink-muted">
                  {String(e.timestamp || e.ts || "")}
                </span>
                <span className="font-medium text-ink">
                  {String(e.type || e.event || "event")}
                </span>
                {e.sequence != null && (
                  <span className="text-xs text-ink-subtle">#{String(e.sequence)}</span>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
