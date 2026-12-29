"use client";
import "@xyflow/react/dist/style.css";
import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useMemo, useState } from "react";
import { claimStatus, confidenceLabel, safeUrl, toneColor, when, words } from "@/lib/labels";
import type { ClaimStatus, Confidence, EvidenceGraph, GraphNode } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";
import { ClaimBadge, ConfidenceMeter, Loading, Notice } from "./ui";

const W = 220, H = 84;
const KIND: Record<GraphNode["kind"], string> = { incident: "Incident", report: "Submitted report", claim: "Claim", source: "Source", media: "Upload", missing: "Missing evidence", challenge: "Reviewer objection", place: "Stated place" };
const EDGE: Record<string, { color: string; dash?: string; text?: string }> = {
  supports: { color: toneColor.support, text: "supports" }, contradicts: { color: toneColor.contra, text: "contradicts" },
  duplicates: { color: toneColor.doubt, dash: "4 4", text: "copy of" }, missing: { color: toneColor.doubt, dash: "2 5" },
  challenge: { color: toneColor.doubt }, context: { color: "#7d8574", dash: "4 4", text: "context" },
};

const accent = (n: GraphNode) => n.kind === "claim" ? toneColor[claimStatus[n.data.status as ClaimStatus].tone]
  : n.kind === "missing" || n.kind === "challenge" ? toneColor.doubt : n.kind === "incident" ? "#1c2a1d" : "#7d8574";

function Card({ data, selected }: NodeProps<Node<{ node: GraphNode }>>) {
  const n = data.node;
  return (
    <div style={{ width: W, height: H, borderColor: selected ? "#1c2a1d" : accent(n), borderStyle: n.kind === "missing" ? "dashed" : "solid" }} className="overflow-hidden rounded-sm border bg-card px-3 py-2 text-left">
      <Handle type="target" position={Position.Left} className="!border-0 !bg-transparent" />
      <div className="text-xs" style={{ color: accent(n) }}>{n.kind === "claim" ? `${n.id}: ${claimStatus[n.data.status as ClaimStatus].label}` : n.kind === "source" ? `${n.id}: ${n.data.publisher}` : KIND[n.kind]}</div>
      <div className="mt-0.5 line-clamp-2 text-sm leading-snug text-text">{n.label}</div>
      <Handle type="source" position={Position.Right} className="!border-0 !bg-transparent" />
      <Handle type="source" id="side" position={Position.Right} className="!border-0 !bg-transparent" />
    </div>
  );
}
const nodeTypes = { card: Card };

const COLUMN: Record<GraphNode["kind"], number> = { report: 0, incident: 0, challenge: 0, place: 0, claim: 1, source: 2, media: 2, missing: 2 };
const LEFT_ORDER = ["report", "incident", "challenge", "place"];

/** Three columns: what bears on the claims, the claims, and the evidence. Rows follow their neighbours to limit crossings. */
export function layout(g: EvidenceGraph): { nodes: Node[]; edges: Edge[] } {
  const kind = new Map(g.nodes.map((n) => [n.id, n.kind]));
  const claims = g.nodes.filter((n) => n.kind === "claim");
  const row = new Map(claims.map((n, i) => [n.id, i]));
  const pull = (n: GraphNode) => {
    const near = g.edges.flatMap((e) => (e.source === n.id ? [e.target] : e.target === n.id ? [e.source] : [])).map((x) => row.get(x)).filter((x) => x !== undefined);
    return near.length ? near.reduce((a, b) => a + b, 0) / near.length : claims.length;
  };
  const left = g.nodes.filter((n) => COLUMN[n.kind] === 0).sort((a, b) => LEFT_ORDER.indexOf(a.kind) - LEFT_ORDER.indexOf(b.kind) || pull(a) - pull(b));
  const right = g.nodes.filter((n) => COLUMN[n.kind] === 2).sort((a, b) => pull(a) - pull(b));
  const columns = [left, claims, right];
  const height = Math.max(...columns.map((c) => c.length)) * (H + 20);
  return {
    nodes: columns.flatMap((c, x) => c.map((n, i) => ({ id: n.id, type: "card", data: { node: n }, ariaLabel: `${KIND[n.kind]}: ${n.label}`,
      position: { x: x * (W + 170), y: (height / c.length) * (i + 0.5) - H / 2 } }))),
    edges: g.edges.map((e) => {
      const s = EDGE[e.relation] ?? { color: "#b3ad99" };
      // Objections and places sit left of the claim they bear on.
      const flip = COLUMN[kind.get(e.target)!] < COLUMN[kind.get(e.source)!];
      return { id: e.id, source: flip ? e.target : e.source, target: flip ? e.source : e.target, data: { text: s.text },
        style: { stroke: s.color, strokeWidth: 1.5, strokeDasharray: s.dash }, labelStyle: { fill: s.color, fontSize: 12 }, labelBgStyle: { fill: "#fbf8f0" },
        ...(COLUMN[kind.get(e.target)!] === COLUMN[kind.get(e.source)!] ? { sourceHandle: "side", type: "smoothstep" } : {}),
        markerEnd: { type: MarkerType.ArrowClosed, color: s.color } };
    }),
  };
}

/** With a selection, connected records stay bright and only their edges are labelled. */
export function focus(flow: { nodes: Node[]; edges: Edge[] }, selected: string | null) {
  if (!selected) return flow;
  const near = new Set([selected, ...flow.edges.filter((e) => e.source === selected || e.target === selected).flatMap((e) => [e.source, e.target])]);
  return {
    nodes: flow.nodes.map((n) => ({ ...n, selected: n.id === selected, style: { opacity: near.has(n.id) ? 1 : 0.3 } })),
    edges: flow.edges.map((e) => { const on = e.source === selected || e.target === selected;
      return { ...e, label: on ? (e.data?.text as string | undefined) : undefined, style: { ...e.style, opacity: on ? 1 : 0.1 } }; }),
  };
}

