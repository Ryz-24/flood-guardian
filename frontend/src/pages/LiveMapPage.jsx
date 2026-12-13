import { useState } from "react";
import { MapPin, Navigation, AlertTriangle } from "lucide-react";
import LiveMap from "../components/LiveMap";
import "./LiveMapPage.css";

const trips = [
  { id: 1, name: "Amman to Petra", destination: "Petra", risk: "High", participants: 12, location: "Petra", position: [30.3285, 35.4444], },
  { id: 2, name: "Irbid to Ajloun", destination: "Ajloun", risk: "Safe", participants: 8, location: "Ajloun", position: [32.3333, 35.7528], },
  { id: 3, name: "Amman to Dead Sea", destination: "Dead Sea", risk: "Medium", participants: 15, location: "Dead Sea", position: [31.5, 35.5],        },
];

function LiveMapPage() {
  const [filter, setFilter] = useState("All");
  const [selectedTrip, setSelectedTrip] = useState(trips[0]);
  const filteredTrips = filter === "All" ? trips : trips.filter((trip) => trip.risk === filter);

  return (
    <main className="live-map-page">
      <header className="live-map-header">
        <div>
          <h1>Live Map</h1>
          <p>Monitor active trips and their current risk levels.</p>
        </div>
        <span className="live-status">
          <span /> Demo Monitoring
        </span>
      </header>

      <section className="map-summary">
        <div>
          <MapPin />
          <span>Active Trips</span>
          <strong>{trips.length}</strong>
        </div>
        <div>
          <AlertTriangle />
          <span>High Risk</span>
          <strong>{trips.filter((t) => t.risk === "High").length}</strong>
        </div>
        <div>
          <Navigation />
          <span>Participants</span>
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
          <h2>Active Trips</h2>

          <div className="trip-filters">
            {["All", "High", "Medium", "Safe"].map((item) => (
              <button key={item} className={filter === item ? "selected" : ""} onClick={() => setFilter(item)} >
                {item}
              </button>
            ))}
          </div>

          {filteredTrips.map((trip) => (
            <button key={trip.id} className={`trip-card ${selectedTrip?.id === trip.id ? "active" : ""}`} onClick={() => setSelectedTrip(trip)} >
              <div>
                <strong>{trip.name}</strong>
                <span>{trip.participants} participants</span>
              </div>
              <span className={`risk-label ${trip.risk.toLowerCase()}`}>
                {trip.risk}
              </span>
            </button>
          ))}

          {selectedTrip && filteredTrips.some((t) => t.id === selectedTrip.id) && (
            <div className="selected-trip">
              <h3>Selected Trip</h3>
              <p><strong>Route:</strong> {selectedTrip.name}</p>
              <p><strong>Destination:</strong> {selectedTrip.destination}</p>
              <p><strong>Participants:</strong> {selectedTrip.participants}</p>
              <p><strong>Risk:</strong> {selectedTrip.risk}</p>
            </div>
          )}
        </aside>
      </section>
    </main>
  );
}

export default LiveMapPage;
