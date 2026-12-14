import { useState } from "react";
import { MapPin, Navigation, AlertTriangle } from "lucide-react";
import LiveMap from "../components/LiveMap";
import "./LiveMapPage.css";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom"; // [wiring] added
import { useOverview, mapTrips } from "../useLiveData"; // [wiring] added: real trips from /api/overview
import { useRunText } from "./runTexts"; // [wiring] added
import { LEVEL_COLOURS } from "../api"; // [wiring] added

// [wiring] removed: the three example trips. The page now shows the real trips the agent checked.

function LiveMapPage() {
  const { t } = useTranslation();
  const w = useRunText(); // [wiring] added
  const { data, error } = useOverview(); // [wiring] added
  const trips = mapTrips(data?.trips); // [wiring] added: real trips with a known position
  const counts = data?.counts; // [wiring] added
  const [filter, setFilter] = useState("All");
  const [chosen, setSelectedTrip] = useState(null); // [wiring] changed: nothing chosen until the trips arrive
  const selectedTrip = trips.find((trip) => trip.id === chosen?.id) ?? trips[0] ?? null; // [wiring] added
  const filteredTrips = filter === "All" ? trips : trips.filter((trip) => trip.level === filter); // [wiring] changed: filter by level 0-3

  return (
    <main className="live-map-page">
      <header className="live-map-header">
        <div>
          <h1>{t("liveMap")}</h1>
          <p>{t("monitorTrips")}</p>
        </div>
        <span className="live-status">
          <span /> {error ? w("live_unavailable") : w("live_data")}</span> {/* [wiring] changed: real data, not a demo */}
      </header>

      <section className="map-summary">
        <div>
          <MapPin />
          <span>{t("activeTrips")}</span>
          <strong>{counts?.active_trips ?? "…"}</strong> {/* [wiring] changed: real count */}
        </div>
        <div>
          <AlertTriangle />
          <span>{t("highRisk")}</span>
          <strong>{counts?.high_risk_trips ?? "…"}</strong> {/* [wiring] changed: trips at level 3 */}
        </div>
        <div>
          <Navigation />
          <span>{t("participants")}</span>
          <strong>
            {counts?.participants ?? "…"} {/* [wiring] changed: real number of people */}
          </strong>
        </div>
      </section>

      <section className="live-map-layout">
        <div className="live-map-container">
          <LiveMap trips={trips} selectedTrip={selectedTrip} onSelectTrip={setSelectedTrip} />
        </div>

        <aside className="trip-panel">
          <h2>{t("activeTrips")}</h2>

          <div className="trip-filters">
            {["All", 3, 2, 1, 0].map((item) => ( /* [wiring] changed: levels 0-3 instead of High/Medium/Safe */
               <button key={item} className={filter === item ? "selected" : ""} onClick={() => setFilter(item)} >
                 {item === "All" ? w("live_all") : w(`level_${item}`)} </button>
             ))}
            {!trips.length && <p style={{ color: "#8493a9" }}>{w("live_noTrips")}</p>} {/* [wiring] added */}
          </div>

          {filteredTrips.map((trip) => (
            <button key={trip.id} className={`trip-card ${selectedTrip?.id === trip.id ? "active" : ""}`} onClick={() => setSelectedTrip(trip)} >
              <div>
                <strong>{trip.name}</strong> {/* [wiring] changed: real name */}
                <span>{trip.participants} {t("participants")}</span>
              </div>
              <span className="risk-label" style={{ background: LEVEL_COLOURS[trip.level ?? 0], color: "#fff" }}> {/* [wiring] changed */}
                {trip.level != null ? w(`level_${trip.level}`) : "—"}
              </span>
            </button>
          ))}

          {selectedTrip && filteredTrips.some((t) => t.id === selectedTrip.id) && (
            <div className="selected-trip">
              <h3>{t("selectedTrip")}</h3>
              {/* [wiring] changed: the real trip's details, and a link to its run page */}
              <p><strong>{t("route")}:</strong> {selectedTrip.name}</p>
              <p><strong>{t("destination")}:</strong> {selectedTrip.destination}</p>
              <p><strong>{t("participants")}:</strong> {selectedTrip.participants}</p>
              <p><strong>{t("riskLevel")}:</strong> {selectedTrip.level != null ? w(`level_${selectedTrip.level}`) : "—"}</p>
              <p><strong>{w("live_status")}:</strong> {w(`status_${selectedTrip.status}`)}</p>
              <p><strong>{w("live_departure")}:</strong> {selectedTrip.departure?.replace("T", " ").slice(0, 16)}</p>
              <Link to={`/runs/${selectedTrip.id}`}>{w("live_openRun")}</Link>
            </div>
          )}
        </aside>
      </section>
    </main>
  );
}

export default LiveMapPage;
