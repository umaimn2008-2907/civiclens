import React, { useEffect, useRef } from "react";
import L from "leaflet";
import { Complaint, RoadRegion } from "../types";

interface CivicMapProps {
  complaints: Complaint[];
  roadRegions?: RoadRegion[];
  onSelectComplaint?: (c: Complaint) => void;
  heightClass?: string;
}

const PRIORITY_COLORS: Record<string, string> = {
  Critical: "#dc2626",
  High: "#f59e0b",
  Medium: "#475569",
  Normal: "#64748b",
};

export const CivicMap: React.FC<CivicMapProps> = ({
  complaints,
  roadRegions = [],
  onSelectComplaint,
  heightClass = "h-96",
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const center: [number, number] = complaints.length
      ? [complaints[0].latitude, complaints[0].longitude]
      : [13.0635, 80.258];

    const map = L.map(containerRef.current).setView(center, 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);

    mapRef.current = map;
    layerGroupRef.current = L.layerGroup().addTo(map);

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const lg = layerGroupRef.current;
    if (!map || !lg) return;
    lg.clearLayers();

    // Road region circles
    roadRegions.forEach((reg) => {
      L.circle([reg.center_lat, reg.center_lng], {
        radius: reg.radius_m,
        color: "#334155",
        weight: 1,
        dashArray: "4 4",
        fillColor: "#94a3b8",
        fillOpacity: 0.08,
      })
        .bindTooltip(`${reg.name} (${reg.road_class} · R=${reg.importance_score})`)
        .addTo(lg);
    });

    const bounds: [number, number][] = [];
    complaints.forEach((c) => {
      bounds.push([c.latitude, c.longitude]);
      const color = c.emergency_override ? "#dc2626" : PRIORITY_COLORS[c.severity] || "#475569";

      // 50-metre duplicate clustering radius indicator
      L.circle([c.latitude, c.longitude], {
        radius: 50,
        color,
        weight: 1,
        fillColor: color,
        fillOpacity: 0.12,
      }).addTo(lg);

      const iconHtml = `
        <div style="
          background:${color};
          color:#ffffff;
          border:2px solid #ffffff;
          border-radius:9999px;
          width:30px;
          height:30px;
          display:flex;
          align-items:center;
          justify-content:center;
          font-weight:700;
          font-size:11px;
          box-shadow:0 2px 6px rgba(0,0,0,0.35);
        ">
          ${c.report_count > 1 ? `×${c.report_count}` : c.category[0]}
        </div>
      `;
      const marker = L.marker([c.latitude, c.longitude], {
        icon: L.divIcon({
          className: "",
          html: iconHtml,
          iconSize: [30, 30],
          iconAnchor: [15, 15],
        }),
      });

      marker.bindPopup(`
        <div style="min-width:200px;font-family:sans-serif">
          <div style="font-weight:700;color:#0f172a">${c.reference_code}</div>
          <div style="font-size:12px;color:#475569">${c.category} · ${c.status}</div>
          <div style="font-size:12px;margin-top:4px">Priority: <b>${c.priority_score}</b> (${c.severity})</div>
          <div style="font-size:12px">Citizens Reported: <b>${c.report_count}</b></div>
          <div style="font-size:11px;color:#64748b;margin-top:2px">${c.road_class}</div>
        </div>
      `);

      marker.on("click", () => {
        if (onSelectComplaint) onSelectComplaint(c);
      });
      marker.addTo(lg);
    });

    if (bounds.length > 0) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 15 });
    }
  }, [complaints, roadRegions, onSelectComplaint]);

  return (
    <div className="rounded-xl overflow-hidden border border-slate-300 bg-slate-200 relative">
      <div ref={containerRef} className={`w-full ${heightClass} z-0`} />
      <div className="bg-white border-t border-slate-200 px-3 py-2 flex flex-wrap items-center gap-4 text-xs text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-red-600" /> Critical / Emergency
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-amber-500" /> High Priority
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-slate-600" /> Medium / Normal
        </span>
        <span className="text-slate-500">· Dashed rings = Road regions · Inner rings = 50m duplicate zone</span>
      </div>
    </div>
  );
};
