import { useEffect } from "react"; 
import { MapContainer, TileLayer, CircleMarker, Popup,useMap,} from "react-leaflet";
import "./LiveMap.css";
import { useTranslation } from "react-i18next";

const locations = [
  { name: "Amman", position: [31.9539, 35.9106], type: "Monitoring Station" },
  { name: "Irbid", position: [32.5556, 35.8500], type: "Monitoring Station" },
  { name: "Aqaba", position: [29.5321, 35.0063], type: "Monitoring Station" },
  { name: "Petra", position: [30.3285, 35.4444], type: "Monitoring Station" },
  { name: "Dead Sea", position: [31.5, 35.5], type: "Monitoring Station" },
  { name: "Zarqa", position: [32.0728, 36.0880], type: "Monitoring Station" },
];

function MapUpdater({ selectedTrip }) { 
  const map = useMap();
  useEffect(() => { 
    if (selectedTrip) { map.flyTo(selectedTrip.position, 10, { duration: 1.2 }); }
  }, [selectedTrip, map]); 

  return null;
} 

function LiveMap({ trips = [], selectedTrip = null, onSelectTrip = () => {},}) {
  const { t } = useTranslation();

  return (
    <div className="live-map-container">
      <MapContainer center={[31.2, 36.5]} zoom={7} minZoom={6} maxZoom={15} scrollWheelZoom={true} className="jordan-map" >
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' 
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/>
       
         <MapUpdater selectedTrip={selectedTrip} /> 

        {trips.map((trip) => { const color = trip.risk === "High" ? "#ef4444" : trip.risk === "Medium" ? "#f59e0b" : "#22c55e";

  return (
    <CircleMarker
      key={trip.id}
      center={trip.position}
      radius={selectedTrip?.id === trip.id ? 12 : 8}
      eventHandlers={{
        click: () => onSelectTrip(trip), // NEW
      }}
      pathOptions={{
        color: color,
        fillColor: color,
        fillOpacity: 0.9,
        weight: 2,
      }}
    >
     <Popup>
       <strong>{t(`routes.${trip.id}`)}</strong>
      <br />
       {t("riskLevel")}: {t(`risk.${trip.risk.toLowerCase()}`)}
      <br />
       {t("participants")}: {trip.participants}
     </Popup>
    </CircleMarker>
  );
})}
      </MapContainer>
    </div>
  );
}

export default LiveMap;
