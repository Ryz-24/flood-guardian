
import { CloudRain, Droplets, Wind, Thermometer, MapPin, CloudSun,} from "lucide-react";
import "./WeatherConditions.css";
import { useTranslation } from "react-i18next";
import { useWeather, conditionKey } from "../useLiveData"; // [wiring] added: real weather from /api/weather
import { useRunText } from "../pages/runTexts"; // [wiring] added

// [wiring] removed: the fixed example values (32 mm, 78%, 18 km/h, 24°C). They now come from Open-Meteo.

function WeatherConditions() {
  const { t } = useTranslation();
  const w = useRunText(); // [wiring] added
  const { data } = useWeather("Amman"); // [wiring] added: the card is about Amman, as before
  const now = data?.current; // [wiring] added
  const dash = "…"; // [wiring] added: shown while loading
  const weatherData = [ // [wiring] changed: real values
    { label: "rainfall", value: data ? w("live_mm", { n: data.daily?.[0]?.rain_mm ?? 0 }) : dash, icon: Droplets },
    { label: "humidity", value: now ? `${now.humidity_percent}%` : dash, icon: CloudRain },
    { label: "windSpeed", value: now ? `${Math.round(now.wind_kmh)} km/h` : dash, icon: Wind },
  ];
  return (
    <div className="panel weather-panel">

      <div className="panel-heading">
        <div>
          <h3>{t("weatherConditions")}</h3>
          <p>{t("currentWeatherOverview")}</p>
        </div>

        <CloudSun size={22} color="#60a5fa" />
      </div>

      <div className="weather-location">
        <MapPin size={15} />
        <span>{t("ammanJordan")}</span>
      </div>

      <div className="weather-main">
        <CloudRain size={48} color="#60a5fa" />

        <div>
          <h2>{now ? `${Math.round(now.temperature_c)}°C` : dash}</h2> {/* [wiring] changed: real temperature */}
          <p>{now ? t(conditionKey(now.weather_code)) : ""}</p> {/* [wiring] changed: real conditions */}
        </div>
      </div>

      <div className="weather-details">
        {weatherData.map((item) => { const Icon = item.icon;
          return (
            <div className="weather-detail" key={item.label}>
              <Icon size={19} color="#60a5fa" />
              <div>
                <span>{t(item.label)}</span>
                <strong>{item.value}</strong>
              </div>
            </div>
          );
        })}
      </div>

      <div className="weather-footer">
        <span className="weather-indicator"></span>
        {t("weatherMonitoringActive")}
      </div>

    </div>
  );
}

export default WeatherConditions;
