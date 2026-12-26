"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Mail, MessageSquare, RefreshCw, Save, Send, Webhook } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, FieldLabel, Input, PillToggle, Section, Select, TableEmpty, Th } from "@/components/ui";
import { apiFetch } from "@/lib/api";

type Kind = "telegram" | "webhook" | "sms" | "email";
type Channel = { kind: Kind; enabled: boolean; config: Record<string, any>; categories: string[]; has_secret: boolean };
type Field = { key: string; label: string; placeholder?: string; optional?: boolean; when?: string };
type Note = { tone: "success" | "danger"; lines: string[] };

const LOOK: Record<Kind, { title: string; help: string; icon: React.ComponentType<{ className?: string }>; secret: string; fields: Field[] }> = {
  telegram: {
    title: "Telegram",
    help: "Create a bot with @BotFather, add it to your group, then enter the bot token and the chat ID of the group.",
    icon: Send,
    secret: "Bot token",
    fields: [{ key: "chat_ids", label: "Chat IDs", placeholder: "-1001234567890" }],
  },
  webhook: {
    title: "Webhook",
    help: "Each alert is posted as JSON to your address and signed in the X-CFMS-Signature header.",
    icon: Webhook,
    secret: "Signing key (at least 16 characters)",
    fields: [{ key: "url", label: "Web address", placeholder: "https://example.com/hooks/cafe" }],
  },
  sms: {
    title: "SMS",
    help: "Use a Twilio account, or a local SMS gateway that accepts JSON and a bearer key. Your provider charges for each SMS.",
    icon: MessageSquare,
    secret: "Auth token or API key",
    fields: [
      { key: "account_sid", label: "Twilio Account SID", placeholder: "AC...", when: "twilio" },
      { key: "url", label: "Gateway address", placeholder: "https://sms.example.com/send", when: "http" },
      { key: "sender", label: "Sender name or number", placeholder: "+15005550006" },
      { key: "to_numbers", label: "Phone numbers", placeholder: "+85512345678, +85598765432" },
      { key: "to_field", label: "Name of the phone field", placeholder: "to", optional: true, when: "http" },
      { key: "text_field", label: "Name of the text field", placeholder: "text", optional: true, when: "http" },
    ],
  },
  email: {
    title: "Email",
    help: "Use the outgoing mail server of your email provider. Gmail needs an app password.",
    icon: Mail,
    secret: "Mail password",
    fields: [
      { key: "host", label: "Mail server", placeholder: "smtp.example.com" },
      { key: "port", label: "Port", placeholder: "587" },
      { key: "username", label: "User name", optional: true },
      { key: "from_address", label: "Sender address", placeholder: "cafe@example.com" },
      { key: "recipients", label: "Recipients", placeholder: "manager@example.com, owner@example.com" },
    ],
  },
};

const ALERTS: Record<string, string> = {
  inventory: "Low stock",
  payment: "Unconfirmed payments",
  kitchen: "Late kitchen tickets",
  cash: "Drawer differences",
  pickup: "Orders ready",
  system: "Backup problems",
};

const STATUS_TONE: Record<string, "success" | "warning" | "danger"> = { sent: "success", queued: "warning", sending: "warning", failed: "danger" };

