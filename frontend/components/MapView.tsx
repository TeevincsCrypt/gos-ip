"use client";
import "maplibre-gl/dist/maplibre-gl.css";
import * as maplibregl from "maplibre-gl";
import { useEffect, useRef } from "react";
import type { Place } from "@/lib/types";

/** Fictional demo places get a blank schematic, so they are never drawn onto real geography. */
export default function MapView({ points, synthetic }: { points: Place[]; synthetic: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const background = { id: "bg", type: "background" as const, paint: { "background-color": "#1a2940" } };
    const map = new maplibregl.Map({
      container: ref.current, cooperativeGestures: true, attributionControl: { compact: true },
      style: { version: 8, sources: synthetic ? {} : { osm: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: "© OpenStreetMap contributors" } },
        layers: synthetic ? [background] : [background, { id: "osm", type: "raster", source: "osm" }] },
    });
    const bounds = new maplibregl.LngLatBounds();
    for (const p of points) {
      const el = document.createElement("div");
      el.className = "flex flex-col items-center";
      const dot = document.createElement("span");
      dot.className = "size-3 rounded-full border-2 border-ink bg-doubt";
      const label = document.createElement("span");
      label.className = "mt-1 max-w-40 bg-ink px-1.5 py-0.5 text-center text-xs text-paper";
      label.textContent = p.name;
      el.append(dot, label);
      new maplibregl.Marker({ element: el, anchor: "top" }).setLngLat([p.longitude, p.latitude])
        .setPopup(new maplibregl.Popup({ offset: 12 }).setText(`${p.name}: ${p.status}`)).addTo(map);
      bounds.extend([p.longitude, p.latitude]);
    }
    map.fitBounds(bounds, { padding: 90, maxZoom: 14, animate: false });
    return () => map.remove();
  }, [points, synthetic]);
  return <div><div ref={ref} className="h-80 w-full rounded-sm border border-line" role="region" aria-label="Map of stated locations" />{synthetic && <p className="mt-1 text-sm text-muted">Schematic of fictional places, to scale.</p>}</div>;
}
