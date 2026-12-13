
import { useState } from "react";
import { CloudRain, Cloud, Sun, Wind, Droplets, Thermometer, MapPin, AlertTriangle } from "lucide-react";
import "./WeatherPage.css";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { Gauge } from "lucide-react"; 

function WeatherPage() {
  const [city, setCity] = useState("Amman");
  const rainfallData = [
  { day: "Mon", rainfall: 5 },
  { day: "Tue", rainfall: 12 },
  { day: "Wed", rainfall: 28 },
  { day: "Thu", rainfall: 18 },
  { day: "Fri", rainfall: 35 },
  { day: "Sat", rainfall: 10 },
  { day: "Sun", rainfall: 22 },
];

  return (
    <main className="weather-page">
      <header className="weather-header">
        <div>
          <h1>Weather Monitoring</h1>
          <p>Monitor weather conditions and potential flood risks.</p>
        </div>

        <select value={city} onChange={(e) => setCity(e.target.value)}>
          <option>Amman</option>
          <option>Zarqa</option>
          <option>Irbid</option>
          <option>Aqaba</option>
          <option>Petra</option>
        </select>
      </header>

      <section className="weather-overview">
        <div className="current-weather">
          <div>
            <p><MapPin size={15} /> {city}, Jordan</p>
            <h2>24°C</h2>
            <span>Partly Cloudy</span>
          </div>
          <Cloud size={65} />
        </div>

        <div className="weather-stat">
          <Thermometer />
          <span>Feels Like</span>
          <strong>26°C</strong>
        </div>

        <div className="weather-stat">
          <Droplets />
          <span>Humidity</span>
          <strong>65%</strong>
        </div>

        <div className="weather-stat">
          <Wind />
          <span>Wind Speed</span>
          <strong>18 km/h</strong>
        </div>
      </section>

      <section className="weather-content">
        <div className="weather-panel">
          <h3>Weather Forecast</h3>
          <div className="forecast-list">
            {[
              ["Today", "Partly Cloudy", "24°C"],
              ["Tomorrow", "Rainy", "19°C"],
              ["Wednesday", "Cloudy", "21°C"],
              ["Thursday", "Sunny", "27°C"],
            ].map(([day, condition, temp]) => (
              <div className="forecast-item" key={day}>
                <span>{day}</span>
                <CloudRain size={22} />
                <span>{condition}</span>
                <strong>{temp}</strong>
              </div>
            ))}
          </div>
        </div>

        <div className="weather-panel">
          <h3>Weather Alerts</h3>
          <div className="weather-alert">
            <AlertTriangle size={23} />
            <div>
              <strong>Heavy Rain Warning</strong>
              <p>Potential rainfall may increase flood risk in low-lying areas.</p>
              <span>Demo alert</span>
            </div>
          </div>
        </div>
      </section>

      <section className="rainfall-section">
  <div className="rainfall-panel">
    <h3>Rainfall Monitoring</h3>
    <p>Weekly rainfall measurements (mm)</p>

    <div className="rainfall-chart">
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={rainfallData}>
          <CartesianGrid strokeDasharray="3 3" stroke="#26364d" />
          <XAxis dataKey="day" stroke="#94a3b8" />
          <YAxis stroke="#94a3b8" />
          <Tooltip
            contentStyle={{
              background: "#14243b",
              border: "1px solid #29415f",
              color: "#fff",
            }}
          />
          <Bar dataKey="rainfall" fill="#3b82f6" radius={[5, 5, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  </div>

  <div className="flood-risk-panel">
    <Gauge size={30} />
    <h3>Flood Risk Assessment</h3>
    <div className="risk-level">Medium Risk</div>
    <p>Moderate rainfall levels detected in monitored areas.</p>
    <span>Demo assessment</span>
  </div>
</section>

    </main>
  );
}

export default WeatherPage;
