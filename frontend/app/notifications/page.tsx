"use client";
import Link from "next/link";
import { useState } from "react";
import { Shell } from "@/components/Shell";
import { Loading, Notice } from "@/components/ui";
import { message, post } from "@/lib/api";
import { safeUrl, when, words } from "@/lib/labels";
import type { Notification } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";

export default function NotificationsPage() {
  const { data, error, reload } = useLoad<{ items: Notification[]; unread: number }>("/notifications", () => 30_000);
  const [failed, setFailed] = useState<string | null>(null);
  async function read(ids?: string[]) { setFailed(null); try { await post("/notifications/read", { ids: ids ?? null }); reload(); } catch (e) { setFailed(message(e)); } }
  const target = (n: Notification) => n.kind === "nearby_report" ? "/map" : n.kind === "community_report" ? `/investigations/${n.investigation_id}?view=community` : `/investigations/${n.investigation_id}?view=${n.version ? "history" : "watch"}`;
  return (
    <Shell>
      <div className="flex flex-wrap items-end justify-between gap-4"><h1 className="text-3xl font-medium sm:text-4xl">Notifications</h1>{data && data.unread > 0 && <button className="btn-quiet" onClick={() => read()}>Mark all as read</button>}</div>
      <div className="mt-6 space-y-3">
        {(error ?? failed) && <Notice tone="contra">{error ?? failed}</Notice>}
        {!data ? !error && <Loading what="notifications" /> : !data.items.length ? <Notice>No notifications yet. Watchtower writes here when something important changes, or when its checks keep failing. Community evidence is announced here too. Notifications are shown only in GOS-IP, not by email.</Notice> : (
          <ul className="divide-y divide-line border-y border-line">{data.items.map((n) => (
            <li key={n.id} className="flex gap-3 py-4 [overflow-wrap:anywhere]">
              <span className={`mt-2 size-2 shrink-0 rounded-full ${n.read_at ? "bg-transparent" : "bg-contra"}`}>{!n.read_at && <span className="sr-only">Unread</span>}</span>
              <div className="min-w-0"><p className="nav text-signal">{words(n.kind)}</p>
                <Link href={target(n)} onClick={() => { if (!n.read_at) read([n.id]); }} className="font-medium hover:underline">{n.investigation_title ?? n.title}</Link>
                <p className="text-sm text-soft">{n.body}</p>
                <p className="mt-1 text-sm text-muted">{when(n.created_at)}{n.sources?.map((s) => <span key={s.key}>{", "}<a className="underline hover:text-text" href={safeUrl(s.url)} target="_blank" rel="noopener noreferrer">{s.title}</a></span>)}</p></div>
            </li>))}</ul>)}
      </div>
    </Shell>
  );
}
