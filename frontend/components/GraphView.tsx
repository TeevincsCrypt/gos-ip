"use client";
import "@xyflow/react/dist/style.css";
import dagre from "@dagrejs/dagre";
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
  challenge: { color: toneColor.doubt }, context: { color: "#5d6f88", dash: "4 4", text: "context" },
};

const accent = (n: GraphNode) => n.kind === "claim" ? toneColor[claimStatus[n.data.status as ClaimStatus].tone]
  : n.kind === "missing" || n.kind === "challenge" ? toneColor.doubt : n.kind === "incident" ? "#e9ebee" : "#5d6f88";

function Card({ data, selected }: NodeProps<Node<{ node: GraphNode }>>) {
  const n = data.node;
  return (
    <div style={{ width: W, height: H, borderColor: selected ? "#e9ebee" : accent(n), borderStyle: n.kind === "missing" ? "dashed" : "solid" }} className="overflow-hidden rounded-sm border bg-panel px-3 py-2 text-left">
      <Handle type="target" position={Position.Left} className="!border-0 !bg-transparent" />
      <div className="text-xs" style={{ color: accent(n) }}>{n.kind === "claim" ? `${n.id}: ${claimStatus[n.data.status as ClaimStatus].label}` : n.kind === "source" ? `${n.id}: ${n.data.publisher}` : KIND[n.kind]}</div>
      <div className="mt-0.5 line-clamp-2 text-sm leading-snug text-paper">{n.label}</div>
      <Handle type="source" position={Position.Right} className="!border-0 !bg-transparent" />
    </div>
  );
}
const nodeTypes = { card: Card };

export function layout(g: EvidenceGraph): { nodes: Node[]; edges: Edge[] } {
  const d = new dagre.graphlib.Graph({ multigraph: true }).setGraph({ rankdir: "LR", ranksep: 110, nodesep: 22 }).setDefaultEdgeLabel(() => ({}));
  g.nodes.forEach((n) => d.setNode(n.id, { width: W, height: H }));
  g.edges.filter((e) => e.relation !== "duplicates").forEach((e) => d.setEdge(e.source, e.target, {}, e.id));
  dagre.layout(d);
  return {
    nodes: g.nodes.map((n) => { const p = d.node(n.id); return { id: n.id, type: "card", data: { node: n }, position: { x: p.x - W / 2, y: p.y - H / 2 }, ariaLabel: `${KIND[n.kind]}: ${n.label}` }; }),
    edges: g.edges.map((e) => { const s = EDGE[e.relation] ?? { color: "#3b4d69" }; return {
      id: e.id, source: e.source, target: e.target, label: s.text, style: { stroke: s.color, strokeWidth: 1.5, strokeDasharray: s.dash },
      labelStyle: { fill: s.color, fontSize: 11 }, labelBgStyle: { fill: "#0d1624" }, markerEnd: { type: MarkerType.ArrowClosed, color: s.color } }; }),
  };
}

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
        <div key={rel}><h3 className="font-medium" style={{ color: EDGE[rel].color === "#5d6f88" ? undefined : EDGE[rel].color }}>{words(rel)}</h3>
          <ul className="mt-1 space-y-2">{items.map((e) => { const other = e.source === node.id ? e.target : e.source; return (
            <li key={e.id} className="text-soft">{e.label}<br /><button className="text-left text-signal hover:underline" onClick={() => select(other)}>{graph.nodes.find((n) => n.id === other)?.label}</button></li>); })}</ul></div>); })}
      {list(d.missing).length > 0 && <div><h3 className="font-medium text-doubt">Still missing</h3><ul className="mt-1 list-disc space-y-1 pl-4 text-soft">{list(d.missing).map((m) => <li key={m}>{m}</li>)}</ul></div>}
      {list(d.factors).length > 0 && <div><h3 className="font-medium">How this was rated</h3><ul className="mt-1 list-disc space-y-1 pl-4 text-soft">{list(d.factors).map((m) => <li key={m}>{m}</li>)}</ul></div>}
      {facts.length > 0 && <dl className="space-y-1 border-t border-line pt-3">{facts.map(([k, v]) => <div key={k} className="flex gap-2"><dt className="shrink-0 text-muted">{k}</dt><dd className="text-soft">{v}</dd></div>)}</dl>}
    </div>
  );
}

export default function GraphView({ id, refreshKey }: { id: string; refreshKey: string }) {
  const { data, error } = useLoad<EvidenceGraph>(`/investigations/${id}/graph?v=${encodeURIComponent(refreshKey)}`);
  const [selected, setSelected] = useState<string | null>(null);
  const flow = useMemo(() => (data ? layout(data) : null), [data]);
  if (error) return <Notice tone="contra">{error}</Notice>;
  if (!data || !flow) return <Loading what="the evidence graph" />;
  if (data.nodes.length < 3) return <Notice>The graph fills in as the agents record claims and evidence.</Notice>;
  const node = data.nodes.find((n) => n.id === selected);
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_21rem]">
      <div className="panel h-[70vh] min-h-96 overflow-hidden">
        <ReactFlow nodes={flow.nodes.map((n) => ({ ...n, selected: n.id === selected }))} edges={flow.edges} nodeTypes={nodeTypes} className="dark" fitView minZoom={0.15}
          nodesDraggable={false} nodesConnectable={false} onNodeClick={(_, n) => setSelected(n.id)} onPaneClick={() => setSelected(null)}>
          <Background color="#22314a" gap={28} /><Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <aside className="panel max-h-[70vh] overflow-y-auto p-4" aria-live="polite">
        {node ? <Details node={node} graph={data} select={setSelected} /> : <p className="text-sm text-soft">Select a claim, source or objection to see the evidence behind it.</p>}
      </aside>
    </div>
  );
}
