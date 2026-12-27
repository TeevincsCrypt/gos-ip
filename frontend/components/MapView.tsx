"use client";
import "maplibre-gl/dist/maplibre-gl.css";
import * as maplibregl from "maplibre-gl";
import { useEffect, useRef } from "react";
import type { Place } from "@/lib/types";

// The bundler cannot resolve the worker module, so it is copied to /public before each build.
maplibregl.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");

/** Fictional demo places get a blank schematic, so they are never drawn onto real geography. */
export default function MapView({ points, synthetic }: { points: Place[]; synthetic: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const background = { id: "bg", type: "background" as const, paint: { "background-color": "#dfe3d6" } };
    const map = new maplibregl.Map({
      container: ref.current, cooperativeGestures: true, attributionControl: { compact: true },
      style: { version: 8, sources: synthetic ? {} : { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: "© OpenStreetMap contributors" } },
        layers: synthetic ? [background] : [background, { id: "osm", type: "raster", source: "osm" }] },
    });
    const bounds = new maplibregl.LngLatBounds();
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
    map.fitBounds(bounds, { padding: 90, maxZoom: 14, animate: false });
    return () => map.remove();
  }, [points, synthetic]);
  return <div><div ref={ref} className="h-80 w-full rounded-xl border border-line" role="region" aria-label="Map of stated locations" />{synthetic && <p className="mt-1 text-sm text-muted">Schematic of fictional places, to scale.</p>}</div>;
}
