import Link from "next/link";
import { DemoButton } from "@/components/DemoButton";
import { Scene } from "@/components/Scene";
import { ClaimBadge, ConfidenceMeter, Mark } from "@/components/ui";
import type { ClaimStatus, Confidence } from "@/lib/types";

const REPO = "https://github.com/TeevincsCrypt/gos-ip";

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

/** Copied from a real investigation run on the live app on 27 December 2026. */
const FINDINGS: { claim: string; status: ClaimStatus; confidence: Confidence; quotes: [string, string, string][] }[] = [
  { claim: "A funicular railway car crashed in Lisbon, Portugal.", status: "CORROBORATED", confidence: "HIGH", quotes: [
    ["a funicular train derailed in Lisbon", "irishcentral.com", "https://www.irishcentral.com/news/lisbon-disaster-irish"],
    ["Gloria Funicular Crash In Lisbon, Portugal", "newsweek.com", "https://www.newsweek.com/lisbon-portugal-gloria-funicular-deaths-injuries-live-updates-2124108"]] },
  { claim: "More than thirty people died as a result of the crash.", status: "CONTRADICTED", confidence: "HIGH", quotes: [
    ["Sixteen people died", "bbc.com", "https://www.bbc.com/news/articles/c2dnp9pre2lo"],
    ["At least 15 people have been killed", "newsweek.com", "https://www.newsweek.com/lisbon-portugal-gloria-funicular-deaths-injuries-live-updates-2124108"]] },
  { claim: "The cable of the funicular had snapped, causing the crash.", status: "CORROBORATED", confidence: "HIGH", quotes: [
    ["the cable connecting the two carriages had given way", "bbc.com", "https://www.bbc.com/news/articles/c2dnp9pre2lo"],
    ["broken traction cable", "newsweek.com", "https://www.newsweek.com/lisbon-portugal-gloria-funicular-deaths-injuries-live-updates-2124108"]] },
];

