"use client";

import { SectionHeader } from "@/components/ui/SectionHeader";
import { StatusBanner } from "@/components/StatusBanner";

export default function ReportsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <SectionHeader
        title="Reports"
        description="Task reports and outcomes."
      />
      <StatusBanner variant="info">
        Open a task to view its report via the existing Control API. A global
        report list is not implemented in W1.
      </StatusBanner>
    </div>
  );
}
