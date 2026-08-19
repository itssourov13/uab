"use client";

import { useCallback, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { ApiError } from "@/lib/api/client";
import { getControlApiUrl } from "@/lib/api/config";

export type ConnectionState =
  | "unknown"
  | "connecting"
  | "connected"
  | "disconnected"
  | "auth_required"
  | "access_denied"
  | "error";

export function useControlApiStatus() {
  const api = useApiClient();
  const [lastChecked, setLastChecked] = useState<string | null>(null);
  const [manualMsg, setManualMsg] = useState<string | null>(null);

  const health = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      const r = await api.health();
      setLastChecked(new Date().toISOString());
      return r;
    },
    retry: false,
    refetchOnWindowFocus: false,
  });

  let state: ConnectionState = "unknown";
  if (health.isLoading || health.isFetching) state = "connecting";
  else if (health.isSuccess) state = "connected";
  else if (health.isError) {
    const err = health.error as ApiError | Error;
    if (err instanceof ApiError) {
      if (err.status === 401) state = "auth_required";
      else if (err.status === 403) state = "access_denied";
      else if (err.status === 0) state = "disconnected";
      else state = "error";
    } else {
      state = "disconnected";
    }
  }

  const check = useCallback(async () => {
    setManualMsg(null);
    try {
      await health.refetch();
      setManualMsg("Connection successful.");
    } catch {
      setManualMsg("Connection check failed.");
    }
  }, [health]);

  const label =
    state === "connected"
      ? "Connected"
      : state === "connecting"
        ? "Checking…"
        : state === "auth_required"
          ? "Authentication required"
          : state === "access_denied"
            ? "Access denied"
            : state === "disconnected"
              ? "Disconnected"
              : state === "error"
                ? "Unavailable"
                : "Unknown";

  const detail =
    state === "connected"
      ? "The Control API is reachable and responding."
      : state === "auth_required"
        ? "A valid session or API token is required."
        : state === "access_denied"
          ? "The Control API rejected the current request."
          : state === "disconnected"
            ? "The Control API could not be reached. Check that the runtime is running."
            : state === "error"
              ? "The Control API returned an error."
              : "Connection status has not been checked yet.";

  return {
    state,
    label,
    detail,
    endpoint: getControlApiUrl(),
    lastChecked,
    healthData: health.data,
    isLoading: health.isLoading || health.isFetching,
    check,
    manualMsg,
    setManualMsg,
    refetch: health.refetch,
  };
}
