"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Coffee, KeyRound, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, FieldLabel, Input } from "@/components/ui";
import { apiFetch } from "@/lib/api";

const DEMO_ROLES = [
  { label: "Admin (All Outlets)", login: "admin" },
  { label: "Cashier (Chan Lina)", login: "cashier" },
  { label: "Server (Vannak)", login: "server" },
  { label: "Barista (KDS)", login: "barista" },
  { label: "Supervisor (Approvals)", login: "supervisor" },
  { label: "Finance Officer", login: "finance" },
  { label: "Stock Controller", login: "stock" },
  { label: "Business Auditor", login: "auditor" },
];

export default function LoginPage() {
  const router = useRouter();
  const { applySessionBundle, locale, setLocale, tr } = useAuth();

  const [loginName, setLoginName] = useState("admin");
  const [password, setPassword] = useState("Admin@2026!");
  const [challengeToken, setChallengeToken] = useState<string | null>(null);
  const [totpCode, setTotpCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (challengeToken) {
        const res = await apiFetch("/auth/challenge", {
          method: "POST",
          skipAuth: true,
          body: JSON.stringify({ challenge_token: challengeToken, code: totpCode }),
        });
        applySessionBundle(res.data);
        router.replace("/");
      } else {
        const res = await apiFetch("/auth/login", {
          method: "POST",
          skipAuth: true,
          body: JSON.stringify({ login_name: loginName, password }),
        });
        if (res?.data?.mfa_required) {
          setChallengeToken(res.data.challenge_token);
        } else {
          applySessionBundle(res.data);
          router.replace("/");
        }
      }
    } catch (err: any) {
      setError(err?.message || "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-4">
      <div className="w-full max-w-md overflow-hidden rounded-3xl border border-border bg-card shadow-xl">
        <div className="border-b border-border bg-muted/30 px-6 py-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-primary text-primary-foreground shadow">
                <Coffee className="h-6 w-6" />
              </div>
              <div>
                <h1 className="khmer-safe text-lg font-bold text-foreground">{tr("ICT BMC Café & F&B POS")}</h1>
                <p className="text-xs text-muted-foreground">ICTBMC-FBPOS-SRS-2026-001</p>
              </div>
            </div>
            <div className="inline-flex rounded-full border border-border bg-card p-0.5 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setLocale("en")}
                className={`rounded-full px-2.5 py-1 ${locale === "en" ? "bg-primary text-primary-foreground" : "text-muted-foreground"}`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setLocale("km")}
                className={`khmer-safe rounded-full px-2.5 py-1 ${locale === "km" ? "bg-primary text-primary-foreground" : "text-muted-foreground"}`}
              >
                ខ្មែរ
              </button>
            </div>
          </div>
        </div>

        <form onSubmit={handleLogin} className="space-y-4 p-6">
          {error ? (
            <div className="khmer-safe rounded-xl border border-danger/25 bg-danger-soft px-3.5 py-2.5 text-xs font-medium text-danger">
              {error}
            </div>
          ) : null}

          {!challengeToken ? (
            <>
              <div>
                <FieldLabel required>Staff Login Name</FieldLabel>
                <Input
                  value={loginName}
                  onChange={(e) => setLoginName(e.target.value)}
                  placeholder="Enter login name (e.g. admin or cashier)"
                  required
                />
              </div>
              <div>
                <FieldLabel required>Password</FieldLabel>
                <Input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter password"
                  required
                />
              </div>
            </>
          ) : (
            <div>
              <div className="mb-3 flex items-center gap-2">
                <Badge tone="info" dot>
                  2FA Verification Required
                </Badge>
              </div>
              <FieldLabel required>6-Digit Authenticator Code</FieldLabel>
              <Input
                autoFocus
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value)}
                placeholder="000000"
                maxLength={6}
                required
              />
            </div>
          )}

          <Button type="submit" size="lg" className="w-full" disabled={busy}>
            {challengeToken ? <ShieldCheck className="h-4 w-4" /> : <KeyRound className="h-4 w-4" />}
            {busy ? tr("Authenticating...") : challengeToken ? tr("Verify 2FA Code") : tr("Sign In")}
          </Button>

          {!challengeToken ? (
            <div className="border-t border-border pt-4">
              <p className="khmer-safe mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                {tr("Quick Role Switch (Demo Password: Admin@2026!)")}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {DEMO_ROLES.map((r) => (
                  <button
                    key={r.login}
                    type="button"
                    onClick={() => {
                      setLoginName(r.login);
                      setPassword("Admin@2026!");
                    }}
                    className={`khmer-safe rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                      loginName === r.login
                        ? "border-primary bg-accent text-primary"
                        : "border-border bg-muted/40 text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {tr(r.label)}
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </form>
      </div>
    </div>
  );
}
