"use client";
import "maplibre-gl/dist/maplibre-gl.css";
import * as maplibregl from "maplibre-gl";
import { Biohazard, Bus, CircleDot, Construction, Flame, Siren, Users, Waves, Zap, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { toneColor, words, type Tone } from "@/lib/labels";
import { circle, cluster, isArea, PRECISION, type Pin } from "@/lib/geo";
import type { MapIncident, MapLocation } from "@/lib/types";
import { addAreas, areas, baseStyle } from "./MapView";

export const CATEGORY_ICON: Record<string, LucideIcon> = { explosion: Zap, fire: Flame, flood: Waves, civil_unrest: Users, transport: Bus, infrastructure: Construction, health: Biohazard, crime: Siren };
export const pinTone = (l: MapLocation, i: MapIncident): Tone => (l.last_version !== null ? "neutral" : l.conflicts ? "contra" : l.origin === "community" ? "doubt" : i.status === "completed" && !i.update_pending ? "support" : "doubt");

interface Drawn { el: HTMLElement; pins: Pin[]; key: string }

export default function IncidentMap({ pins, grouped, selected, onSelect }: { pins: Pin[]; grouped: boolean; selected: string | null; onSelect: (id: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<maplibregl.Map | null>(null);
  const [drawn, setDrawn] = useState<Drawn[]>([]);
  const [tilesFailed, setTilesFailed] = useState(false);
  const fitted = useRef(false);

  useEffect(() => {
    const m = new maplibregl.Map({ container: ref.current!, attributionControl: { compact: true }, style: baseStyle(), center: [10, 25], zoom: 1.2, maxZoom: 18 });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
    m.addControl(new maplibregl.ScaleControl({}), "bottom-left");
    m.on("error", (e) => { if ("sourceId" in e && e.sourceId === "osm") setTilesFailed(true); });
    m.on("load", () => { addAreas(m, areas([])); setMap(m); });
    return () => m.remove();
  }, []);

  useEffect(() => {
    if (!map) return;
    (map.getSource("areas") as maplibregl.GeoJSONSource).setData(areas(pins.filter((p) => isArea(p.location)).map((p) => ({ ...p.location, color: toneColor[pinTone(p.location, p.incident)] }))));
    if (!fitted.current && pins.length) {
      fitted.current = true; // later updates never move the map under the reader
      const b = new maplibregl.LngLatBounds();
      for (const p of pins) for (const c of isArea(p.location) ? circle(p.location, Math.min(p.location.radius_km, 40)) : [[p.location.longitude, p.location.latitude] as [number, number]]) b.extend(c);
      map.fitBounds(b, { padding: 70, maxZoom: 13, animate: false });
    }
    let markers: maplibregl.Marker[] = [];
    const draw = () => {
      markers.forEach((m) => m.remove());
      const groups = cluster(pins, (p) => map.project([p.longitude, p.latitude]), grouped ? 44 : 0);
      const next = groups.map((g) => ({ el: document.createElement("div"), pins: g, key: g.map((p) => p.location.id).join() }));
      markers = next.map((d) => new maplibregl.Marker({ element: d.el }).setLngLat([d.pins[0].location.longitude, d.pins[0].location.latitude]).addTo(map));
      setDrawn(next);
    };
    draw();
    map.on("zoomend", draw);
    return () => { map.off("zoomend", draw); markers.forEach((m) => m.remove()); };
  }, [map, pins, grouped]);

  useEffect(() => {
    const p = selected && pins.find((x) => x.incident.id === selected && x.location.is_primary);
    if (map && p && !map.getBounds().contains([p.location.longitude, p.location.latitude])) map.panTo([p.location.longitude, p.location.latitude], { animate: false });
    // Only a new selection moves the map; refreshed data does not.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, selected]);

  function open(d: Drawn) {
    if (d.pins.length === 1) return onSelect(d.pins[0].incident.id);
    const b = new maplibregl.LngLatBounds();
    d.pins.forEach((p) => b.extend([p.location.longitude, p.location.latitude]));
    if (map!.getZoom() >= 17 || b.getNorthEast().distanceTo(b.getSouthWest()) < 30) return onSelect(d.pins[0].incident.id); // same spot: zooming cannot separate them
    map!.fitBounds(b, { padding: 90, maxZoom: 17 });
  }

  return (
    <div className="relative h-full">
      <div ref={ref} className="h-full w-full" role="region" aria-label="Map of investigated incidents" />
      {drawn.map((d) => createPortal(<Marker drawn={d} selected={d.pins.some((p) => p.incident.id === selected)} onClick={() => open(d)} />, d.el, d.key))}
      {tilesFailed && <p role="status" className="absolute inset-x-4 top-4 mx-auto w-fit rounded-lg border border-line bg-card px-3 py-1.5 text-sm text-doubt">Some background map tiles could not be loaded. The marked places are still correct.</p>}
    </div>
  );
}

function Marker({ drawn: { pins }, selected, onClick }: { drawn: Drawn; selected: boolean; onClick: () => void }) {
  const [{ location: l, incident: i, role }] = pins;
  const Icon = CATEGORY_ICON[i.category] ?? CircleDot;
  if (pins.length > 1) {
    const incidents = new Set(pins.map((p) => p.incident.id)).size;
    return <button onClick={onClick} title={`${pins.length} places from ${incidents} ${incidents === 1 ? "investigation" : "investigations"}, grouped because they are close on screen`}
      className={`grid size-10 place-items-center rounded-full border-2 bg-text font-mono text-sm text-card ${selected ? "border-signal" : "border-card"}`}>{pins.length}<span className="sr-only"> places grouped here</span></button>;
  }
  const label = `${i.title}. ${l.original_text}. ${words(role)}. ${PRECISION[l.precision_level]}`;
  const main = role === "incidents" || role === "monitored";
  return (
    <button onClick={onClick} title={label} aria-label={label} style={{ backgroundColor: isArea(l) || !main ? "#fbf8f0" : toneColor[pinTone(l, i)], borderColor: toneColor[pinTone(l, i)], color: isArea(l) || !main ? toneColor[pinTone(l, i)] : "#fbf8f0" }}
      className={`grid place-items-center border-2 ${main ? "size-8 rounded-full" : "size-6 rounded-md"} ${isArea(l) || l.last_version !== null ? "border-dashed" : ""} ${i.monitoring && main ? "ring-2 ring-signal ring-offset-2" : ""} ${selected ? "outline-3 outline-offset-2 outline-text" : ""}`}>
      <Icon className={main ? "size-4" : "size-3"} aria-hidden />
    </button>
  );
}
