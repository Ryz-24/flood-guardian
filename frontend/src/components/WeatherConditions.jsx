
import { CloudRain, Droplets, Wind, Thermometer, MapPin, CloudSun,} from "lucide-react";
import "./WeatherConditions.css";

const weatherData = [
  { label: "Rainfall", value: "32 mm", icon: Droplets },
  { label: "Humidity", value: "78%", icon: CloudRain },
  { label: "Wind Speed", value: "18 km/h", icon: Wind },
];

function WeatherConditions() {
  return (
    <div className="panel weather-panel">

      <div className="panel-heading">
        <div>
          <h3>Weather Conditions</h3>
          <p>Current weather overview</p>
        </div>

        <CloudSun size={22} color="#60a5fa" />
      </div>

      <div className="weather-location">
        <MapPin size={15} />
        <span>Amman, Jordan</span>
      </div>

      <div className="weather-main">
        <CloudRain size={48} color="#60a5fa" />

        <div>
          <h2>24°C</h2>
          <p>Rainy Conditions</p>
        </div>
      </div>

      <div className="weather-details">
        {weatherData.map((item) => { const Icon = item.icon;
          return (
            <div className="weather-detail" key={item.label}>
              <Icon size={19} color="#60a5fa" />
              <div>
                <span>{item.label}</span>
                <strong>{item.value}</strong>
              </div>
            </div>
          );
        })}
      </div>

      <div className="weather-footer">
        <span className="weather-indicator"></span>
        Weather monitoring active
      </div>

    </div>
  );
}

export default WeatherConditions;