const LEGEND = [["Supports", toneColor.support], ["Contradicts", toneColor.contra], ["Objection, copy or missing evidence", toneColor.doubt]];

const str = (v: unknown) => (typeof v === "string" && v ? v : null);
const list = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && !!x) : []);

function Details({ node, graph, select }: { node: GraphNode; graph: EvidenceGraph; select: (id: string) => void }) {
  const d = node.data;
  const url = safeUrl(d.url);
  const links = graph.edges.filter((e) => (e.source === node.id || e.target === node.id) && ["supports", "contradicts", "context"].includes(e.relation));
  const facts = ([["Publisher", d.publisher], ["Type", d.source_type], ["Published", d.published_at], ["Retrieved", str(d.retrieved_at) && when(d.retrieved_at as string)],
    ["Status", d.detail], ["Precision", d.precision], ["Provenance", d.provenance], ["Found by", d.agent]] as [string, unknown][]).filter((f): f is [string, string] => !!str(f[1]));
  return (
    <div className="space-y-4 text-sm">
      <div><p className="text-muted">{KIND[node.kind]}</p><h2 className="mt-1 text-base font-medium">{node.label}</h2></div>
      {node.kind === "claim" && <div className="space-y-1"><ClaimBadge status={d.status as ClaimStatus} /><br /><ConfidenceMeter level={d.confidence as Confidence} /></div>}
      {node.kind === "incident" && str(d.confidence) && <p className="text-soft">Overall confidence: {confidenceLabel[d.confidence as Confidence]}</p>}
      {[d.explanation, d.reasoning, d.recommendation, d.text, d.description, d.content].map(str).filter(Boolean).map((t, i) => <p key={i} className="whitespace-pre-wrap text-soft">{t}</p>)}
      {str(d.dependency) && <p className="text-doubt">{str(d.dependency)}. Counted once with that source.</p>}
      {node.kind === "source" && d.page_retrieved === false && <p className="text-doubt">Only the search excerpt was available.</p>}
      {url && <a href={url} target="_blank" rel="noopener noreferrer" className="btn-quiet">Open source</a>}
      {(["supports", "contradicts", "context"] as const).map((rel) => { const items = links.filter((e) => e.relation === rel); return items.length > 0 && (
        <div key={rel}><h3 className="font-medium" style={{ color: EDGE[rel].color === "#7d8574" ? undefined : EDGE[rel].color }}>{words(rel)}</h3>
          <ul className="mt-1 space-y-2">{items.map((e) => { const other = e.source === node.id ? e.target : e.source; return (
            <li key={e.id} className="text-soft">{e.label}<br /><button className="text-left text-signal hover:underline" onClick={() => select(other)}>{graph.nodes.find((n) => n.id === other)?.label}</button></li>); })}</ul></div>); })}
      {list(d.missing).length > 0 && <div><h3 className="font-medium text-doubt">Still missing</h3><ul className="mt-1 list-disc space-y-1 pl-4 text-soft">{list(d.missing).map((m) => <li key={m}>{m}</li>)}</ul></div>}
      {list(d.factors).length > 0 && <div><h3 className="font-medium">How this was rated</h3><ul className="mt-1 list-disc space-y-1 pl-4 text-soft">{list(d.factors).map((m) => <li key={m}>{m}</li>)}</ul></div>}
      {facts.length > 0 && <dl className="space-y-1 border-t border-line pt-3">{facts.map(([k, v]) => <div key={k} className="flex gap-2"><dt className="shrink-0 text-muted">{k}</dt><dd className="text-soft">{v}</dd></div>)}</dl>}
    </div>
  );
}

export default function GraphView({ id, root = `/investigations/${id}`, refreshKey }: { id: string; root?: string; refreshKey: string }) {
  const { data, error } = useLoad<EvidenceGraph>(`${root}/graph?v=${encodeURIComponent(refreshKey)}`);
  const [selected, setSelected] = useState<string | null>(null);
  const flow = useMemo(() => (data ? layout(data) : null), [data]);
  const shown = useMemo(() => (flow ? focus(flow, selected) : null), [flow, selected]);
  if (error) return <Notice tone="contra">{error}</Notice>;
  if (!data || !flow) return <Loading what="the evidence graph" />;
  if (data.nodes.length < 3) return <Notice>The graph fills in as the agents record claims and evidence.</Notice>;
  const node = data.nodes.find((n) => n.id === selected);
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_21rem]">
      <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-soft lg:col-span-2">
        {LEGEND.map(([label, color]) => <li key={label} className="flex items-center gap-2"><span className="h-0.5 w-5" style={{ background: color }} aria-hidden />{label}</li>)}
      </ul>
      <div className="panel h-[70vh] min-h-96 overflow-hidden">
        <ReactFlow nodes={shown!.nodes} edges={shown!.edges} nodeTypes={nodeTypes} fitView minZoom={0.15}
          nodesDraggable={false} nodesConnectable={false} onNodeClick={(_, n) => setSelected(n.id)} onPaneClick={() => setSelected(null)}>
          <Background color="#d8d0bc" gap={28} /><Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <aside className="panel max-h-[70vh] overflow-y-auto p-4" aria-live="polite">
        {node ? <Details node={node} graph={data} select={setSelected} /> : <p className="text-sm text-soft">Select a claim, source or objection to see the evidence behind it.</p>}
      </aside>
    </div>
  );
}
