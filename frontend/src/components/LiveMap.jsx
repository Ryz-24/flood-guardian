
import { MapContainer, TileLayer, CircleMarker, Popup,} from "react-leaflet";
import "./LiveMap.css";

const locations = [
  { name: "Amman", position: [31.9539, 35.9106], type: "Monitoring Station" },
  { name: "Irbid", position: [32.5556, 35.8500], type: "Monitoring Station" },
  { name: "Aqaba", position: [29.5321, 35.0063], type: "Monitoring Station" },
  { name: "Petra", position: [30.3285, 35.4444], type: "Monitoring Station" },
  { name: "Dead Sea", position: [31.5, 35.5], type: "Monitoring Station" },
  { name: "Zarqa", position: [32.0728, 36.0880], type: "Monitoring Station" },
];

function LiveMap() {
  return (
    <div className="live-map-container">
      <MapContainer center={[31.2, 36.5]} zoom={7} minZoom={6} maxZoom={15} scrollWheelZoom={true} className="jordan-map" >
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' 
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/>

        {locations.map((location) => (
          <CircleMarker key={location.name} center={location.position} radius={7} 
          pathOptions={{ color: "#60a5fa", fillColor: "#2563eb", fillOpacity: 1, weight: 2, }}>
            <Popup>
              <strong>{location.name}</strong>
              <br />
              {location.type}
            </Popup>
          </CircleMarker>
        ))}
      </MapContainer>
    </div>
  );
}

export default LiveMap;
