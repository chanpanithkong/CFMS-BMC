"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Building2,
  Database,
  Download,
  FileCheck2,
  HardDrive,
  MessageSquare,
  Settings,
  Shield,
  Upload,
  Users,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  Button,
  FieldLabel,
  Input,
  PageHeader,
  PillToggle,
  Section,
  StatCard,
  TableEmpty,
  Th,
  statusToTone,
} from "@/components/ui";
import { RbacMatrixPanel } from "@/components/settings/rbac-matrix-panel";
import { MessagingPanel } from "@/components/settings/messaging-panel";
import { apiFetch, downloadFile } from "@/lib/api";

type SettingsTab = "profile" | "users" | "outlets" | "rbac" | "messaging" | "system" | "audit";

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export default function SettingsWorkspacePage() {
  const { user, refreshMe, tr } = useAuth();
  const [tab, setTab] = useState<SettingsTab>("profile");

  const [profile, setProfile] = useState<any>({});
  const [users, setUsers] = useState<any[]>([]);
  const [outlets, setOutlets] = useState<any[]>([]);
  const [charges, setCharges] = useState<any[]>([]);
  const [health, setHealth] = useState<any | null>(null);
  const [audits, setAudits] = useState<any[]>([]);
  const [attachments, setAttachments] = useState<any[]>([]);
  const [userSearch, setUserSearch] = useState("");
  const backup = health?.integrations?.PG_BACKUP || {};
  const [banner, setBanner] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);

  const loadSettings = useCallback(async () => {
    const [pRes, uRes, oRes, cRes, hRes, aRes, attRes] = await Promise.all([
      apiFetch("/settings/profile").catch(() => ({ data: {} })),
      apiFetch("/users?page_size=50").catch(() => ({ items: [] })),
      apiFetch("/outlets?page_size=50").catch(() => ({ items: [] })),
      apiFetch("/charges?page_size=50").catch(() => ({ items: [] })),
      apiFetch("/system/health").catch(() => ({ data: null })),
      apiFetch("/audit-events?page_size=40").catch(() => ({ items: [] })),
      apiFetch("/attachments").catch(() => ({ data: [] })),
    ]);
    setProfile(pRes?.data || {});
    setUsers(uRes?.items || []);
    setOutlets(oRes?.items || []);
    setCharges(cRes?.items || []);
    setHealth(hRes?.data || null);
    setAudits(aRes?.items || []);
    setAttachments(attRes?.data || []);
  }, []);

  useEffect(() => {
    if (user) loadSettings();
  }, [user, loadSettings]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setBanner(null);
    try {
      await apiFetch("/settings/profile", {
        method: "PATCH",
        body: JSON.stringify({
          name: profile.name,
          name_km: profile.name_km,
          tax_id: profile.tax_id,
          phone: profile.phone,
          email: profile.email,
          address: profile.address,
          trading_cutoff: profile.trading_cutoff,
          usd_to_khr_rate: Number(profile.usd_to_khr_rate),
          cashier_discount_ceiling: Number(profile.cashier_discount_ceiling),
          idle_lock_minutes: Number(profile.idle_lock_minutes),
          require_admin_2fa: Boolean(profile.require_admin_2fa),
          receipt_footer_en: profile.receipt_footer_en,
          receipt_footer_km: profile.receipt_footer_km,
        }),
      });
      await refreshMe();
      setBanner({ tone: "success", text: "Merchant profile, FX rate, and governance policy saved." });
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Failed to save profile" });
    }
  };

  const handleUploadAttachment = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBanner(null);
    const fd = new FormData();
    fd.append("entity_type", "merchant_brand");
    fd.append("entity_id", "ICTBMC");
    fd.append("file", file);
    try {
      await apiFetch("/attachments", { method: "POST", body: fd });
      setBanner({ tone: "success", text: `Uploaded '${file.name}' to secure document storage.` });
      await loadSettings();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "File upload failed verification" });
    } finally {
      e.target.value = "";
    }
  };

  const openPresigned = async (attId: string) => {
    const res = await apiFetch(`/attachments/${attId}/presigned`);
    if (res?.data?.direct_download_url) {
      await downloadFile(res.data.direct_download_url, res.data.filename);
    }
  };

  const tabs: { id: SettingsTab; label: string; icon: React.ComponentType<{ className?: string }>; count?: number }[] = [
    { id: "profile", label: "Company & Currency", icon: Building2 },
    { id: "users", label: "Staff Accounts", icon: Users, count: users.length },
    { id: "outlets", label: "Outlets & Taxes", icon: Settings, count: outlets.length },
    { id: "rbac", label: "Roles & Permissions", icon: Shield, count: 12 },
    { id: "messaging", label: "Messaging", icon: MessageSquare },
    { id: "system", label: "System & Backups", icon: HardDrive, count: health?.backups?.length || 0 },
    { id: "audit", label: "Audit Log", icon: FileCheck2, count: audits.length },
  ];

  const filteredUsers = users.filter((u) => {
    if (!userSearch.trim()) return true;
    const q = userSearch.toLowerCase();
    return u.login_name.toLowerCase().includes(q) || (u.full_name || "").toLowerCase().includes(q);
  });

  return (
    <div className="space-y-6">
      <PageHeader
        icon={Settings}
        title="Settings & Access Control"
        subtitle="Manage company details, dual-currency exchange rates, outlet configurations, staff permissions, backups, and security logs"
      />

      {/* Top 4-Card KPI Strip */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Active Outlets"
          value={outlets.length}
          subvalue={`${tr("Trading cutoff")} ${profile.trading_cutoff || "04:00"}`}
          icon={Building2}
          tone="primary"
        />
        <StatCard
          label="Staff Accounts"
          value={users.length}
          subvalue="Individual staff sign-ins"
          icon={Users}
          tone="info"
        />
        <StatCard
          label="Access Roles"
          value="12"
          subvalue="Granular role permissions"
          icon={Shield}
          tone="success"
        />
        <StatCard
          label="Backup Status"
          value={!health ? "–" : backup.problem ? tr("Needs attention") : tr("Protected")}
          subvalue={backup.last_ok_at ? `${tr("Last backup")}: ${when(backup.last_ok_at)}` : tr("No backup yet")}
          icon={Database}
          tone={health && backup.problem ? "danger" : "success"}
        />
      </div>

      {banner ? (
        <div
          className={`khmer-safe rounded-xl border px-4 py-3 text-sm font-medium ${
            banner.tone === "success"
              ? "border-success/25 bg-success-soft text-success"
              : "border-danger/25 bg-danger-soft text-danger"
          }`}
        >
          {banner.text}
        </div>
      ) : null}

      {/* Categorized Icon Tab Rail */}
      <div className="flex flex-wrap gap-2 border-b border-border pb-3">
        {tabs.map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`khmer-safe inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors ${
                active
                  ? "border-primary bg-accent text-primary"
                  : "border-border bg-card text-muted-foreground hover:text-foreground"
              }`}
            >
              <Icon className="h-4 w-4" />
              <span>{tr(t.label)}</span>
              {t.count !== undefined ? (
                <span className="tabular-nums rounded-full bg-muted px-1.5 py-0.5 text-[10px] font-bold text-foreground">
                  {t.count}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>

      {/* Tab 1: Balanced 2-Column Merchant Profile & Currency */}
      {tab === "profile" ? (
        <Section title="Merchant Identity, Dual-Currency FX & Security Controls">
          <form onSubmit={handleSaveProfile} className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="space-y-4">
              <div>
                <FieldLabel required>Merchant Name (English)</FieldLabel>
                <Input
                  value={profile.name || ""}
                  onChange={(e) => setProfile({ ...profile, name: e.target.value })}
                  required
                />
              </div>
              <div>
                <FieldLabel required>Merchant Name (Khmer)</FieldLabel>
                <Input
                  value={profile.name_km || ""}
                  onChange={(e) => setProfile({ ...profile, name_km: e.target.value })}
                  required
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <FieldLabel>VAT / Tax Registration ID</FieldLabel>
                  <Input
                    value={profile.tax_id || ""}
                    onChange={(e) => setProfile({ ...profile, tax_id: e.target.value })}
                  />
                </div>
                <div>
                  <FieldLabel>Phone</FieldLabel>
                  <Input
                    value={profile.phone || ""}
                    onChange={(e) => setProfile({ ...profile, phone: e.target.value })}
                  />
                </div>
              </div>
              <div>
                <FieldLabel>Headquarters Address</FieldLabel>
                <Input
                  value={profile.address || ""}
                  onChange={(e) => setProfile({ ...profile, address: e.target.value })}
                />
              </div>
            </div>

            <div className="space-y-4">
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <FieldLabel required>USD → KHR Rate</FieldLabel>
                  <Input
                    type="number"
                    step="1"
                    value={profile.usd_to_khr_rate || 4000}
                    onChange={(e) => setProfile({ ...profile, usd_to_khr_rate: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <FieldLabel required>Trading Cutoff</FieldLabel>
                  <Input
                    value={profile.trading_cutoff || "04:00"}
                    onChange={(e) => setProfile({ ...profile, trading_cutoff: e.target.value })}
                    required
                  />
                </div>
                <div>
                  <FieldLabel required>Cashier Disc. Ceiling ($)</FieldLabel>
                  <Input
                    type="number"
                    step="0.10"
                    value={profile.cashier_discount_ceiling || 1.0}
                    onChange={(e) => setProfile({ ...profile, cashier_discount_ceiling: e.target.value })}
                    required
                  />
                </div>
              </div>

              <div>
                <FieldLabel>Receipt Footer (English)</FieldLabel>
                <Input
                  value={profile.receipt_footer_en || ""}
                  onChange={(e) => setProfile({ ...profile, receipt_footer_en: e.target.value })}
                />
              </div>
              <div>
                <FieldLabel>Receipt Footer (Khmer)</FieldLabel>
                <Input
                  value={profile.receipt_footer_km || ""}
                  onChange={(e) => setProfile({ ...profile, receipt_footer_km: e.target.value })}
                />
              </div>

              <PillToggle
                checked={Boolean(profile.require_admin_2fa)}
                onChange={(v) => setProfile({ ...profile, require_admin_2fa: v })}
                label="Require Two-Factor Authentication for Administrators"
                description="Administrators must verify a 6-digit authenticator code before changing security policies or permissions"
              />

              <div className="flex justify-end pt-2">
                <Button type="submit">{tr("Save Merchant Settings")}</Button>
              </div>
            </div>
          </form>
        </Section>
      ) : null}

      {tab === "messaging" ? <MessagingPanel /> : null}

      {/* Tab 2: Users & Accounts */}
      {tab === "users" ? (
        <Section
          title="Enrolled Staff Directory"
          description="Individual staff identities, discount ceilings, and MFA posture"
          flush
          actions={
            <div className="w-64">
              <Input
                value={userSearch}
                onChange={(e) => setUserSearch(e.target.value)}
                placeholder="Search staff login or name..."
              />
            </div>
          }
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  <Th>Login</Th>
                  <Th>Full Name</Th>
                  <Th>Email</Th>
                  <Th align="right">Disc. Ceiling</Th>
                  <Th>2FA</Th>
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredUsers.map((u) => (
                  <tr key={u.id} className="hover:bg-muted/40">
                    <td className="px-4 py-3 font-mono text-xs font-bold text-primary">{u.login_name}</td>
                    <td className="khmer-safe px-4 py-3 font-medium">
                      {u.full_name} {u.full_name_km ? `· ${u.full_name_km}` : ""}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted-foreground">{u.email}</td>
                    <td className="tabular-nums px-4 py-3 text-right font-semibold">${Number(u.discount_ceiling).toFixed(2)}</td>
                    <td className="px-4 py-3">
                      <Badge tone={u.mfa_enabled ? "success" : "neutral"}>{u.mfa_enabled ? "Enabled" : "Off"}</Badge>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={u.enabled ? "success" : "danger"} dot>
                        {u.enabled ? "Active" : "Suspended"}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      ) : null}

      {/* Tab 3: Outlets & Charges */}
      {tab === "outlets" ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Section title="Outlets & Trading Hours" flush>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <Th>Code</Th>
                    <Th>Outlet Name</Th>
                    <Th>Cutoff</Th>
                    <Th>Currency</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {outlets.map((o) => (
                    <tr key={o.id} className="hover:bg-muted/40">
                      <td className="px-4 py-3 font-mono text-xs font-bold text-primary">{o.code}</td>
                      <td className="khmer-safe px-4 py-3 font-medium">
                        {o.name}
                        <p className="text-xs text-muted-foreground">{o.name_km}</p>
                      </td>
                      <td className="tabular-nums px-4 py-3 text-xs font-semibold">{o.trading_cutoff}</td>
                      <td className="px-4 py-3 text-xs font-semibold">{o.base_currency}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>

          <Section title="Service Charges & Taxes" flush>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <Th>Name</Th>
                    <Th>Type</Th>
                    <Th>Mode</Th>
                    <Th align="right">Rate</Th>
                    <Th>Status</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {charges.length === 0 ? (
                    <TableEmpty message="No service charges or taxes configured yet" colSpan={5} />
                  ) : (
                    charges.map((c) => (
                      <tr key={c.id} className="hover:bg-muted/40">
                        <td className="khmer-safe px-4 py-3 font-medium">{c.name}</td>
                        <td className="px-4 py-3 text-xs uppercase">{c.charge_type}</td>
                        <td className="px-4 py-3 text-xs">{c.tax_mode}</td>
                        <td className="tabular-nums px-4 py-3 text-right font-semibold">
                          {(Number(c.rate) * 100).toFixed(2)}%
                        </td>
                        <td className="px-4 py-3">
                          <Badge tone={c.published ? "success" : "neutral"}>
                            {c.published ? "Published" : "Draft"}
                          </Badge>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Section>
        </div>
      ) : null}

      {/* Tab 4: 3-View RBAC Matrix */}
      {tab === "rbac" ? <RbacMatrixPanel /> : null}

      {/* Tab 5: System Health, Private Attachments & Automated Backups */}
      {tab === "system" ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Section
            title="System Status & Database Backups"
            description="Automatic backups of the database, pictures and documents, and on-demand data export"
            actions={
              <Button
                variant="outline"
                size="xs"
                onClick={() => downloadFile("/system/backup/export", "cfms_bmc_data_export.json")}
              >
                <Download className="h-3.5 w-3.5" />
                {tr("Export Data")}
              </Button>
            }
          >
            <div className="space-y-3 text-xs">
              {Object.entries(health?.integrations || {}).map(([name, info]: [string, any]) => {
                const friendlyNames: Record<string, string> = {
                  POSTGRES: "Primary Database",
                  MINIO: "Document & Media Storage",
                  PG_BACKUP: "Automatic Backups",
                  KHQR_ADAPTER: "KHQR Payment Gateway",
                };
                const friendlyDesc =
                  name === "POSTGRES"
                    ? "Operational & financial database active"
                    : name === "MINIO"
                    ? "Private encrypted bucket connected"
                    : name === "PG_BACKUP"
                    ? info.problem || "Every backup is checked, copied to the backup folder and test-restored daily"
                    : "Electronic payment verification active";
                return (
                  <div key={name} className="flex items-center justify-between rounded-lg border border-border p-3">
                    <div>
                      <p className="khmer-safe font-semibold text-foreground">{tr(friendlyNames[name] || name)}</p>
                      <p className="khmer-safe text-muted-foreground">{tr(friendlyDesc)}</p>
                    </div>
                    <Badge tone={info.problem ? "danger" : info.online ? "success" : "warning"} dot>
                      {info.problem ? tr("Needs attention") : info.online ? "Online" : "Standby"}
                    </Badge>
                  </div>
                );
              })}

              {health ? (
                <dl className="grid grid-cols-1 gap-x-4 gap-y-2 rounded-lg border border-border p-3 sm:grid-cols-3">
                  {[
                    ["Last backup", backup.last_ok_at, ""],
                    ["Last copy to the backup folder", backup.copy_ok_at, ""],
                    ["Last practice restore", backup.test_ok_at, backup.test_ok_at ? `${Number(backup.test_orders).toLocaleString("en-US")} ${tr("Orders").toLowerCase()} · ${backup.test_seconds} s` : ""],
                  ].map(([label, at, more]) => (
                    <div key={label}>
                      <dt className="khmer-safe text-muted-foreground">{tr(label)}</dt>
                      <dd className="font-semibold tabular-nums text-foreground">{at ? when(at) : "–"}</dd>
                      {more ? <dd className="khmer-safe tabular-nums text-muted-foreground">{more}</dd> : null}
                    </div>
                  ))}
                </dl>
              ) : null}

              {(health?.backups || []).length > 0 ? (
                <div className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="khmer-safe mb-2 font-bold text-foreground">{tr("Recent Database Backups")}:</p>
                  {health.backups.map((b: any) => (
                    <div key={b.filename} className="flex justify-between py-1 text-[11px]">
                      <span className="font-mono text-foreground">{b.filename}</span>
                      <span className="tabular-nums text-muted-foreground">{(b.size_bytes / 1048576).toFixed(1)} MB</span>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          </Section>

          <Section
            title="Company Documents & Brand Assets"
            description="Store verified receipts, certificates, and brand files (.jpg, .png, .webp, .pdf) with secure time-limited download links"
            actions={
              <label className="khmer-safe inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground hover:opacity-90">
                <Upload className="h-3.5 w-3.5" />
                {tr("Upload Document")}
                <input type="file" accept=".png,.jpg,.jpeg,.webp,.pdf" onChange={handleUploadAttachment} className="hidden" />
              </label>
            }
          >
            <div className="space-y-2">
              {attachments.length === 0 ? (
                <p className="khmer-safe py-8 text-center text-xs text-muted-foreground">
                  {tr("No documents uploaded yet. Attach logos, tax certificates, or signed vouchers.")}
                </p>
              ) : (
                attachments.map((att) => (
                  <div
                    key={att.id}
                    className="flex items-center justify-between rounded-lg border border-border p-3 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-foreground">{att.filename}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {att.content_type} · {(Number(att.size_bytes || 0) / 1024).toFixed(1)} KB
                      </p>
                    </div>
                    <Button variant="outline" size="xs" onClick={() => openPresigned(att.id)}>
                      {tr("Download")}
                    </Button>
                  </div>
                ))
              )}
            </div>
          </Section>
        </div>
      ) : null}

      {/* Tab 6: Immutable Audit Trail */}
      {tab === "audit" ? (
        <Section
          title="Security & Activity Audit Log"
          description="Tamper-evident record of price changes, recipe updates, discounts, voids, refunds, and administrative actions"
          flush
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  <Th>Timestamp</Th>
                  <Th>Staff Member</Th>
                  <Th>Activity</Th>
                  <Th>Reference</Th>
                  <Th>Summary</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {audits.map((ev) => {
                  const summaryEntries = Object.entries(ev.before_after || {})
                    .filter(([k, v]) => v !== null && v !== undefined && typeof v !== "object" && !k.endsWith("_id"))
                    .slice(0, 4);
                  return (
                    <tr key={ev.id} className="hover:bg-muted/40">
                      <td className="tabular-nums px-4 py-2.5 text-xs">{new Date(ev.occurred_at).toLocaleString()}</td>
                      <td className="px-4 py-2.5 font-mono text-xs font-semibold text-primary">{ev.actor_ref}</td>
                      <td className="px-4 py-2.5">
                        <Badge tone={statusToTone(ev.action_code)}>{ev.action_code.replace(/_/g, " ")}</Badge>
                      </td>
                      <td className="px-4 py-2.5 font-mono text-xs text-muted-foreground">
                        {ev.source_ref?.length > 16 ? `#${ev.source_ref.slice(0, 8)}` : ev.source_ref}
                      </td>
                      <td className="max-w-md truncate px-4 py-2.5 text-xs text-muted-foreground">
                        {summaryEntries.length > 0
                          ? summaryEntries.map(([k, v]) => `${k.replace(/_/g, " ")}: ${String(v)}`).join(" · ")
                          : "Recorded"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Section>
      ) : null}
    </div>
  );
}
