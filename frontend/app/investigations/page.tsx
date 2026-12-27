"use client";
import { useState } from "react";
import { InvestigationTable } from "@/components/InvestigationTable";
import { Shell } from "@/components/Shell";
import { Loading, Notice } from "@/components/ui";
import type { Investigation } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";

export default function History() {
  const { data, error } = useLoad<Investigation[]>("/investigations");
  const [q, setQ] = useState("");
  const rows = data?.filter((r) => `${r.title} ${r.reported_location ?? ""}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <Shell>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className="text-3xl font-medium sm:text-4xl">Investigation history</h1>
        <input type="search" aria-label="Search by title or location" placeholder="Search by title or location" className="field max-w-xs" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <div className="mt-6">
        {error ? <Notice tone="contra">{error}</Notice> : !rows ? <Loading what="history" />
          : rows.length ? <InvestigationTable rows={rows} /> : <Notice>{data!.length ? "No investigation matches that search." : "No investigations yet."}</Notice>}
      </div>
    </Shell>
  );
}
