
import { useState } from "react";
import { CloudRain, Cloud, Sun, Wind, Droplets, Thermometer, MapPin, AlertTriangle } from "lucide-react";
import "./WeatherPage.css";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { Gauge } from "lucide-react"; 
import { useTranslation } from "react-i18next"; 

function WeatherPage() {
  const [city, setCity] = useState("Amman");
  const { t } = useTranslation();

const rainfallData = [
  { day: t("mon"), rainfall: 5 },
  { day: t("tue"), rainfall: 12 },
  { day: t("wed"), rainfall: 28 },
  { day: t("thu"), rainfall: 18 },
  { day: t("fri"), rainfall: 35 },
  { day: t("sat"), rainfall: 10 },
  { day: t("sun"), rainfall: 22 },
];
  return (
    
    <main className="weather-page">
      <header className="weather-header">
        <div>
          <h1>{t("weatherTitle")}</h1> 
          <p>{t("weatherDescription")}</p> 
        </div>

        <select value={city} onChange={(e) => setCity(e.target.value)}>
          <option value="Amman">{t("cities.Amman")}</option>
          <option value="Zarqa">{t("cities.Zarqa")}</option>
          <option value="Irbid">{t("cities.Irbid")}</option>
          <option value="Aqaba">{t("cities.Aqaba")}</option>
          <option value="Petra">{t("cities.Petra")}</option>
        </select>
      </header>

      <section className="weather-overview">
        <div className="current-weather">
          <div>
           <p><MapPin size={15} /> {t(`cities.${city}`)}, {t("jordan")}</p> 
            <h2>24°C</h2>
            <span>{t("partlyCloudy")}</span>
          </div>
          <Cloud size={65} />
        </div>

        <div className="weather-stat">
          <Thermometer />
          <span>{t("feelsLike")}</span> 
          <strong>26°C</strong>
        </div>

        <div className="weather-stat">
          <Droplets />
          <span>{t("humidity")}</span> 
          <strong>65%</strong>
        </div>

        <div className="weather-stat">
          <Wind />
          <span>{t("windSpeed")}</span>
          <strong>18 km/h</strong>
        </div>
      </section>

      <section className="weather-content">
        <div className="weather-panel">
          <h3>{t("forecast")}</h3> 
          <div className="forecast-list">
            {[
               ["today", "partlyCloudy", "24°C"],
               ["tomorrow", "rainy", "19°C"],
               ["wednesday", "cloudy", "21°C"],
               ["thursday", "sunny", "27°C"],
            ].map(([day, condition, temp]) => (
              <div className="forecast-item" key={day}>
                <span>{t(day)}</span>
                <CloudRain size={22} />
                <span>{t(condition)}</span>
                <strong>{temp}</strong>
              </div>
            ))}
          </div>
        </div>

        <div className="weather-panel">
          <h3>{t("weatherAlerts")}</h3>
          <div className="weather-alert">
            <AlertTriangle size={23} />
            <div>
              <strong>{t("heavyRain")}</strong>
              <p>{t("rainWarning")}</p>
              <span>{t("demoAlert")}</span>
            </div>
          </div>
        </div>
      </section>

      <section className="rainfall-section">
  <div className="rainfall-panel">
    <h3>{t("rainfallMonitoring")}</h3>
    <p>{t("weeklyRainfall")}</p> 

    <div className="rainfall-chart">
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={rainfallData} margin={{ left: 10, right: 10, top: 10, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#26364d" />
          <XAxis dataKey="day" stroke="#94a3b8" />
          <YAxis stroke="#94a3b8" width={45} tickMargin={10} axisLine={false} tickLine={false} />
          <Tooltip
            contentStyle={{ background: "#14243b", border: "1px solid #29415f", color: "#fff", }} />
          <Bar dataKey="rainfall" fill="#3b82f6" radius={[5, 5, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  </div>

  <div className="flood-risk-panel">
    <Gauge size={30} />
    <h3>{t("floodAssessment")}</h3>
    <div className="risk-level">{t("mediumRisk")}</div> 
    <p>{t("moderateRain")}</p> 
    <span>{t("demoAssessment")}</span>
  </div>
</section>

    </main>
  );
}

export default WeatherPage;
