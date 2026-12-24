"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Check, Grid, Save, Shield, Users } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, Section, Th } from "@/components/ui";
import { apiFetch } from "@/lib/api";

type ViewMode = "matrix" | "editor" | "directory";

function computeTierChip(flags: Record<string, boolean> | undefined): {
  code: "M" | "A" | "W" | "V" | "—";
  cls: string;
  activeFlags: string[];
} {
  if (!flags) return { code: "—", cls: "border-border bg-muted/50 text-muted-foreground", activeFlags: [] };
  const activeFlags = Object.entries(flags)
    .filter(([, v]) => Boolean(v))
    .map(([k]) => k);

  if (flags.manage || (flags.view && flags.create && flags.update && flags.execute)) {
    return { code: "M", cls: "border-primary/30 bg-accent text-primary font-bold", activeFlags };
  }
  if (flags.approve) {
    return { code: "A", cls: "border-warning/30 bg-warning-soft text-warning font-bold", activeFlags };
  }
  if (flags.create || flags.update || flags.delete || flags.execute) {
    return { code: "W", cls: "border-success/25 bg-success-soft text-success font-bold", activeFlags };
  }
  if (flags.view) {
    return { code: "V", cls: "border-info/25 bg-info-soft text-info font-bold", activeFlags };
  }
  return { code: "—", cls: "border-border bg-muted/40 text-muted-foreground", activeFlags };
}

