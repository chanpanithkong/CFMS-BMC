"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ChefHat, Coffee, KeyRound, Package, ReceiptText, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { LanguageMenu } from "@/components/language-menu";
import { Badge, Button, FieldLabel, Input } from "@/components/ui";
import { apiFetch } from "@/lib/api";

const FEATURES = [
  { icon: Coffee, title: "Fast counter and table service", text: "Take orders, split bills and accept US dollars or riel." },
  { icon: ChefHat, title: "Kitchen and bar in step", text: "Every ticket reaches the right station with its allergens and notes." },
  { icon: Package, title: "Stock that follows the recipe", text: "Each sale uses the oldest good stock first and warns before it runs out." },
  { icon: ReceiptText, title: "Books that balance", text: "Sales, refunds, waste and shift closings post to the ledger." },
];

export default function LoginPage() {
  const router = useRouter();
  const { applySessionBundle, tr } = useAuth();

  const [loginName, setLoginName] = useState("");
  const [password, setPassword] = useState("");
  const [challengeToken, setChallengeToken] = useState<string | null>(null);
  const [changeToken, setChangeToken] = useState<string | null>(null);
  const [newPassword, setNewPassword] = useState("");
  const [repeated, setRepeated] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // Testing only: empty unless QUICK_LOGIN is on and this is the computer that runs the system
  const [quick, setQuick] = useState<string[]>([]);
  useEffect(() => {
    apiFetch("/auth/quick-login", { skipAuth: true })
      .then((res) => setQuick(res.data || []))
      .catch(() => {});
  }, []);

  const quickLogin = async (name: string) => {
    setBusy(true);
    setError("");
    try {
      const { data } = await apiFetch("/auth/quick-login", { method: "POST", skipAuth: true, body: JSON.stringify({ login_name: name }) });
      applySessionBundle(data);
      router.replace("/");
    } catch (err: any) {
      setError(tr(err?.message || "Authentication failed"));
    } finally {
      setBusy(false);
    }
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (changeToken && newPassword !== repeated) {
        setError(tr("The two passwords are not the same."));
        return;
      }
      const [path, body] = changeToken
        ? ["/auth/first-password", { change_token: changeToken, new_password: newPassword }]
        : challengeToken
          ? ["/auth/challenge", { challenge_token: challengeToken, code: totpCode }]
          : ["/auth/login", { login_name: loginName, password }];
      const { data } = await apiFetch(path as string, { method: "POST", skipAuth: true, body: JSON.stringify(body) });
      if (data.password_change_required) {
        setChangeToken(data.change_token);
        setChallengeToken(null);
        setPassword("");
      } else if (data.mfa_required) {
        setChallengeToken(data.challenge_token);
      } else {
        applySessionBundle(data);
        router.replace("/");
      }
    } catch (err: any) {
      // A step that expired starts again from the first screen
      if (err?.code === "INVALID_CHALLENGE") {
        setChangeToken(null);
        setChallengeToken(null);
      }
      setError(tr(err?.message || "Authentication failed"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[1.1fr_1fr]">
      <aside className="relative hidden flex-col overflow-hidden bg-[linear-gradient(150deg,oklch(0.3_0.06_175),oklch(0.22_0.045_195))] p-12 text-white lg:flex">
        <div aria-hidden className="absolute -left-24 -top-24 size-96 rounded-full bg-[oklch(0.6_0.12_165)] opacity-25 blur-3xl" />
        <div aria-hidden className="absolute -right-20 bottom-0 size-80 rounded-full bg-[oklch(0.75_0.13_80)] opacity-20 blur-3xl" />
        <div aria-hidden className="absolute inset-0 bg-[radial-gradient(circle_at_1px_1px,rgb(255_255_255/0.06)_1px,transparent_0)] [background-size:22px_22px]" />
        <div className="relative flex items-center gap-3">
          <span className="relative grid size-10 place-items-center rounded-xl bg-white/15 ring-1 ring-white/20">
            <Coffee className="size-5" />
            <span aria-hidden className="absolute -bottom-0.5 -right-0.5 size-3 rounded-full border-2 border-[oklch(0.28_0.055_180)] bg-[oklch(0.78_0.13_80)]" />
          </span>
          <div>
            <p className="khmer-safe font-semibold tracking-tight">{tr("ICT BMC Café & F&B POS")}</p>
            <p className="khmer-safe text-xs text-white/70">{tr("Multi-Outlet Café & Restaurant Operations")}</p>
          </div>
        </div>
        <div className="relative my-auto max-w-lg pt-12">
          <h2 className="text-3xl font-semibold leading-tight tracking-tight">{tr("Run the counter, the kitchen and the books from one place.")}</h2>
          <ul className="mt-8 grid gap-5">
            {FEATURES.map((f) => (
              <li key={f.title} className="flex gap-3">
                <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-white/10 ring-1 ring-white/15">
                  <f.icon className="size-4" />
                </span>
                <span>
                  <span className="khmer-safe block text-sm font-medium">{tr(f.title)}</span>
                  <span className="khmer-safe block text-sm text-white/70">{tr(f.text)}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      </aside>

      <main className="flex items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-sm">
          <div className="mb-6 flex justify-end">
            <LanguageMenu />
          </div>
          <p className="khmer-safe mb-8 text-lg font-semibold text-primary lg:hidden">{tr("ICT BMC Café & F&B POS")}</p>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">{tr("Welcome back")}</h1>
          <p className="khmer-safe mb-7 mt-1 text-sm text-muted-foreground">{tr("Sign in with your staff account to continue.")}</p>

        <form onSubmit={handleLogin} className="space-y-4">
          {error ? (
            <div className="khmer-safe rounded-lg border border-danger/25 bg-danger-soft px-3.5 py-2.5 text-xs font-medium text-danger">
              {error}
            </div>
          ) : null}

          {changeToken ? (
            <>
              <p className="khmer-safe text-sm text-muted-foreground">
                {tr("Choose your own password: at least 8 characters, with letters and digits or signs. Nobody else should know it.")}
              </p>
              <div>
                <FieldLabel required>New Password</FieldLabel>
                <Input autoFocus type="password" autoComplete="new-password" minLength={8} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required />
              </div>
              <div>
                <FieldLabel required>Repeat New Password</FieldLabel>
                <Input type="password" autoComplete="new-password" minLength={8} value={repeated} onChange={(e) => setRepeated(e.target.value)} required />
              </div>
            </>
          ) : !challengeToken ? (
            <>
              <div>
                <FieldLabel required>Staff Login Name</FieldLabel>
                <Input
                  value={loginName}
                  onChange={(e) => setLoginName(e.target.value)}
                  placeholder="Enter login name"
                  autoComplete="username"
                  autoCapitalize="none"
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
                  autoComplete="current-password"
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
            {busy ? tr("Authenticating...") : changeToken ? tr("Save and Sign In") : challengeToken ? tr("Verify 2FA Code") : tr("Sign In")}
          </Button>
        </form>

        {quick.length && !changeToken && !challengeToken ? (
          <div className="mt-6 border-t border-border pt-4">
            <p className="khmer-safe mb-2 text-xs text-muted-foreground">{tr("For testing, on this computer only: sign in with one click")}</p>
            <div className="flex flex-wrap gap-1.5">
              {quick.map((name) => (
                <Button key={name} variant="outline" size="sm" disabled={busy} onClick={() => void quickLogin(name)}>
                  {name}
                </Button>
              ))}
            </div>
          </div>
        ) : null}
        </div>
      </main>
    </div>
  );
}
