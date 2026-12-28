"use client";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { message } from "@/lib/api";
import { open } from "@/lib/public";
import type { PublicForm } from "@/lib/types";
import { Loading, Notice } from "./ui";

const mb = (n: number) => `${(n / 1024 ** 2).toFixed(1)} MB`;

export function ContributeForm() {
  const { token } = useParams<{ token: string }>();
  const [form, setForm] = useState<PublicForm | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [basis, setBasis] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  useEffect(() => { let live = true; open<PublicForm>(token).then((f) => live && setForm(f), (e) => live && setError(message(e))); return () => { live = false; }; }, [token]);

  if (!form) return error ? <div className="mt-8"><Notice tone="contra">{error}</Notice></div> : <Loading what="the form" />;
  if (sent) return (
    <div className="mt-8" role="status"><h1 className="text-3xl font-medium">Your report was sent</h1>
      <p className="mt-3 text-soft">The person who runs this investigation will read it and decide whether to use it. You will not get a reply, because nothing about you was asked.</p>
      <p className="mt-3 text-soft">GOS-IP does not alert emergency services. If someone is in danger, call your local emergency number.</p>
      <button className="btn-quiet mt-6" onClick={() => { setSent(false); setFiles([]); setBasis(""); }}>Send another report</button></div>
  );

  const size = files.reduce((n, f) => n + f.size, 0), photos = files.filter((f) => !f.type.startsWith("video/")).length, videos = files.length - photos;
  const problem = size > form.max_mb * 1024 ** 2 ? `The files are ${mb(size)} together. At most ${form.max_mb} MB can be sent.` : videos > 1 || photos > form.max_photos ? `Send at most ${form.max_photos} photos and 1 video.` : null;

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    data.delete("files");
    files.forEach((f, i) => data.append("files", f, `file-${i + 1}`)); // file names can hold private details
    setBusy(true); setError(null);
    try { await open(token, data); setSent(true); window.scrollTo(0, 0); } catch (x) { setError(message(x)); }
    setBusy(false);
  }

  return (
    <form className="mt-8 space-y-6" onSubmit={submit}>
      <div><p className="nav text-signal">Send evidence</p><h1 className="mt-1 text-3xl font-medium [overflow-wrap:anywhere]">{form.title}</h1>
        {form.note && <p className="mt-3 whitespace-pre-wrap text-soft [overflow-wrap:anywhere]">{form.note}</p>}</div>
      <Notice tone="doubt">This is not an emergency service. If someone is in danger, call your local emergency number first. Do not take risks to get a picture.</Notice>

      <label className="block font-medium">What do you know?
        <textarea name="statement" className="field mt-1 min-h-36 font-normal" required minLength={15} maxLength={3000} placeholder="What happened, in your own words. Say what you saw yourself and what you were told." /></label>
      <fieldset><legend className="font-medium">How do you know it?</legend>
        <div className="mt-2 space-y-2">{[["witnessed", "I saw it, or I took these pictures"], ["received", "Someone else told me, or sent me these pictures"]].map(([v, l]) => (
          <label key={v} className="flex items-start gap-2.5"><input type="radio" name="basis" value={v} required checked={basis === v} onChange={() => setBasis(v)} className="mt-1.5 accent-pine" />{l}</label>))}</div></fieldset>
      <label className="block font-medium">Photos or a short video <span className="font-normal text-muted">(optional)</span>
        <input type="file" multiple accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm" aria-describedby="limits" onChange={(e) => { setFiles([...(e.target.files ?? [])]); }}
          className="mt-2 block w-full text-sm font-normal file:mr-3 file:rounded-full file:border file:border-line file:bg-card file:px-4 file:py-2 file:text-sm" /></label>
      <p id="limits" className="!mt-2 text-sm text-muted">Up to {form.max_photos} photos and 1 video of at most {form.max_seconds} seconds, {form.max_mb} MB together.{files.length > 0 && ` You chose ${files.length} ${files.length === 1 ? "file" : "files"}, ${mb(size)}.`}</p>
      {problem && <p role="alert" className="text-sm text-contra">{problem}</p>}
      <div className="grid gap-4 sm:grid-cols-[2fr_1fr_1fr]">
        <label className="block text-sm font-medium">Where was it? <span className="font-normal text-muted">(optional)</span><input name="place" className="field mt-1 font-normal" maxLength={200} placeholder="Street, building or area" /></label>
        <label className="block text-sm font-medium">Date<input name="date" type="date" className="field mt-1 font-normal" /></label>
        <label className="block text-sm font-medium">Local time<input name="time" type="time" className="field mt-1 font-normal" /></label>
      </div>
      <div aria-hidden className="absolute -left-[9999px]"><label>Website<input name="website" tabIndex={-1} autoComplete="off" /></label></div>

      <section className="border-t border-line pt-5 text-sm text-soft"><h2 className="font-medium text-text">Before you send</h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5">
          <li>Your name and contact details are not asked for. Do not write them, or anyone else&apos;s, in the text.</li>
          <li>The place and device details hidden inside your files are removed before they are stored. Faces, voices and everything visible stay as they are.</li>
          <li>The person who runs the investigation sees all you send. If they accept it, AI services read it too, and a short summary is added to their report.</li>
          <li>What you send is treated as unverified. Naming a person as guilty is left out of the report.</li>
        </ul></section>
      {error && <p role="alert" className="text-contra">{error}</p>}
      <button className="btn-primary" disabled={busy || !!problem}>{busy ? "Sending. Keep this page open" : "Send report"}</button>
    </form>
  );
}
