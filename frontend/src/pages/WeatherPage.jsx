
import { useState } from "react";
import { CloudRain, Cloud, Sun, Wind, Droplets, Thermometer, MapPin, AlertTriangle } from "lucide-react";
import "./WeatherPage.css";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import { Gauge } from "lucide-react"; 
import { useTranslation } from "react-i18next"; 
import { Link } from "react-router-dom"; // [wiring] added
import { useWeather, conditionKey, dayName, shortTime } from "../useLiveData"; // [wiring] added: real weather from /api/weather
import { useRunText } from "./runTexts"; // [wiring] added

function WeatherPage() {
  const [city, setCity] = useState("Amman");
  const { t, i18n } = useTranslation(); // [wiring] i18n added for day names

// [wiring] changed: the example week (5, 12, 28 ... mm) is replaced by the real next 7 days from Open-Meteo.
  const w = useRunText(); // [wiring] added
  const { data, error } = useWeather(city); // [wiring] added
  const now = data?.current; // [wiring] added
  const wait = "…"; // [wiring] added: shown while loading
  const rainfallData = (data?.daily || []).map((d) => ({ day: dayName(d.date, i18n.language), rainfall: d.rain_mm })); // [wiring] changed
  const covering = (data?.warnings || []).filter((x) => x.covers_points !== false); // [wiring] added: warnings for this place
  return (
    
    <main className="weather-page">
      <header className="weather-header">
        <div>
          <h1>{t("weatherTitle")}</h1> 
          <p>{t("weatherDescription")}</p> 
        </div>

        <select value={city} onChange={(e) => setCity(e.target.value)}>
          {/* [wiring] changed: all 12 governorates (each at its main city), plus Petra and the Dead Sea */}
          {["Amman", "Irbid", "Zarqa", "Balqa", "Mafraq", "Jerash", "Ajloun", "Madaba", "Karak", "Tafilah", "Maan", "Aqaba",
            "Petra", "Dead Sea"].map((c) => <option key={c} value={c}>{t(`cities.${c}`)}</option>)}
        </select>
      </header>

      <section className="weather-overview">
        <div className="current-weather">
          <div>
           <p><MapPin size={15} /> {t(`cities.${city}`)}, {t("jordan")}</p> 
            <h2>{now ? `${Math.round(now.temperature_c)}°C` : wait}</h2> {/* [wiring] changed: real temperature */}
            <span>{now ? t(conditionKey(now.weather_code)) : error ? w("live_unavailable") : ""}</span> {/* [wiring] changed */}
          </div>
          <Cloud size={65} />
        </div>

        <div className="weather-stat">
          <Thermometer />
          <span>{t("feelsLike")}</span> 
          <strong>{now ? (now.feels_like_c == null ? "—" : `${Math.round(now.feels_like_c)}°C`) : wait}</strong> {/* [wiring] changed; "—" when the backup source has no "feels like" */}
        </div>

        <div className="weather-stat">
          <Droplets />
          <span>{t("humidity")}</span> 
          <strong>{now ? `${now.humidity_percent}%` : wait}</strong> {/* [wiring] changed */}
        </div>

        <div className="weather-stat">
          <Wind />
          <span>{t("windSpeed")}</span>
          <strong>{now ? `${Math.round(now.wind_kmh)} km/h` : wait}</strong> {/* [wiring] changed */}
        </div>
      </section>

      <section className="weather-content">
        <div className="weather-panel">
          <h3>{t("forecast")}</h3> 
          <div className="forecast-list">
            {(data?.daily || []).slice(0, 4).map((d, i) => ( /* [wiring] changed: the real next 4 days */
              <div className="forecast-item" key={d.date}>
                <span>{i === 0 ? t("today") : i === 1 ? t("tomorrow") : dayName(d.date, i18n.language)}</span>
                <CloudRain size={22} />
                <span>{t(conditionKey(d.weather_code))} · {w("live_mm", { n: d.rain_mm })}</span>
                <strong>{Math.round(d.max_c)}°C</strong>
              </div>
            ))}
          </div>
        </div>

        <div className="weather-panel">
          <h3>{t("weatherAlerts")}</h3>
          {/* [wiring] changed: the example alert is replaced by the real JMD warnings in force here now */}
          {covering.map((x, i) => (
            <div className="weather-alert" key={i}>
              <AlertTriangle size={23} />
              <div>
                <strong>{x.title}</strong>
                <p>{x.area_text}</p>
                <span>{shortTime(x.starts_at, i18n.language)} → {shortTime(x.expires_at, i18n.language)}</span>
              </div>
            </div>
          ))}
          {data && !covering.length && <p>{w("live_noWarnings")}</p>}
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
    {/* [wiring] changed: a city has no risk level of its own (only a trip does: a wadi and a time), so
        instead of an example level this shows the real warnings here and a way to assess a real trip. */}
    <div className="risk-level">{data ? w("live_warningsHere", { n: covering.length }) : wait}</div>
    <p>{w("live_registerForRisk")}</p>
    <Link to="/register-trip">{w("live_registerButton")}</Link>
    {data && <span>{w("live_source", { s: "Open-Meteo · JMD" })}</span>}
  </div>
</section>

    </main>
  );
}

export default WeatherPage;
