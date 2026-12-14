// [wiring] New file: the small map on the trip form where the leader pins the exact spot of the trip.
// A wadi name is a long line on the map, so a name alone can land kilometres from where the group
// will really be; a pinned spot is where the rain, wadi and high-ground checks are made.
// Two backgrounds: the normal map, and a terrain map (OpenTopoMap) where wadis and slopes show clearly.
import { useEffect } from "react";
import { MapContainer, TileLayer, CircleMarker, LayersControl, useMap, useMapEvents } from "react-leaflet";
import "./PlacePicker.css";

function ClickToPin({ onPick }) {
  useMapEvents({ click: (e) => onPick([Number(e.latlng.lat.toFixed(5)), Number(e.latlng.lng.toFixed(5))]) });
  return null;
}

// Move the map when the form asks (after "show on the map").
function FlyTo({ point }) {
  const map = useMap();
  useEffect(() => {
    if (point) map.flyTo(point, 13, { duration: 0.8 });
  }, [point, map]);
  return null;
}

function PlacePicker({ value, onPick, focus, terrainLabel, mapLabel }) {
  return (
    <MapContainer center={[31.3, 35.9]} zoom={7} minZoom={6} maxZoom={17} scrollWheelZoom className="place-picker">
      <LayersControl position="topright">
        <LayersControl.BaseLayer checked name={mapLabel}>
          <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        </LayersControl.BaseLayer>
        <LayersControl.BaseLayer name={terrainLabel}>
          <TileLayer maxZoom={17}
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>, SRTM | &copy; <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA)'
            url="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png" />
        </LayersControl.BaseLayer>
      </LayersControl>
      {value && (
        <CircleMarker center={value} radius={9}
          pathOptions={{ color: "#0b1220", weight: 2, fillColor: "#ef4444", fillOpacity: 0.95 }} />
      )}
      <ClickToPin onPick={onPick} />
      <FlyTo point={focus} />
    </MapContainer>
  );
}

export default PlacePicker;
