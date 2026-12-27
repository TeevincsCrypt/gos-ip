"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, get, message, post } from "@/lib/api";
import { words } from "@/lib/labels";
import type { Investigation, SystemStatus } from "@/lib/types";
import { Notice } from "./ui";

const CATEGORIES = ["explosion", "fire", "flood", "civil_unrest", "transport", "infrastructure", "health", "crime", "other"];
const TYPES = "image/jpeg,image/png,image/webp,application/pdf,text/plain";
const MAX = 8 * 1024 * 1024;

export function NewInvestigationForm() {
  const router = useRouter();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [files, setFiles] = useState<{ file: File; note: string }[]>([]);
  const [draftId, setDraftId] = useState<string | null>(null);
  const [uploaded, setUploaded] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { get<SystemStatus>("/status").then(setStatus, () => {}); }, []);

  function addFiles(list: FileList | null) {
    const next = [...files, ...Array.from(list ?? []).map((file) => ({ file, note: "" }))];
    setError(next.some((f) => f.file.size > MAX) ? "Files must be 8 MB or smaller." : next.length > 4 ? "You can add up to 4 files." : null);
    setFiles(next.filter((f) => f.file.size <= MAX).slice(0, 4));
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const text = (k: string) => String(f.get(k) ?? "").trim() || null;
    const date = text("date");
    setBusy(true);
    setError(null);
    try {
      // A retry after a failed upload continues with the same draft.
      const id = draftId ?? (await post<Investigation>("/investigations", {
        title: text("title"), description: text("description"), category: text("category"), reported_location: text("location"),
        reported_at: date ? (text("time") ? new Date(`${date}T${text("time")}`).toISOString() : `${date}T00:00:00Z`) : null,
      })).id;
      setDraftId(id);
      for (let i = uploaded; i < files.length; i++) {
        const body = new FormData();
        body.append("file", files[i].file);
        body.append("description", files[i].note);
        await post(`/investigations/${id}/media`, body);
        setUploaded(i + 1);
      }
      await post(`/investigations/${id}/start`);
      router.push(`/investigations/${id}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return router.push("/signin");
      setError(message(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="max-w-2xl">
      <h1 className="text-3xl font-medium sm:text-4xl">New investigation</h1>
      <p className="mt-2 text-sm text-soft">Paste or describe what was reported. It is treated as unverified. Leave out names of private individuals.</p>
      {status && !status.search && <div className="mt-5"><Notice tone="doubt">Web search is not configured, so this investigation cannot find outside sources. Its claims will stay unverified.</Notice></div>}
      <fieldset disabled={busy} className="mt-6 space-y-5">
        <label className="block text-sm">Incident title<input name="title" className="field mt-1" required minLength={3} maxLength={200} disabled={!!draftId} /></label>
        <label className="block text-sm">What was reported
          <textarea name="description" className="field mt-1 min-h-36" required minLength={20} maxLength={6000} disabled={!!draftId} />
          <span className="mt-1 block text-muted">Include where, when and how you heard it, if you know.</span></label>
        <div className="grid gap-5 sm:grid-cols-2">
          <label className="block text-sm">Location (optional)<input name="location" className="field mt-1" maxLength={300} placeholder="Place, city, country" disabled={!!draftId} /></label>
          <label className="block text-sm">Category<select name="category" className="field mt-1" defaultValue="other" disabled={!!draftId}>{CATEGORIES.map((c) => <option key={c} value={c}>{words(c)}</option>)}</select></label>
          <label className="block text-sm">Date (optional)<input name="date" type="date" className="field mt-1" disabled={!!draftId} /></label>
          <label className="block text-sm">Time (optional)<input name="time" type="time" className="field mt-1" disabled={!!draftId} /></label>
        </div>
        <div>
          <label className="block text-sm">Photos and documents (optional)
            <input type="file" multiple accept={TYPES} className="field mt-1 file:mr-3 file:border-0 file:bg-transparent file:text-signal" onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} /></label>
          <p className="mt-1 text-sm text-muted">Up to 4 files, 8 MB each: JPEG, PNG, WebP, PDF or text. An upload is recorded as context and never counts as proof.</p>
          <ul className="mt-3 space-y-2">
            {files.map(({ file, note }, i) => (
              <li key={i} className="flex flex-wrap items-center gap-3 text-sm">
                <span className="min-w-0 max-w-48 truncate">{file.name}</span>
                <input className="field min-w-40 flex-1" maxLength={500} aria-label={`Where ${file.name} came from`} placeholder="Where did this come from?" value={note}
                  onChange={(e) => setFiles(files.map((x, j) => (j === i ? { ...x, note: e.target.value } : x)))} />
                {i >= uploaded && <button type="button" className="text-muted hover:text-text" onClick={() => setFiles(files.filter((_, j) => j !== i))}>Remove</button>}
              </li>
            ))}
          </ul>
        </div>
      </fieldset>
      {error && <p role="alert" className="mt-5 text-sm text-contra">{error}</p>}
      <button className="btn-primary mt-6" disabled={busy}>{busy ? "Submitting…" : "Start investigation"}</button>
    </form>
  );
}
