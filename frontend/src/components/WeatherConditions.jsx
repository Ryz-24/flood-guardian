
import { CloudRain, Droplets, Wind, Thermometer, MapPin, CloudSun,} from "lucide-react";
import "./WeatherConditions.css";
import { useTranslation } from "react-i18next";

const weatherData = [
  { label: "rainfall", value: "32 mm", icon: Droplets },
  { label: "humidity", value: "78%", icon: CloudRain },
  { label: "windSpeed", value: "18 km/h", icon: Wind },
];

function WeatherConditions() {
  const { t } = useTranslation();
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
          <h2>24°C</h2>
          <p>{t("rainyConditions")}</p>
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
