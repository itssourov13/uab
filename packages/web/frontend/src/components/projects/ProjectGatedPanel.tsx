import { ApiUnavailable } from "@/components/ui/ApiUnavailable";

export function ProjectGatedPanel({
  title,
  description,
  resource,
}: {
  title: string;
  description: string;
  resource: string;
}) {
  return (
    <div className="space-y-3">
      <div>
        <h2 className="text-sm font-medium text-ink">{title}</h2>
        <p className="mt-1 text-sm text-ink-muted">{description}</p>
      </div>
      <ApiUnavailable resource={resource} />
    </div>
  );
}
