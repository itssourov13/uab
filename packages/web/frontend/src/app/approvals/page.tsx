"use client";

import Link from "next/link";
import { SectionHeader } from "@/components/ui/SectionHeader";
import { StatusBanner } from "@/components/StatusBanner";

export default function ApprovalsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <SectionHeader
        title="Approvals"
        description="Task-scoped approval requests (ASK policy). Open a task to review and resolve."
      />
      <StatusBanner variant="info">
        There is no global approvals list endpoint on the Control API. Approvals
        are managed on each task detail page under the Approvals section.
      </StatusBanner>
      <Link href="/tasks" className="text-sm text-accent hover:underline">
        Go to Tasks →
      </Link>
    </div>
  );
}
