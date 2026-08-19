"use client";

import { useMemo } from "react";
import { createApiClient } from "@/lib/api/client";
import { getControlApiUrl } from "@/lib/api/config";
import { loadSession } from "@/lib/auth/session";

export function useApiClient() {
  return useMemo(() => {
    return createApiClient({
      baseUrl: getControlApiUrl(),
      getToken: () => {
        const s = loadSession();
        return s.token || process.env.NEXT_PUBLIC_CONTROL_API_TOKEN || null;
      },
    });
  }, []);
}
