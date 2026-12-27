import Link from "next/link";
import { confidenceLabel, when, words } from "@/lib/labels";
import type { Investigation } from "@/lib/types";
import { RunBadge } from "./ui";

export function InvestigationTable({ rows }: { rows: Investigation[] }) {
  return (
    <div className="panel overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="border-b border-line text-muted">
          <tr>{["Incident", "Status", "Confidence", "Submitted"].map((h) => <th key={h} className="px-4 py-2.5 font-normal">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => (
            <tr key={r.id} className="hover:bg-raised">
              <td className="px-4 py-3">
                <Link href={`/investigations/${r.id}`} className="font-medium hover:underline">{r.title}</Link>
                <div className="text-muted">{words(r.category)}{r.reported_location ? `, ${r.reported_location}` : ""}{r.data_mode === "synthetic_demo" ? " (synthetic demo)" : ""}</div>
              </td>
              <td className="px-4 py-3"><RunBadge status={r.status} updated={r.update_pending} />
                {r.monitoring && <div className="text-muted">{r.monitoring === "active" ? "Monitored" : "Monitoring paused"}</div>}</td>
              <td className="px-4 py-3 text-soft">{r.overall_confidence ? confidenceLabel[r.overall_confidence] : "Not assessed"}</td>
              <td className="whitespace-nowrap px-4 py-3 text-muted">{when(r.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