export default function Landing() {
  return (
    <>
      <div className="relative isolate flex min-h-[max(100svh,44rem)] flex-col">
        <Scene priority position="object-[62%_100%] sm:object-bottom" />
        <header className="grid grid-cols-[auto_1fr] items-center gap-4 px-4 py-4 sm:px-8 md:grid-cols-[1fr_auto_1fr]">
          <nav className="nav hidden gap-7 md:flex" aria-label="Page">
            <Link href="/example" className="hover:underline">Example</Link><a href="#agents" className="hover:underline">Agents</a><a href={REPO} className="hover:underline">Code</a>
          </nav>
          <span className="flex items-center gap-2 text-xl font-medium"><Mark className="size-6" />GOS-IP</span>
          <Link href="/dashboard" className="btn-primary nav justify-self-end">Open dashboard</Link>
        </header>
        <main className="mx-auto w-full max-w-4xl px-4 pt-[7svh] text-center sm:px-6">
          <h1 className="text-[2.1rem] leading-[1.08] sm:text-5xl lg:text-6xl lg:leading-[1.05]">Turn fragmented reports into evidence-backed intelligence</h1>
          <p className="mx-auto mt-5 max-w-xl text-base text-soft sm:text-lg">Submit an incident report. Six AI agents check every claim against independent sources and show you the evidence.</p>
          <div className="mt-7 flex flex-wrap items-start justify-center gap-3">
            <Link href="/investigations/new" className="btn-primary">Start an investigation</Link>
            <DemoButton />
          </div>
          <p className="mt-5"><Link href="/example" className="font-medium underline underline-offset-4 hover:no-underline">Or read a finished investigation, no sign-in needed</Link></p>
        </main>
      </div>

      <section id="example" className="mx-auto max-w-6xl px-4 py-20 sm:px-6 sm:py-28">
        <div className="grid gap-10 lg:grid-cols-[22rem_1fr] lg:gap-16">
          <div className="lg:sticky lg:top-10 lg:self-start">
            <h2 className="text-3xl sm:text-4xl">One report, taken apart</h2>
            <p className="mt-4 text-soft">This was submitted to the live app:</p>
            <blockquote className="mt-4 border-l-2 border-pine pl-4 text-lg">A funicular railway car crashed in Lisbon, Portugal on 3 September 2025. A message group says more than thirty people died and that the cable had snapped.</blockquote>
            <p className="mt-4 text-soft">The crash was real. The death toll was not. Three of the five findings are shown here, with the words each source used.</p>
            <Link href="/example" className="btn-quiet mt-6">Read a full report on this crash</Link>
          </div>
          <ul className="space-y-4">
            {FINDINGS.map((f) => (
              <li key={f.claim} className="panel p-6">
                <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-1"><ClaimBadge status={f.status} /><ConfidenceMeter level={f.confidence} /></div>
                <h3 className="mt-3 text-xl font-medium">{f.claim}</h3>
                <ul className="mt-4 grid gap-4 border-t border-line pt-4 text-sm text-soft sm:grid-cols-2">
                  {f.quotes.map(([quote, site, url]) => <li key={quote}><q>{quote}</q><br /><a href={url} target="_blank" rel="noopener noreferrer" className="font-mono text-xs text-signal hover:underline">{site}</a></li>)}
                </ul>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section id="agents" className="bg-pine text-page">
        <div className="mx-auto max-w-6xl px-4 py-20 sm:px-6 sm:py-28">
          <h2 className="max-w-xl text-3xl sm:text-4xl">Six agents, then a person decides</h2>
          <ol className="mt-12 grid gap-x-12 sm:grid-cols-2 lg:grid-cols-3">
            {AGENTS.map(([name, text], i) => (
              <li key={name} className="border-t border-page/25 py-6">
                <span className="font-mono text-sm text-page/70">{i + 1}</span>
                <h3 className="mt-3 text-lg font-medium">{name}</h3><p className="mt-1 text-page/80">{text}</p>
              </li>
            ))}
          </ol>
          <p className="mt-6 max-w-2xl border-t border-page/25 pt-6 text-page/80">Then it stops and waits. A person reads the report and approves or rejects it. Nothing is published, and nobody is contacted.</p>
        </div>
      </section>

      <section className="mx-auto grid max-w-6xl gap-10 px-4 py-20 sm:px-6 sm:py-28 lg:grid-cols-[22rem_1fr] lg:gap-16">
        <div>
          <h2 className="text-3xl sm:text-4xl">Uncertainty stays visible</h2>
          <p className="mt-4 text-soft">Every claim gets one of these statuses. Fixed rules check each one, so a model cannot call something corroborated without the evidence on record.</p>
        </div>
        <dl className="divide-y divide-line border-y border-line">
          {STATUSES.map(([s, text]) => (
            <div key={s} className="grid gap-1 py-4 sm:grid-cols-[14rem_1fr]"><dt><ClaimBadge status={s} /></dt><dd className="text-soft">{text}</dd></div>
          ))}
        </dl>
      </section>

      <section>
        <div className="mx-auto max-w-2xl px-4 pt-10 text-center sm:px-6">
          <h2 className="text-3xl sm:text-4xl">Try it on a blast, a rumour and a copied story</h2>
          <p className="mt-4 text-soft">The demo is a fictional explosion in the invented town of Port Halden. The agents work through its controlled sources live, so results can differ slightly between runs.</p>
          <div className="mt-7"><DemoButton className="btn-primary" /></div>
        </div>
        <div className="relative isolate h-80 sm:h-[36rem] [mask-image:linear-gradient(transparent,black_25%)]"><Scene view="lighthouse" position="object-[72%_85%]" /></div>
      </section>
      <footer className="px-4 py-6 text-center text-sm text-muted">GOS-IP supports human judgement. It does not determine guilt or replace emergency services.</footer>
    </>
  );
}