export function RbacMatrixPanel() {
  const { tr } = useAuth();
  const [view, setView] = useState<ViewMode>("matrix");
  const [roles, setRoles] = useState<any[]>([]);
  const [modules, setModules] = useState<any[]>([]);
  const [actions, setActions] = useState<string[]>([]);
  const [matrix, setMatrix] = useState<Record<string, Record<string, Record<string, boolean>>>>({});
  const [selectedRole, setSelectedRole] = useState("CASH");
  const [draftRoleModules, setDraftRoleModules] = useState<Record<string, Record<string, boolean>>>({});
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [banner, setBanner] = useState<{ tone: "success" | "danger"; text: string } | null>(null);

  const loadRbac = async () => {
    const res = await apiFetch("/settings/rbac");
    const d = res?.data || {};
    setRoles(d.roles || []);
    setModules(d.modules || []);
    setActions(d.actions || []);
    setMatrix(d.matrix || {});
    const initRole = d.matrix?.[selectedRole] || {};
    setDraftRoleModules(JSON.parse(JSON.stringify(initRole)));
    setDirty(false);
  };

  useEffect(() => {
    loadRbac();
  }, []);

  const selectRoleForEdit = (rc: string) => {
    setSelectedRole(rc);
    setDraftRoleModules(JSON.parse(JSON.stringify(matrix[rc] || {})));
    setDirty(false);
    setBanner(null);
  };

  const toggleFlag = (modCode: string, action: string) => {
    setDraftRoleModules((prev) => {
      const modFlags = { ...(prev[modCode] || {}) };
      modFlags[action] = !modFlags[action];
      return { ...prev, [modCode]: modFlags };
    });
    setDirty(true);
  };

  const applyRowPreset = (modCode: string, preset: "none" | "view" | "edit" | "full") => {
    setDraftRoleModules((prev) => {
      const nextFlags: Record<string, boolean> = {};
      for (const act of actions) {
        if (preset === "none") nextFlags[act] = false;
        else if (preset === "view") nextFlags[act] = act === "view" || act === "export";
        else if (preset === "edit") nextFlags[act] = ["view", "create", "update", "execute"].includes(act);
        else nextFlags[act] = true;
      }
      return { ...prev, [modCode]: nextFlags };
    });
    setDirty(true);
  };

  const saveRoleChanges = async () => {
    setSaving(true);
    setBanner(null);
    try {
      const res = await apiFetch(`/settings/rbac/${selectedRole}`, {
        method: "PUT",
        body: JSON.stringify({ modules: draftRoleModules }),
      });
      setMatrix(res?.data?.matrix || matrix);
      setDirty(false);
      setBanner({ tone: "success", text: `Updated RBAC permissions for role ${selectedRole}.` });
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Failed to update RBAC permissions" });
    } finally {
      setSaving(false);
    }
  };

  const groupedModules = useMemo(() => {
    const groups: Record<string, any[]> = {};
    for (const m of modules) {
      groups[m.domain] = groups[m.domain] || [];
      groups[m.domain].push(m);
    }
    return Object.entries(groups);
  }, [modules]);

  const roleCoverage = (rc: string, sourceMatrix = matrix) => {
    const rm = sourceMatrix[rc] || {};
    let totalFlags = 0;
    let enabledFlags = 0;
    let activeMods = 0;
    for (const m of modules) {
      const mf = rm[m.code] || {};
      const vals = Object.values(mf);
      totalFlags += Math.max(8, vals.length);
      const countTrue = vals.filter(Boolean).length;
      enabledFlags += countTrue;
      if (countTrue > 0) activeMods += 1;
    }
    const pct = totalFlags > 0 ? Math.round((enabledFlags / totalFlags) * 100) : 0;
    return { pct, activeMods, totalMods: modules.length };
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-border bg-card p-1">
          <button
            type="button"
            onClick={() => setView("matrix")}
            className={`khmer-safe inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
              view === "matrix" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <Grid className="h-3.5 w-3.5" />
            {tr("Cross-Role Matrix")}
          </button>
          <button
            type="button"
            onClick={() => setView("editor")}
            className={`khmer-safe inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
              view === "editor" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <Shield className="h-3.5 w-3.5" />
            {tr("Inline Role Editor")}
          </button>
          <button
            type="button"
            onClick={() => setView("directory")}
            className={`khmer-safe inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold ${
              view === "directory" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <Users className="h-3.5 w-3.5" />
            {tr("Role Directory")}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span className="rounded-md border border-primary/30 bg-accent px-2 py-0.5 font-bold text-primary">M = Manage</span>
          <span className="rounded-md border border-warning/30 bg-warning-soft px-2 py-0.5 font-bold text-warning">A = Approve</span>
          <span className="rounded-md border border-success/25 bg-success-soft px-2 py-0.5 font-bold text-success">W = Write/Exec</span>
          <span className="rounded-md border border-info/25 bg-info-soft px-2 py-0.5 font-bold text-info">V = View</span>
        </div>
      </div>

      {banner ? (
        <div
          className={`khmer-safe rounded-xl border px-4 py-2.5 text-xs font-medium ${
            banner.tone === "success"
              ? "border-success/25 bg-success-soft text-success"
              : "border-danger/25 bg-danger-soft text-danger"
          }`}
        >
          {banner.text}
        </div>
      ) : null}

      {/* View 1: Cross-Role Matrix Grid */}
      {view === "matrix" ? (
        <Section
          title="16-Module × 12-Role Capability Comparison Grid"
          description="Click any role column header or cell to open it in the Inline Role Editor"
          flush
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr>
                  <Th className="sticky left-0 z-10 bg-muted">Module</Th>
                  {roles.map((r) => (
                    <Th key={r.code} align="center">
                      <button
                        type="button"
                        onClick={() => {
                          selectRoleForEdit(r.code);
                          setView("editor");
                        }}
                        className="font-mono font-bold text-foreground hover:text-primary"
                        title={r.name}
                      >
                        {r.code}
                      </button>
                    </Th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {groupedModules.map(([domain, mods]) => (
                  <React.Fragment key={domain}>
                    <tr className="bg-muted/30">
                      <td
                        colSpan={roles.length + 1}
                        className="khmer-safe px-4 py-1.5 text-[11px] font-bold uppercase tracking-wider text-muted-foreground"
                      >
                        {tr(domain)}
                      </td>
                    </tr>
                    {mods.map((m) => (
                      <tr key={m.code} className="hover:bg-muted/30">
                        <td className="sticky left-0 z-10 bg-card px-4 py-2.5 font-medium text-foreground">
                          <span className="mr-1.5 font-mono text-[11px] font-bold text-primary">{m.srs_id}</span>
                          <span className="khmer-safe">{tr(m.name)}</span>
                        </td>
                        {roles.map((r) => {
                          const flags = matrix[r.code]?.[m.code];
                          const chip = computeTierChip(flags);
                          return (
                            <td key={r.code} className="px-2 py-2 text-center">
                              <button
                                type="button"
                                title={`${r.name} → ${m.name}: ${
                                  chip.activeFlags.length ? chip.activeFlags.join(", ") : "no access"
                                }`}
                                onClick={() => {
                                  selectRoleForEdit(r.code);
                                  setView("editor");
                                }}
                                className={`inline-flex h-7 w-7 items-center justify-center rounded-lg border text-xs transition-transform hover:scale-105 ${chip.cls}`}
                              >
                                {chip.code}
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      ) : null}

      {/* View 2: Inline 2-Pane Role Editor */}
      {view === "editor" ? (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="space-y-2 lg:col-span-3">
            {roles.map((r) => {
              const cov = roleCoverage(r.code);
              const isSel = selectedRole === r.code;
              return (
                <button
                  key={r.code}
                  type="button"
                  onClick={() => selectRoleForEdit(r.code)}
                  className={`w-full rounded-2xl border p-3 text-left transition-colors ${
                    isSel ? "border-primary bg-accent" : "border-border bg-card hover:bg-muted/50"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-bold text-primary">{r.code}</span>
                    <span className="tabular-nums text-[11px] font-semibold text-muted-foreground">{cov.pct}%</span>
                  </div>
                  <p className="khmer-safe mt-0.5 text-sm font-semibold text-foreground">{tr(r.name)}</p>
                  <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                    <div style={{ width: `${cov.pct}%` }} className="h-full rounded-full bg-primary" />
                  </div>
                </button>
              );
            })}
          </div>

          <Section
            title={`Editing Role: ${selectedRole}`}
            description="Toggle individual capability flags or apply row presets"
            flush
            className="lg:col-span-9"
            actions={
              <div className="flex items-center gap-2">
                {dirty ? <Badge tone="warning">Unsaved Changes</Badge> : null}
                <Button size="sm" disabled={!dirty || saving} onClick={saveRoleChanges}>
                  <Save className="h-3.5 w-3.5" />
                  {saving ? tr("Saving...") : tr("Save Role Permissions")}
                </Button>
              </div>
            }
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr>
                    <Th>Module</Th>
                    {actions.map((a) => (
                      <Th key={a} align="center">
                        {a}
                      </Th>
                    ))}
                    <Th align="right">Presets</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {modules.map((m) => {
                    const mf = draftRoleModules[m.code] || {};
                    return (
                      <tr key={m.code} className="hover:bg-muted/30">
                        <td className="px-4 py-2.5 font-semibold text-foreground">
                          <span className="mr-1.5 font-mono text-primary">{m.code}</span>
                          <span className="khmer-safe">{tr(m.name)}</span>
                        </td>
                        {actions.map((act) => {
                          const on = Boolean(mf[act]);
                          return (
                            <td key={act} className="px-1.5 py-2 text-center">
                              <button
                                type="button"
                                onClick={() => toggleFlag(m.code, act)}
                                className={`inline-flex h-7 w-7 items-center justify-center rounded-lg border transition-colors ${
                                  on
                                    ? "border-primary bg-primary text-primary-foreground"
                                    : "border-border bg-muted/40 text-muted-foreground hover:border-primary/40"
                                }`}
                              >
                                {on ? <Check className="h-3.5 w-3.5" /> : "—"}
                              </button>
                            </td>
                          );
                        })}
                        <td className="px-3 py-2 text-right">
                          <div className="inline-flex gap-1">
                            {(["none", "view", "edit", "full"] as const).map((p) => (
                              <button
                                key={p}
                                type="button"
                                onClick={() => applyRowPreset(m.code, p)}
                                className="khmer-safe rounded border border-border bg-card px-1.5 py-0.5 text-[10px] font-semibold uppercase text-muted-foreground hover:border-primary hover:text-primary"
                              >
                                {tr(p)}
                              </button>
                            ))}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Section>
        </div>
      ) : null}

      {/* View 3: Role Directory */}
      {view === "directory" ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {roles.map((r) => {
            const cov = roleCoverage(r.code);
            return (
              <div key={r.code} className="rounded-2xl border border-border bg-card p-4 shadow-xs">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="rounded-lg bg-accent px-2 py-0.5 font-mono text-xs font-bold text-primary">
                        {r.code}
                      </span>
                      <h3 className="khmer-safe text-sm font-bold text-foreground">{tr(r.name)}</h3>
                    </div>
                    <p className="khmer-safe mt-1 text-xs text-muted-foreground">{tr(r.description)}</p>
                  </div>
                  <Badge tone="neutral">{`${r.assigned_users || 0} staff`}</Badge>
                </div>

                <div className="mt-4 space-y-1.5">
                  <div className="flex justify-between text-xs">
                    <span className="khmer-safe text-muted-foreground">
                      {cov.activeMods}/{cov.totalMods} {tr("modules active")}
                    </span>
                    <span className="tabular-nums font-bold text-foreground">{cov.pct}%</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                    <div style={{ width: `${cov.pct}%` }} className="h-full rounded-full bg-primary" />
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <div className="flex gap-1.5">
                    <Badge tone={r.cost_visible ? "success" : "neutral"}>
                      {r.cost_visible ? "Cost Visible" : "Cost Masked"}
                    </Badge>
                    <Badge tone={r.delivery_pii ? "info" : "neutral"}>
                      {r.delivery_pii ? "Delivery Address" : "PII Masked"}
                    </Badge>
                  </div>
                  <Button
                    size="xs"
                    variant="ghost"
                    onClick={() => {
                      selectRoleForEdit(r.code);
                      setView("editor");
                    }}
                  >
                    {tr("Edit Role")}
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