function ChannelCard({ saved, categories, onChanged }: { saved: Channel; categories: string[]; onChanged: () => Promise<void> }) {
  const { tr } = useAuth();
  const look = LOOK[saved.kind];
  const Icon = look.icon;
  const [draft, setDraft] = useState<Channel>(saved);
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note | null>(null);

  useEffect(() => setDraft(saved), [saved]);

  const provider = draft.config.provider || "twilio";
  const setField = (key: string, value: string) => setDraft((d) => ({ ...d, config: { ...d.config, [key]: value } }));
  const dirty = secret !== "" || JSON.stringify(draft) !== JSON.stringify(saved);

  const act = async (work: () => Promise<Note>) => {
    setBusy(true);
    setNote(null);
    try {
      setNote(await work());
    } catch (err: any) {
      setNote({ tone: "danger", lines: [err?.message || "The settings could not be saved."] });
    } finally {
      setBusy(false);
    }
  };

  const save = () =>
    act(async () => {
      const config = saved.kind === "sms" ? { ...draft.config, provider } : draft.config;
      await apiFetch(`/settings/message-channels/${saved.kind}`, {
        method: "PUT",
        body: JSON.stringify({ enabled: draft.enabled, config, categories: draft.categories, secret }),
      });
      setSecret("");
      await onChanged();
      return { tone: "success", lines: ["Saved. Send a test message to check it."] };
    });

  const test = () =>
    act(async () => {
      const res = await apiFetch(`/settings/message-channels/${saved.kind}/test`, { method: "POST" });
      const rows: { recipient: string; status: string; error: string | null }[] = res?.data || [];
      await onChanged();
      return {
        tone: rows.every((r) => r.status === "sent") ? "success" : "danger",
        lines: rows.map((r) => `${r.recipient}: ${tr(r.status === "sent" ? "Test message sent" : r.error || "Failed")}`),
      };
    });

  return (
    <Section title={look.title} description={look.help} actions={<Badge tone={saved.enabled ? "success" : "neutral"}>{saved.enabled ? "On" : "Off"}</Badge>}>
      <form
        className="space-y-4"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <PillToggle
          checked={draft.enabled}
          onChange={(enabled) => setDraft({ ...draft, enabled })}
          label="Send alerts here"
          description="Only alerts raised after you switch this on are sent"
        />
        {saved.kind === "sms" ? (
          <div>
            <FieldLabel required>SMS provider</FieldLabel>
            <Select
              value={provider}
              onChange={(v) => setField("provider", v)}
              options={[
                { value: "twilio", label: "Twilio" },
                { value: "http", label: tr("Other SMS gateway") },
              ]}
            />
          </div>
        ) : null}
        {saved.kind === "email" ? (
          <div>
            <FieldLabel required>Encryption</FieldLabel>
            <Select
              value={draft.config.security || "starttls"}
              onChange={(v) => setField("security", v)}
              options={[
                { value: "starttls", label: tr("STARTTLS (port 587)") },
                { value: "ssl", label: tr("SSL (port 465)") },
                { value: "none", label: tr("None (local server only)") },
              ]}
            />
          </div>
        ) : null}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {look.fields
            .filter((f) => !f.when || f.when === provider)
            .map((f) => {
              const value = draft.config[f.key];
              return (
                <div key={f.key}>
                  <FieldLabel required={!f.optional}>{f.label}</FieldLabel>
                  <Input
                    aria-label={tr(f.label)}
                    value={Array.isArray(value) ? value.join(", ") : value ?? ""}
                    placeholder={f.placeholder}
                    onChange={(e) => setField(f.key, e.target.value)}
                  />
                </div>
              );
            })}
          <div>
            <FieldLabel>{look.secret}</FieldLabel>
            <Input
              aria-label={tr(look.secret)}
              type="password"
              autoComplete="new-password"
              value={secret}
              placeholder={saved.has_secret ? "Saved. Leave empty to keep it" : "Not set"}
              onChange={(e) => setSecret(e.target.value)}
            />
          </div>
        </div>
        <fieldset>
          <legend className="khmer-safe mb-1.5 text-xs font-semibold text-muted-foreground">{tr("Alerts to send")}</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            {categories.map((c) => (
              <label key={c} className="khmer-safe inline-flex items-center gap-2 text-sm text-foreground">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-primary"
                  checked={draft.categories.includes(c)}
                  onChange={(e) =>
                    setDraft({ ...draft, categories: e.target.checked ? [...draft.categories, c] : draft.categories.filter((x) => x !== c) })
                  }
                />
                {tr(ALERTS[c] || c)}
              </label>
            ))}
          </div>
        </fieldset>
        {note ? (
          <div
            role="status"
            className={`khmer-safe break-words rounded-lg border px-3 py-2 text-sm ${
              note.tone === "success" ? "border-success/25 bg-success-soft text-success" : "border-danger/25 bg-danger-soft text-danger"
            }`}
          >
            {note.lines.map((line) => (
              <div key={line}>{tr(line)}</div>
            ))}
          </div>
        ) : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="outline" onClick={test} disabled={busy || dirty || Object.keys(saved.config).length === 0}>
            <Icon className="h-4 w-4" />
            {tr("Send test message")}
          </Button>
          <Button type="submit" disabled={busy || !dirty}>
            <Save className="h-4 w-4" />
            {tr("Save")}
          </Button>
        </div>
      </form>
    </Section>
  );
}

export function MessagingPanel() {
  const { tr } = useAuth();
  const [data, setData] = useState<{ sending_allowed: boolean; categories: string[]; channels: Channel[] } | null>(null);
  const [log, setLog] = useState<any[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [channels, deliveries] = await Promise.all([apiFetch("/settings/message-channels"), apiFetch("/settings/message-deliveries?page_size=20")]);
      setData(channels?.data || null);
      setLog(deliveries?.items || []);
      setError("");
    } catch (err: any) {
      setError(err?.message || "The message settings could not be loaded.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (error) return <div className="khmer-safe rounded-xl border border-danger/25 bg-danger-soft px-4 py-3 text-sm text-danger">{tr(error)}</div>;
  if (!data) return <div className="khmer-safe p-6 text-sm text-muted-foreground">{tr("Loading...")}</div>;

  return (
    <div className="space-y-6">
      {!data.sending_allowed ? (
        <div className="khmer-safe rounded-xl border border-warning/30 bg-warning-soft px-4 py-3 text-sm text-warning">
          {tr("Sending is switched off on this server, so no message leaves it.")}
        </div>
      ) : null}
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-2">
        {data.channels.map((c) => (
          <ChannelCard key={c.kind} saved={c} categories={data.categories} onChanged={load} />
        ))}
      </div>
      <Section
        title="Recent messages"
        flush
        actions={
          <Button variant="outline" size="sm" onClick={load}>
            <RefreshCw className="h-4 w-4" />
            {tr("Refresh")}
          </Button>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr>
                <Th>Time</Th>
                <Th>Channel</Th>
                <Th>Recipient</Th>
                <Th>Message</Th>
                <Th>Status</Th>
              </tr>
            </thead>
            <tbody>
              {log.length === 0 ? <TableEmpty message="No messages sent yet" colSpan={5} /> : null}
              {log.map((m) => (
                <tr key={m.id} className="border-t border-border align-top">
                  <td className="whitespace-nowrap px-4 py-3 tabular-nums text-muted-foreground">{new Date(m.created_at).toLocaleString()}</td>
                  <td className="px-4 py-3">{LOOK[m.kind as Kind]?.title || m.kind}</td>
                  <td className="max-w-56 break-all px-4 py-3">{m.recipient}</td>
                  <td className="khmer-safe px-4 py-3">{tr(m.subject)}</td>
                  <td className="khmer-safe px-4 py-3">
                    <Badge tone={STATUS_TONE[m.status] || "neutral"}>{m.status}</Badge>
                    {m.error ? <div className="mt-1 text-xs text-muted-foreground">{tr(m.error)}</div> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  );
}
