"use client";
import "maplibre-gl/dist/maplibre-gl.css";
import * as maplibregl from "maplibre-gl";
import { useEffect, useRef } from "react";
import { circle } from "@/lib/geo";
import type { Place } from "@/lib/types";

// The bundler cannot resolve the worker module, so it is copied to /public before each build.
maplibregl.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");

export function baseStyle(synthetic = false): maplibregl.StyleSpecification {
  const background = { id: "bg", type: "background" as const, paint: { "background-color": "#dfe3d6" } };
  return { version: 8, sources: synthetic ? {} : { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: "© OpenStreetMap contributors" } },
    layers: synthetic ? [background] : [background, { id: "osm", type: "raster", source: "osm", paint: { "raster-saturation": -0.45, "raster-opacity": 0.85 } }] };
}
export const areas = (rows: { latitude: number; longitude: number; radius_km: number; color: string }[]): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: rows.map((r) => (
  { type: "Feature", properties: { color: r.color }, geometry: { type: "Polygon", coordinates: [circle(r, r.radius_km)] } })) });
export function addAreas(map: maplibregl.Map, data: GeoJSON.FeatureCollection) {
  map.addSource("areas", { type: "geojson", data });
  map.addLayer({ id: "areas", type: "fill", source: "areas", paint: { "fill-color": ["get", "color"], "fill-opacity": 0.12 } });
  map.addLayer({ id: "areas-edge", type: "line", source: "areas", paint: { "line-color": ["get", "color"], "line-width": 1.5, "line-dasharray": [3, 2] } });
}

/** Fictional demo places get a blank schematic, so they are never drawn onto real geography. */
export default function MapView({ points, synthetic }: { points: Place[]; synthetic: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const rough = points.some((p) => p.level && p.level !== "EXACT_LOCATION");
  useEffect(() => {
    if (!ref.current) return;
    const map = new maplibregl.Map({ container: ref.current, cooperativeGestures: true, attributionControl: { compact: true }, style: baseStyle(synthetic) });
    const bounds = new maplibregl.LngLatBounds();
    const imprecise = points.filter((p) => p.radius_km && p.level !== "EXACT_LOCATION") as (Place & { radius_km: number })[];
    map.on("load", () => addAreas(map, areas(imprecise.map((p) => ({ ...p, color: "#a5382a" })))));
    for (const p of imprecise) for (const c of circle(p, Math.min(p.radius_km, 40))) bounds.extend(c);
    for (const [i, p] of points.entries()) {
      const above = i % 2 === 1; // alternate, so neighbouring labels do not cover each other
      const el = document.createElement("div");
      el.className = "flex flex-col items-center";
      const dot = document.createElement("span");
      dot.className = "size-3 rounded-full border-2 border-card bg-contra";
      const label = document.createElement("span");
      label.className = "my-1 max-w-40 rounded bg-text px-1.5 py-0.5 text-center text-xs text-card";
      label.textContent = p.name;
      el.append(...(above ? [label, dot] : [dot, label]));
      new maplibregl.Marker({ element: el, anchor: above ? "bottom" : "top" }).setLngLat([p.longitude, p.latitude])
        .setPopup(new maplibregl.Popup({ offset: 12 }).setText(`${p.name}: ${p.status}`)).addTo(map);
      bounds.extend([p.longitude, p.latitude]);
    }
    map.fitBounds(bounds, { padding: imprecise.length ? 40 : 90, maxZoom: 14, animate: false });
    return () => map.remove();
  }, [points, synthetic]);
  return <div><div ref={ref} className="h-80 w-full rounded-xl border border-line" role="region" aria-label="Map of stated locations" />
    {synthetic && <p className="mt-1 text-sm text-muted">Schematic of fictional places, to scale.</p>}{rough && <p className="mt-1 text-sm text-muted">Dashed circles mark places known only as a street, area or city.</p>}</div>;
}
