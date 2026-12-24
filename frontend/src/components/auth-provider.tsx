"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { apiFetch, clearStoredTokens, getStoredTokens, setStoredTokens } from "@/lib/api";
import { Locale, translate, tStatus } from "@/lib/i18n";

export type ThemeMode = "light" | "dark";
export type AccentColor = "indigo" | "emerald" | "amber" | "rose" | "cyan";
export type FontScale = "sm" | "md" | "lg" | "xl";

export interface OutletRecord {
  id: string;
  code: string;
  name: string;
  name_km: string;
  zone: string;
  trading_cutoff: string;
  base_currency: string;
  active: boolean;
}

export interface AuthContextValue {
  loading: boolean;
  user: any | null;
  roles: string[];
  permissions: Record<string, Record<string, boolean>>;
  canViewCost: boolean;
  canViewDeliveryPii: boolean;
  mfaVerified: boolean;
  outlets: OutletRecord[];
  terminals: any[];
  activeOutletId: string | null;
  activeOutlet: OutletRecord | null;
  tenant: any | null;
  locale: Locale;
  theme: ThemeMode;
  accent: AccentColor;
  fontScale: FontScale;
  idleLocked: boolean;
  setLocale: (loc: Locale) => void;
  setTheme: (t: ThemeMode) => void;
  setAccent: (a: AccentColor) => void;
  setFontScale: (s: FontScale) => void;
  setActiveOutlet: (outletId: string) => Promise<void>;
  unlockIdle: (password: string) => Promise<void>;
  can: (moduleCode: string, action?: string) => boolean;
  tr: (text: string | undefined | null) => string;
  trStatus: (status: string | undefined | null) => string;
  applySessionBundle: (bundle: any) => void;
  refreshMe: () => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const PUBLIC_PATHS = ["/login", "/pickup-board"];

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname() || "/";

  const [loading, setLoading] = useState(true);
  const [user, setUser] = useState<any | null>(null);
  const [roles, setRoles] = useState<string[]>([]);
  const [permissions, setPermissions] = useState<Record<string, Record<string, boolean>>>({});
  const [canViewCost, setCanViewCost] = useState(false);
  const [canViewDeliveryPii, setCanViewDeliveryPii] = useState(false);
  const [mfaVerified, setMfaVerified] = useState(false);
  const [outlets, setOutlets] = useState<OutletRecord[]>([]);
  const [terminals, setTerminals] = useState<any[]>([]);
  const [activeOutletId, setActiveOutletId] = useState<string | null>(null);
  const [tenant, setTenant] = useState<any | null>(null);
  const [idleLocked, setIdleLocked] = useState(false);

  const [locale, setLocaleState] = useState<Locale>("en");
  const [theme, setThemeState] = useState<ThemeMode>("light");
  const [accent, setAccentState] = useState<AccentColor>("indigo");
  const [fontScale, setFontScaleState] = useState<FontScale>("md");

  useEffect(() => {
    if (typeof window === "undefined") return;
    const savedLoc = window.localStorage.getItem("cfms_locale") as Locale | null;
    if (savedLoc === "en" || savedLoc === "km") setLocaleState(savedLoc);

    const savedTheme = window.localStorage.getItem("cfms_theme") as ThemeMode | null;
    if (savedTheme === "dark" || savedTheme === "light") setThemeState(savedTheme);

    const savedAccent = window.localStorage.getItem("cfms_accent") as AccentColor | null;
    if (savedAccent) setAccentState(savedAccent);

    const savedScale = window.localStorage.getItem("cfms_scale") as FontScale | null;
    if (savedScale) setFontScaleState(savedScale);
  }, []);

  useEffect(() => {
    if (typeof document === "undefined") return;
    const root = document.documentElement;
    root.classList.toggle("dark", theme === "dark");
    root.dataset.accent = accent;
    root.dataset.scale = fontScale;
    root.lang = locale;
  }, [theme, accent, fontScale, locale]);

  const setLocale = useCallback((loc: Locale) => {
    setLocaleState(loc);
    if (typeof window !== "undefined") window.localStorage.setItem("cfms_locale", loc);
  }, []);

  const setTheme = useCallback((t: ThemeMode) => {
    setThemeState(t);
    if (typeof window !== "undefined") window.localStorage.setItem("cfms_theme", t);
  }, []);

  const setAccent = useCallback((a: AccentColor) => {
    setAccentState(a);
    if (typeof window !== "undefined") window.localStorage.setItem("cfms_accent", a);
  }, []);

  const setFontScale = useCallback((s: FontScale) => {
    setFontScaleState(s);
    if (typeof window !== "undefined") window.localStorage.setItem("cfms_scale", s);
  }, []);

