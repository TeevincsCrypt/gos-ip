import Link from "next/link";
import { DemoButton } from "@/components/DemoButton";
import { ClaimBadge, Mark } from "@/components/ui";
import type { ClaimStatus } from "@/lib/types";

const AGENTS = [
  ["Evidence Agent", "Splits the report into claims that can each be checked, and inspects uploads."],
  ["Source Agent", "Searches the public web, reads the underlying pages and quotes them exactly."],
  ["Geo-Temporal Agent", "Locates every stated place and compares every stated time."],
  ["Verification Agent", "Weighs the evidence for and against each claim and assigns a status."],
  ["Adversarial Reviewer", "Attacks the findings, and can send the Source Agent back for more."],
  ["Synthesis Agent", "Writes the assessment, keeping what is known apart from what is not."],
];

const STATUSES: [ClaimStatus, string][] = [
  ["CORROBORATED", "Two or more independent sources support it and none credibly dispute it."],
  ["PARTIALLY_CORROBORATED", "One source supports it, or only part of it is supported."],
  ["CONFLICTING", "Credible sources disagree. Both sides are shown."],
  ["CONTRADICTED", "The evidence on record says otherwise."],
  ["UNVERIFIED", "No direct evidence was found. That does not make it false."],
];

export default function Landing() {
  return (
    <>
      <header className="mx-auto flex max-w-6xl items-center justify-between px-4 py-5 sm:px-6">
        <span className="flex items-center gap-2 font-semibold"><Mark className="size-6 text-signal" />GOS-IP</span>
        <Link href="/dashboard" className="btn-quiet">Open dashboard</Link>
      </header>
      <main>
        <section className="mx-auto max-w-6xl px-4 pb-16 pt-14 sm:px-6 sm:pt-20">
          <h1 className="max-w-3xl text-4xl font-semibold tracking-tight sm:text-6xl">Turn fragmented reports into evidence-backed intelligence.</h1>
          <p className="mt-6 max-w-2xl text-lg text-soft">Submit an incident report. Six AI agents break it into claims, search for independent sources, challenge their own conclusions, and show you the evidence behind every one.</p>
          <div className="mt-8 flex flex-wrap items-start gap-3">
            <Link href="/investigations/new" className="btn-primary">Start an investigation</Link>
            <DemoButton />
          </div>
        </section>

        <section className="border-y border-line bg-panel">
          <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
            <h2 className="text-2xl font-semibold">How an investigation runs</h2>
            <ol className="mt-8 grid gap-x-10 gap-y-7 sm:grid-cols-2 lg:grid-cols-3">
              {AGENTS.map(([name, text], i) => (
                <li key={name} className="flex gap-4">
                  <span className="font-mono text-signal">{i + 1}</span>
                  <div><h3 className="font-medium">{name}</h3><p className="mt-1 text-sm text-soft">{text}</p></div>
                </li>
              ))}
            </ol>
            <p className="mt-10 max-w-2xl text-sm text-soft">Then it stops and waits. A person reads the report and approves or rejects it. Nothing is published, and nobody is contacted.</p>
          </div>
        </section>

        <section className="mx-auto grid max-w-6xl gap-12 px-4 py-16 sm:px-6 lg:grid-cols-2">
          <div>
            <h2 className="text-2xl font-semibold">Uncertainty stays visible</h2>
            <p className="mt-3 text-soft">Every claim gets one of these statuses, with its sources. Fixed rules check each one, so a model cannot call something corroborated without the evidence on record.</p>
            <dl className="mt-6 divide-y divide-line border-y border-line">
              {STATUSES.map(([s, text]) => (
                <div key={s} className="grid gap-1 py-3 sm:grid-cols-[13rem_1fr]"><dt><ClaimBadge status={s} /></dt><dd className="text-sm text-soft">{text}</dd></div>
              ))}
            </dl>
          </div>
          <div>
            <h2 className="text-2xl font-semibold">Example: a blast, a rumour and a copied story</h2>
            <p className="mt-3 text-soft">The demo is a fictional explosion near a market in the invented town of Port Halden. The report says a bomb killed five people.</p>
            <p className="mt-3 text-soft">The controlled sources include a syndicated copy, a forum post that names a different place, and an official statement. The agents work through them live, so results can differ slightly between runs.</p>
            <div className="mt-6"><DemoButton /></div>
          </div>
        </section>
      </main>
      <footer className="border-t border-line px-4 py-6 text-center text-sm text-muted">GOS-IP supports human judgement. It does not determine guilt or replace emergency services.</footer>
    </>
  );
}
