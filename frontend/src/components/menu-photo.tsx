"use client";

import { ImagePlus, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "./auth-provider";
import { Button, Modal } from "./ui";

export const menuPhotoUrl = (photo: string) => `/api/v1/menu-photos/${photo}`;

interface Props {
  item: { id: string; label_en: string; label_km: string; photo?: string | null };
  onChanged: () => void;
}

/** The picture of a menu item in the list. People who may edit the menu tap it to change it. */
export function MenuPhoto({ item, onChanged }: Props) {
  const { can, tr } = useAuth();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const editable = can("MNU", "update");

  const thumb = item.photo ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={menuPhotoUrl(item.photo)} alt="" loading="lazy" className="h-10 w-[53px] rounded-md object-cover" />
  ) : (
    <span className="flex h-10 w-[53px] items-center justify-center rounded-md border border-dashed border-border text-muted-foreground">
      {editable ? <ImagePlus className="h-4 w-4" /> : "—"}
    </span>
  );
  if (!editable) return thumb;

  const send = async (method: "POST" | "DELETE", file?: File) => {
    setBusy(true);
    setError("");
    try {
      const body = file ? new FormData() : undefined;
      if (file) body!.append("file", file);
      await apiFetch(`/menu-items/${item.id}/photo`, { method, body });
      onChanged();
    } catch (err: any) {
      setError(tr(err?.message || "The action could not be completed."));
    } finally {
      setBusy(false);
    }
  };

  const label = tr(item.photo ? "Change photo" : "Add photo");
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} data-tip={label} aria-label={`${label}: ${item.label_en}`} className="block rounded-md hover:opacity-80">
        {thumb}
      </button>
      <Modal open={open} onClose={() => setOpen(false)} title={`${tr("Photo")} · ${item.label_en}`} subtitle="JPG, PNG or WebP, up to 15 MB. The middle of the picture is shown.">
        <div className="space-y-4">
          {item.photo ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={menuPhotoUrl(item.photo)} alt={item.label_en} className="aspect-[4/3] w-full rounded-xl border border-border object-cover" />
          ) : (
            <div className="khmer-safe flex aspect-[4/3] w-full items-center justify-center rounded-xl border border-dashed border-border text-sm text-muted-foreground">
              {tr("No photo yet")}
            </div>
          )}
          {error ? <div role="alert" className="khmer-safe rounded-lg border border-danger/25 bg-danger-soft px-3 py-2 text-xs text-danger">{error}</div> : null}
          <div className="flex justify-end gap-2">
            {item.photo ? (
              <Button variant="danger" disabled={busy} onClick={() => void send("DELETE")}>
                <Trash2 className="h-4 w-4" />
                {tr("Remove photo")}
              </Button>
            ) : null}
            <label
              className={`khmer-safe inline-flex min-h-9 cursor-pointer items-center gap-2 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground focus-within:ring-2 focus-within:ring-ring ${busy ? "pointer-events-none opacity-60" : ""}`}
            >
              <Upload className="h-4 w-4" />
              {tr(busy ? "Please wait…" : "Choose a picture")}
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="sr-only"
                disabled={busy}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) void send("POST", file);
                }}
              />
            </label>
          </div>
        </div>
      </Modal>
    </>
  );
}