  const applySessionBundle = useCallback((bundle: any) => {
    if (bundle.access_token) {
      setStoredTokens(bundle.access_token, bundle.refresh_token, bundle.active_outlet_id);
    }
    setUser(bundle.user || null);
    setRoles(bundle.roles || []);
    setPermissions(bundle.permissions || {});
    setCanViewCost(Boolean(bundle.can_view_cost ?? true));
    setCanViewDeliveryPii(Boolean(bundle.can_view_delivery_pii ?? true));
    setMfaVerified(Boolean(bundle.mfa_verified));
    setOutlets(bundle.outlets || []);
    setTerminals(bundle.terminals || []);
    setActiveOutletId(bundle.active_outlet_id || null);
    if (bundle.tenant) setTenant(bundle.tenant);
  }, []);

  const refreshMe = useCallback(async () => {
    const { accessToken } = getStoredTokens();
    if (!accessToken) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await apiFetch("/auth/me");
      if (res?.data) {
        setUser(res.data.user);
        setRoles(res.data.roles || []);
        setPermissions(res.data.permissions || {});
        setCanViewCost(Boolean(res.data.can_view_cost));
        setCanViewDeliveryPii(Boolean(res.data.can_view_delivery_pii));
        setMfaVerified(Boolean(res.data.mfa_verified));
        setOutlets(res.data.outlets || []);
        setTerminals(res.data.terminals || []);
        setActiveOutletId(res.data.active_outlet_id || null);
        setTenant(res.data.tenant || null);
      }
    } catch {
      clearStoredTokens();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshMe();
  }, [refreshMe]);

  useEffect(() => {
    if (loading) return;
    const isPublic = PUBLIC_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`));
    if (!user && !isPublic) {
      router.replace("/login");
    }
  }, [loading, user, pathname, router]);

  // SEC-10: Inactive terminal auto-lock preserving server-side check
  useEffect(() => {
    if (!user) return;
    const idleMins = Number(tenant?.idle_lock_minutes || 15);
    let timer: ReturnType<typeof setTimeout>;
    const reset = () => {
      clearTimeout(timer);
      timer = setTimeout(() => setIdleLocked(true), idleMins * 60 * 1000);
    };
    reset();
    const evs = ["mousemove", "keydown", "mousedown", "touchstart"];
    evs.forEach((ev) => window.addEventListener(ev, reset, { passive: true }));
    return () => {
      clearTimeout(timer);
      evs.forEach((ev) => window.removeEventListener(ev, reset));
    };
  }, [user, tenant]);

  const setActiveOutlet = useCallback(
    async (outletId: string) => {
      const { accessToken, refreshToken } = getStoredTokens();
      setStoredTokens(accessToken, refreshToken, outletId);
      setActiveOutletId(outletId);
      await refreshMe();
    },
    [refreshMe]
  );

  const unlockIdle = useCallback(
    async (password: string) => {
      if (!user) return;
      const res = await apiFetch("/auth/login", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({
          login_name: user.login_name,
          password,
          outlet_id: activeOutletId,
          allow_password_only: true,
        }),
      });
      if (res?.data?.access_token) {
        applySessionBundle(res.data);
      }
      setIdleLocked(false);
    },
    [user, activeOutletId, applySessionBundle]
  );

  const logout = useCallback(async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST", body: JSON.stringify({}) });
    } catch {
      // ignore
    }
    clearStoredTokens();
    setUser(null);
    router.replace("/login");
  }, [router]);

  const can = useCallback(
    (moduleCode: string, action = "view") => {
      const mod = permissions[moduleCode.toUpperCase()];
      if (!mod) return false;
      if (action === "execute") {
        return Boolean(mod.execute || mod.manage || mod.approve);
      }
      return Boolean(mod[action]);
    },
    [permissions]
  );

  const tr = useCallback((text: string | undefined | null) => translate(text, locale), [locale]);
  const trStatus = useCallback((status: string | undefined | null) => tStatus(status, locale), [locale]);

  const activeOutlet = useMemo(
    () => outlets.find((o) => o.id === activeOutletId) || outlets[0] || null,
    [outlets, activeOutletId]
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      loading,
      user,
      roles,
      permissions,
      canViewCost,
      canViewDeliveryPii,
      mfaVerified,
      outlets,
      terminals,
      activeOutletId,
      activeOutlet,
      tenant,
      locale,
      theme,
      accent,
      fontScale,
      idleLocked,
      setLocale,
      setTheme,
      setAccent,
      setFontScale,
      setActiveOutlet,
      unlockIdle,
      can,
      tr,
      trStatus,
      applySessionBundle,
      refreshMe,
      logout,
    }),
    [
      loading,
      user,
      roles,
      permissions,
      canViewCost,
      canViewDeliveryPii,
      mfaVerified,
      outlets,
      terminals,
      activeOutletId,
      activeOutlet,
      tenant,
      locale,
      theme,
      accent,
      fontScale,
      idleLocked,
      setLocale,
      setTheme,
      setAccent,
      setFontScale,
      setActiveOutlet,
      unlockIdle,
      can,
      tr,
      trStatus,
      applySessionBundle,
      refreshMe,
      logout,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
