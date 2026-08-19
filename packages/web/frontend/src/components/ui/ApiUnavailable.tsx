import { StatusBanner } from "@/components/StatusBanner";

/** Honest empty when Control API has not exposed a route yet. */
export function ApiUnavailable({ resource }: { resource: string }) {
  return (
    <StatusBanner variant="warn">
      <span className="font-medium">{resource}</span> is not currently exposed by
      the Control API. The Web UI does not invent data or call runtime
      internals. Backend remains authoritative.
    </StatusBanner>
  );
}
