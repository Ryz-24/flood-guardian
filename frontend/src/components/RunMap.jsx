// [wiring] New file: the map of one run. It draws the six GeoJSON layers the API sends in run.map
// (docs/contract.md, section 7): basin, other roads, fastest road, wadi crossings, exit, places.
import { useEffect, useMemo } from "react";
import { MapContainer, TileLayer, GeoJSON, useMap } from "react-leaflet";
import L from "leaflet";
import { useRunText } from "../pages/runTexts";

const STYLE = {
  basins: { color: "#38bdf8", weight: 1, fillColor: "#38bdf8", fillOpacity: 0.12 },
  alt_routes: { color: "#94a3b8", weight: 4, dashArray: "6 8", opacity: 0.8 },
  route: { color: "#60a5fa", weight: 5 },
  exits: { color: "#22c55e", weight: 3, dashArray: "4 6" },
};
const CROSSING_COLOURS = { bridge: "#22c55e", ford: "#ef4444", unknown: "#f59e0b" };
const PLACE_COLOURS = { destination: "#ef4444", group: "#a855f7" };   // group: last location sent while monitoring

const isEmpty = (layer) => !layer || (layer.type === "FeatureCollection" && layer.features.length === 0);

function circle(colour, radius = 7) {
  return (feature, latlng) =>
    L.circleMarker(latlng, { radius, color: "#0b1220", weight: 2, fillColor: colour, fillOpacity: 0.95 });
}

// Names come from OpenStreetMap: show them as plain text, never as web code.
const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function popup(text) {
  return (feature, layer) => {
    const content = text(feature.properties || {});
    if (content) layer.bindPopup(content);
  };
}

// Zoom the map to everything the run found, once the layers arrive.
function FitToLayers({ layers }) {
  const map = useMap();
  useEffect(() => {
    const shapes = layers.filter((l) => !isEmpty(l));
    if (!shapes.length) return;
    const bounds = L.geoJSON({ type: "FeatureCollection", features: shapes.flatMap((l) => (l.type === "Feature" ? [l] : l.features)) }).getBounds();
    if (bounds.isValid()) map.fitBounds(bounds, { padding: [30, 30], maxZoom: 13 });
  }, [layers, map]);
  return null;
}

function RunMap({ layers }) {
  const t = useRunText();
  // The page fetches the run every 2 s, so `layers` is a new object each time even when nothing
  // changed. Working from its text keeps the map still (no redraw, no re-zoom) until it really changes.
  const text = JSON.stringify(layers || {});
  const m = useMemo(() => JSON.parse(text), [text]);
  const key = text.length;   // react-leaflet draws GeoJSON once; a new key makes it redraw
  const all = useMemo(() => [m.basins, m.alt_routes, m.route, m.wadi_segments, m.exits, m.places], [m]);

  return (
    <div className="run-map">
      <MapContainer center={[31.2, 36.0]} zoom={7} minZoom={6} maxZoom={16} scrollWheelZoom className="run-map-canvas">
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {!isEmpty(m.basins) && (
          <GeoJSON key={`b${key}`} data={m.basins} style={STYLE.basins}
            onEachFeature={popup((p) => p.area_km2 && esc(`${t("legend_basin")}: ${p.area_km2} km²`))} />
        )}
        {!isEmpty(m.alt_routes) && (
          <GeoJSON key={`a${key}`} data={m.alt_routes} style={STYLE.alt_routes}
            onEachFeature={popup((p) => esc(`${p.id}: ${t("minutes", { n: p.duration_min })}, ${p.distance_km} km`))} />
        )}
        {!isEmpty(m.route) && (
          <GeoJSON key={`r${key}`} data={m.route} style={STYLE.route}
            onEachFeature={popup((p) => esc(`${p.id}: ${t("minutes", { n: p.duration_min })}, ${p.distance_km} km`))} />
        )}
        {!isEmpty(m.wadi_segments) && (
          <GeoJSON key={`w${key}`} data={m.wadi_segments}
            pointToLayer={(f, latlng) => circle(CROSSING_COLOURS[f.properties?.kind] || CROSSING_COLOURS.unknown, 6)(f, latlng)}
            onEachFeature={popup((p) => esc(`${p.name || ""} (${p.kind}) · ${p.route} · ${p.km_from_start} km`))} />
        )}
        {!isEmpty(m.exits) && (
          <GeoJSON key={`e${key}`} data={m.exits} style={STYLE.exits} pointToLayer={circle("#22c55e", 9)}
            onEachFeature={popup((p) => p.climb_m != null &&
              esc(`${t("legend_exit")}: +${p.climb_m} m, ${t("minutes", { n: p.walk_min })}`) +
              (String(p.maps_link || "").startsWith("https://")
                ? `<br><a href="${esc(p.maps_link)}" target="_blank" rel="noreferrer">Google Maps</a>` : ""))} />
        )}
        {!isEmpty(m.places) && (
          <GeoJSON key={`p${key}`} data={m.places}
            pointToLayer={(f, latlng) => circle(PLACE_COLOURS[f.properties?.role] || "#e2e8f0", 8)(f, latlng)}
            onEachFeature={popup((p) => esc(p.name))} />
        )}
        <FitToLayers layers={all} />
      </MapContainer>
      <ul className="run-map-legend">
        <li><span style={{ background: STYLE.route.color }} />{t("legend_route")}</li>
        <li><span style={{ background: STYLE.alt_routes.color }} />{t("legend_alt")}</li>
        <li><span className="dot" style={{ background: CROSSING_COLOURS.unknown }} />{t("legend_crossing")}</li>
        <li><span style={{ background: STYLE.basins.color }} />{t("legend_basin")}</li>
        <li><span className="dot" style={{ background: "#22c55e" }} />{t("legend_exit")}</li>
        <li><span className="dot" style={{ background: "#ef4444" }} />{t("legend_place")}</li>
        {m.places?.features?.some((f) => f.properties?.role === "group") && (
          <li><span className="dot" style={{ background: PLACE_COLOURS.group }} />{t("mon_groupHere")}</li>
        )}
      </ul>
    </div>
  );
}

export default RunMap;
