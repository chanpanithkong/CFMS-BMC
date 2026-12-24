"use client";

import React, { useCallback, useEffect, useState } from "react";
import { KeyRound, Laptop, ShieldCheck, Trash2, UserCircle2 } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, FieldLabel, Input, PageHeader, Section, TableEmpty, Th, statusToTone } from "@/components/ui";
import { apiFetch, setStoredTokens, getStoredTokens } from "@/lib/api";

export default function MyAccountPage() {
  const { user, roles, mfaVerified, refreshMe, tr } = useAuth();

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [fullNameKm, setFullNameKm] = useState(user?.full_name_km || "");
  const [email, setEmail] = useState(user?.email || "");

  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");

  // TOTP 2FA
  const [totpSecret, setTotpSecret] = useState<string | null>(null);
  const [totpUri, setTotpUri] = useState<string | null>(null);
  const [totpCode, setTotpCode] = useState("");

  const [sessions, setSessions] = useState<any[]>([]);
  const [history, setHistory] = useState<any[]>([]);
  const [banner, setBanner] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);

  const loadSecurityActivity = useCallback(async () => {
    const [sRes, hRes] = await Promise.all([
      apiFetch("/auth/sessions").catch(() => ({ data: [] })),
      apiFetch("/auth/login-history").catch(() => ({ data: [] })),
    ]);
    setSessions(sRes?.data || []);
    setHistory(hRes?.data || []);
  }, []);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name || "");
      setFullNameKm(user.full_name_km || "");
      setEmail(user.email || "");
      loadSecurityActivity();
    }
  }, [user, loadSecurityActivity]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setBanner(null);
    try {
      await apiFetch("/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName, full_name_km: fullNameKm, email }),
      });
      await refreshMe();
      setBanner({ tone: "success", text: "Profile updated." });
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Update failed" });
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setBanner(null);
    try {
      await apiFetch("/auth/password", {
        method: "POST",
        body: JSON.stringify({ current_password: curPw, new_password: newPw }),
      });
      setCurPw("");
      setNewPw("");
      setBanner({ tone: "success", text: "Password updated securely." });
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Password update failed" });
    }
  };

  const handleStart2faSetup = async () => {
    const res = await apiFetch("/auth/2fa/setup", { method: "POST" });
    setTotpSecret(res?.data?.secret || null);
    setTotpUri(res?.data?.otpauth_uri || null);
  };

  const handleEnable2fa = async (e: React.FormEvent) => {
    e.preventDefault();
    setBanner(null);
    try {
      const res = await apiFetch("/auth/2fa/enable", {
        method: "POST",
        body: JSON.stringify({ code: totpCode }),
      });
      if (res?.data?.access_token) {
        const { refreshToken, outletId } = getStoredTokens();
        setStoredTokens(res.data.access_token, refreshToken, outletId);
      }
      setTotpSecret(null);
      setTotpCode("");
      await refreshMe();
      setBanner({ tone: "success", text: "TOTP 2FA enabled on your account (FR-006 / SEC-09)." });
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Invalid authenticator code" });
    }
  };

  const handleDisable2fa = async () => {
    setBanner(null);
    try {
      await apiFetch("/auth/2fa/disable", {
        method: "POST",
        body: JSON.stringify({ code: totpCode }),
      });
      setTotpCode("");
      await refreshMe();
      setBanner({ tone: "info", text: "Two-factor authentication disabled." });
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Enter current 6-digit code to disable 2FA" });
    }
  };

  const handleRevokeSession = async (id: string) => {
    await apiFetch(`/auth/sessions/${id}`, { method: "DELETE" });
    await loadSecurityActivity();
  };

  const pwStrength = newPw.length >= 12 ? "Strong" : newPw.length >= 8 ? "Good" : newPw.length > 0 ? "Too Short" : "—";

  return (
    <div className="space-y-6">
      <PageHeader
        icon={UserCircle2}
        title="My Staff Account & Security"
        subtitle="Identity profile, TOTP 2FA authenticator setup (FR-006), active session revocation, and sign-in audit trail"
        badge={
          <div className="flex items-center gap-1.5">
            {roles.map((r) => (
              <Badge key={r} tone="primary">
                {r}
              </Badge>
            ))}
            <Badge tone={user?.mfa_enabled ? "success" : "neutral"} dot>
              {user?.mfa_enabled ? (mfaVerified ? "2FA Verified" : "2FA Enabled") : "2FA Off"}
            </Badge>
          </div>
        }
      />

      {banner ? (
        <div
          className={`khmer-safe rounded-2xl border px-4 py-3 text-sm font-medium ${
            banner.tone === "success"
              ? "border-success/25 bg-success-soft text-success"
              : banner.tone === "danger"
              ? "border-danger/25 bg-danger-soft text-danger"
              : "border-info/25 bg-info-soft text-info"
          }`}
        >
          {banner.text}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Left Column: Identity + Password */}
        <div className="space-y-6">
          <Section title="Identity Profile" description="Bilingual staff display name and email">
            <form onSubmit={handleSaveProfile} className="space-y-4">
              <div>
                <FieldLabel>Full Name (English)</FieldLabel>
                <Input value={fullName} onChange={(e) => setFullName(e.target.value)} required />
              </div>
              <div>
                <FieldLabel>Full Name (Khmer)</FieldLabel>
                <Input value={fullNameKm} onChange={(e) => setFullNameKm(e.target.value)} />
              </div>
              <div>
                <FieldLabel>Email Address</FieldLabel>
                <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
              <Button type="submit">{tr("Save Profile")}</Button>
            </form>
          </Section>

          <Section title="Password Update" description="Minimum 8 characters hashed with bcrypt">
            <form onSubmit={handleChangePassword} className="space-y-4">
              <div>
                <FieldLabel required>Current Password</FieldLabel>
                <Input type="password" value={curPw} onChange={(e) => setCurPw(e.target.value)} required />
              </div>
              <div>
                <FieldLabel required>New Password</FieldLabel>
                <Input type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} required />
                <p className="khmer-safe mt-1 text-xs text-muted-foreground">
                  {tr("Strength")}: <span className="font-semibold text-foreground">{tr(pwStrength)}</span>
                </p>
              </div>
              <Button type="submit" variant="secondary">
                <KeyRound className="h-4 w-4" />
                {tr("Update Password")}
              </Button>
            </form>
          </Section>
        </div>

        {/* Right Column: TOTP 2FA + Active Sessions */}
        <div className="space-y-6">
          <Section
            title="Two-Factor Authentication (FR-006 / SEC-09)"
            description="Required for elevated administrative mutations and RBAC permission changes"
          >
            {user?.mfa_enabled ? (
              <div className="space-y-3">
                <div className="rounded-xl border border-success/25 bg-success-soft p-3 text-xs text-success">
                  {tr("Authenticator TOTP 2FA is active on your account.")}
                </div>
                <div>
                  <FieldLabel>Enter 6-Digit Code to Disable 2FA</FieldLabel>
                  <div className="flex gap-2">
                    <Input
                      value={totpCode}
                      onChange={(e) => setTotpCode(e.target.value)}
                      placeholder="000000"
                      maxLength={6}
                    />
                    <Button variant="danger" onClick={handleDisable2fa}>
                      {tr("Disable 2FA")}
                    </Button>
                  </div>
                </div>
              </div>
            ) : !totpSecret ? (
              <Button onClick={handleStart2faSetup}>
                <ShieldCheck className="h-4 w-4" />
                {tr("Setup TOTP Authenticator")}
              </Button>
            ) : (
              <form onSubmit={handleEnable2fa} className="space-y-3">
                <div className="rounded-xl border border-border bg-muted/40 p-3 text-xs">
                  <p className="khmer-safe font-semibold text-foreground">{tr("Secret Key (Base32)")}:</p>
                  <p className="mt-1 font-mono text-sm font-bold text-primary">{totpSecret}</p>
                  {totpUri ? <p className="mt-1 break-all font-mono text-[10px] text-muted-foreground">{totpUri}</p> : null}
                </div>
                <div>
                  <FieldLabel required>Verify 6-Digit Authenticator Code</FieldLabel>
                  <Input
                    value={totpCode}
                    onChange={(e) => setTotpCode(e.target.value)}
                    placeholder="000000"
                    maxLength={6}
                    required
                  />
                </div>
                <Button type="submit">{tr("Verify & Enable 2FA")}</Button>
              </form>
            )}
          </Section>

          <Section title="Active Refresh-Token Sessions" flush>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <Th>Device / Agent</Th>
                    <Th>IP</Th>
                    <Th>Status</Th>
                    <Th>Actions</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {sessions.length === 0 ? (
                    <TableEmpty message="No active sessions" colSpan={4} />
                  ) : (
                    sessions.slice(0, 8).map((s) => (
                      <tr key={s.id} className="hover:bg-muted/40">
                        <td className="px-4 py-2.5 text-xs">
                          <div className="flex items-center gap-1.5 font-medium">
                            <Laptop className="h-3.5 w-3.5 text-primary" />
                            <span className="max-w-[160px] truncate">{s.user_agent}</span>
                          </div>
                        </td>
                        <td className="font-mono px-4 py-2.5 text-xs">{s.ip_address}</td>
                        <td className="px-4 py-2.5">
                          <Badge tone={s.revoked_at ? "danger" : s.is_current ? "primary" : "success"}>
                            {s.revoked_at ? "Revoked" : s.is_current ? "Current" : "Active"}
                          </Badge>
                        </td>
                        <td className="px-4 py-2.5">
                          {!s.revoked_at && !s.is_current ? (
                            <Button variant="ghost" size="xs" onClick={() => handleRevokeSession(s.id)}>
                              <Trash2 className="h-3.5 w-3.5 text-danger" />
                            </Button>
                          ) : null}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Section>
        </div>
      </div>

      {/* Login History Audit Table */}
      <Section title="Recent Sign-In Audit Trail" flush>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr>
                <Th>Timestamp</Th>
                <Th>Login Name</Th>
                <Th>IP Address</Th>
                <Th>Outcome</Th>
                <Th>Detail</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {history.length === 0 ? (
                <TableEmpty message="No sign-in audit events recorded" colSpan={5} />
              ) : (
                history.slice(0, 15).map((h) => (
                  <tr key={h.id} className="hover:bg-muted/40">
                    <td className="tabular-nums px-4 py-2.5 text-xs">{new Date(h.created_at).toLocaleString()}</td>
                    <td className="px-4 py-2.5 font-mono text-xs font-semibold">{h.login_name}</td>
                    <td className="px-4 py-2.5 font-mono text-xs">{h.ip_address}</td>
                    <td className="px-4 py-2.5">
                      <Badge tone={statusToTone(h.outcome === "success" ? "approved" : "rejected")}>{h.outcome}</Badge>
                    </td>
                    <td className="khmer-safe px-4 py-2.5 text-xs text-muted-foreground">{h.detail || "—"}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  );
}
