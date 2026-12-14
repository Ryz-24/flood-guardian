import { useState } from "react";
import { MapPin, Navigation, AlertTriangle } from "lucide-react";
import LiveMap from "../components/LiveMap";
import "./LiveMapPage.css";
import { useTranslation } from "react-i18next";

const trips = [
  { id: 1, name: "Amman to Petra", destination: "Petra", risk: "High", participants: 12, location: "Petra", position: [30.3285, 35.4444], },
  { id: 2, name: "Irbid to Ajloun", destination: "Ajloun", risk: "Safe", participants: 8, location: "Ajloun", position: [32.3333, 35.7528], },
  { id: 3, name: "Amman to Dead Sea", destination: "Dead Sea", risk: "Medium", participants: 15, location: "Dead Sea", position: [31.5, 35.5],        },
];

function LiveMapPage() {
  const { t } = useTranslation();
  const [filter, setFilter] = useState("All");
  const [selectedTrip, setSelectedTrip] = useState(trips[0]);
  const filteredTrips = filter === "All" ? trips : trips.filter((trip) => trip.risk === filter);

  return (
    <main className="live-map-page">
      <header className="live-map-header">
        <div>
          <h1>{t("liveMap")}</h1>
          <p>{t("monitorTrips")}</p>
        </div>
        <span className="live-status">
          <span /> {t("demoMonitoring")}</span>
      </header>

      <section className="map-summary">
        <div>
          <MapPin />
          <span>{t("activeTrips")}</span>
          <strong>{trips.length}</strong>
        </div>
        <div>
          <AlertTriangle />
          <span>{t("highRisk")}</span>
          <strong>{trips.filter((t) => t.risk === "High").length}</strong>
        </div>
        <div>
          <Navigation />
          <span>{t("participants")}</span>
          <strong>
            {trips.reduce((total, trip) => total + trip.participants, 0)}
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
            {["All", "High", "Medium", "Safe"].map((item) => (
               <button key={item} className={filter === item ? "selected" : ""} onClick={() => setFilter(item)} >
                 {t(`filters.${item.toLowerCase()}`)} </button>
             ))}
          </div>

          {filteredTrips.map((trip) => (
            <button key={trip.id} className={`trip-card ${selectedTrip?.id === trip.id ? "active" : ""}`} onClick={() => setSelectedTrip(trip)} >
              <div>
                <strong>{t(`routes.${trip.id}`)}</strong>
                <span>{trip.participants} {t("participants")}</span>
              </div>
              <span className={`risk-label ${t(`risk.${trip.risk.toLowerCase()}`)}`}>
                {trip.risk}
              </span>
            </button>
          ))}

          {selectedTrip && filteredTrips.some((t) => t.id === selectedTrip.id) && (
            <div className="selected-trip">
              <h3>{t("selectedTrip")}</h3>
              <p><strong>{t("route")}:</strong> {t(`routes.${selectedTrip.id}`)}</p>
              <p><strong>{t("destination")}:</strong> {t(`cities.${selectedTrip.destination}`)}</p>
              <p><strong>{t("participants")}:</strong> {selectedTrip.participants}</p>
              <p><strong>{t("riskLevel")}:</strong> {t(`risk.${selectedTrip.risk.toLowerCase()}`)}</p>
            </div>
          )}
        </aside>
      </section>
    </main>
  );
}

export default LiveMapPage;
