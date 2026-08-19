"use client";

import { useEffect, useState } from "react";
import {
  clearSession,
  loadSession,
  setProjectContext,
  setToken,
} from "@/lib/auth/session";
import { StatusBanner } from "@/components/StatusBanner";
import { Button } from "@/components/ui/Button";
import { SectionHeader } from "@/components/ui/SectionHeader";
import { ProjectSwitcher } from "@/components/ProjectSwitcher";
import { ConnectionStatusPanel } from "@/components/settings/ConnectionStatusPanel";

export default function SettingsPage() {
  const [token, setTok] = useState("");
  const [tokenSaved, setTokenSaved] = useState(false);
  const [hasToken, setHasToken] = useState(false);
  const [orgId, setOrg] = useState("");
  const [projectId, setProj] = useState("");
  const [productSaved, setProductSaved] = useState(false);
  const [savingProduct, setSavingProduct] = useState(false);
  const [savingToken, setSavingToken] = useState(false);

  useEffect(() => {
    const s = loadSession();
    setHasToken(!!s.token);
    setTok(""); // never re-display stored secret
    setOrg(s.orgId || "");
    setProj(s.projectId || "");
  }, []);

  function saveProduct() {
    setSavingProduct(true);
    setProductSaved(false);
    try {
      setProjectContext(orgId.trim() || null, projectId.trim() || null);
      setProductSaved(true);
    } finally {
      setSavingProduct(false);
    }
  }

  function saveDevToken() {
    setSavingToken(true);
    setTokenSaved(false);
    try {
      setToken(token.trim() || null);
      setHasToken(!!token.trim());
      setTok("");
      setTokenSaved(true);
    } finally {
      setSavingToken(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-10">
      <SectionHeader
        title="Settings"
        description="Product workspace context and developer connection to the UAB Control API."
      />

      {/* PRODUCT */}
      <section className="space-y-4">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wide text-ink-subtle">
            Product
          </h2>
          <p className="mt-1 text-sm text-ink-muted">
            Active organization and project for the Control Plane. Prefer the
            header switcher for day-to-day work.
          </p>
        </div>
        <div className="rounded border border-surface-border bg-surface-raised p-4 space-y-3">
          <p className="text-xs font-medium uppercase text-ink-subtle">
            Workspace context
          </p>
          <ProjectSwitcher
            onContextChange={(s) => {
              setOrg(s.orgId || "");
              setProj(s.projectId || "");
            }}
          />
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="block space-y-1 text-xs">
              <span className="text-ink-muted">Org ID (debug)</span>
              <input
                className="w-full rounded border border-surface-border bg-surface px-2 py-1.5 font-mono text-xs"
                value={orgId}
                onChange={(e) => setOrg(e.target.value)}
                autoComplete="off"
              />
            </label>
            <label className="block space-y-1 text-xs">
              <span className="text-ink-muted">Project ID (debug)</span>
              <input
                className="w-full rounded border border-surface-border bg-surface px-2 py-1.5 font-mono text-xs"
                value={projectId}
                onChange={(e) => setProj(e.target.value)}
                autoComplete="off"
              />
            </label>
          </div>
          <Button
            variant="primary"
            disabled={savingProduct}
            onClick={saveProduct}
          >
            {savingProduct ? "Saving…" : "Save product context"}
          </Button>
          {productSaved && (
            <StatusBanner variant="ok">Product context saved.</StatusBanner>
          )}
        </div>
      </section>

      {/* DEVELOPER */}
      <section className="space-y-4 border-t border-surface-border pt-8">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wide text-ink-subtle">
            Developer
          </h2>
          <p className="mt-1 text-sm text-ink-muted">
            Local connection to the Control API. Not a production identity
            system.
          </p>
        </div>

        <ConnectionStatusPanel />

        <div className="space-y-3 rounded border border-surface-border bg-surface-raised p-4">
          <h3 className="text-sm font-medium text-ink">API token</h3>
          <p className="text-xs text-ink-muted">
            Stored in browser localStorage for local/dev only. The value is
            never shown again after save.
          </p>
          <p className="text-xs text-ink-muted">
            Status:{" "}
            {hasToken ? (
              <span className="text-status-ok">Token configured (••••••••)</span>
            ) : (
              <span className="text-status-warn">No token stored</span>
            )}
          </p>
          <label className="block space-y-1 text-sm">
            <span className="text-ink-muted">
              {hasToken ? "Replace token" : "Bearer token"}
            </span>
            <input
              type="password"
              autoComplete="off"
              className="w-full rounded border border-surface-border bg-surface px-3 py-2 text-ink"
              value={token}
              onChange={(e) => setTok(e.target.value)}
              placeholder={hasToken ? "Enter new token to replace" : "Bearer …"}
            />
          </label>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              disabled={savingToken}
              onClick={saveDevToken}
            >
              {savingToken ? "Saving…" : "Update token"}
            </Button>
            <Button
              onClick={() => {
                clearSession();
                setHasToken(false);
                setTok("");
                setOrg("");
                setProj("");
                setProductSaved(false);
                setTokenSaved(false);
              }}
            >
              Clear session
            </Button>
          </div>
          {tokenSaved && (
            <StatusBanner variant="ok">Token updated.</StatusBanner>
          )}
          <StatusBanner variant="warn">
            Do not use localStorage tokens in production. Backend RBAC remains
            authoritative. Never paste secrets into shared screenshots or logs.
          </StatusBanner>
        </div>
      </section>
    </div>
  );
}
