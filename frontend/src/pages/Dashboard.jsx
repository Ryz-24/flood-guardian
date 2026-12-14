import "./Dashboard.css"
import LiveMap from "../components/LiveMap";
import RiskChart from "../components/RiskChart";
import WeatherConditions from "../components/WeatherConditions";
import TripRecommendations from "../components/TripRecommendations";
import { Activity, Users, MapPin, CloudRain, AlertTriangle, ArrowUpRight, ArrowDownRight, Clock, ShieldCheck,} from "lucide-react";
import { useTranslation } from "react-i18next";


const stats = [
  { title: "activeTrips", value: "24", change: "+12%", icon: MapPin, color: "blue", trend: "up" },
  { title: "totalParticipants", value: "186", change: "+8%", icon: Users, color: "purple", trend: "up" },
  { title: "currentRiskLevel", value: "moderate", change: "2 areas", icon: AlertTriangle, color: "orange", trend: "down" },
  { title: "weatherAlerts", value: "03", change: "1 new alert", icon: CloudRain, color: "red", trend: "up" },
];

function Dashboard() {
  const { t } = useTranslation();

  return (
    <main className="dashboard">

      <header className="dashboard-header">
        <div>
          <h1>{t("dashboard")}</h1>
          <p>{t("dashboardWelcome")}</p>
        </div>

        <div className="header-right">
          <div className="system-status">
            <span className="status-dot"></span>
            {t("allSystemsOperational")}
          </div>
          <div className="user-avatar">AD</div>
        </div>
      </header>

      <section className="stats-grid">
        {stats.map((stat) => { const Icon = stat.icon;
          return (
            <div className="stat-card" key={stat.title}>
              <div className="stat-top">
                <div className={`stat-icon ${stat.color}`}>
                  <Icon size={21} />
                </div>
                <span className="stat-change">
                  {stat.change === "2 areas" ? t("twoAreas") :
                  stat.change === "1 new alert" ? t("oneNewAlert") : stat.change}
                </span>
              </div>

              <p>{t(stat.title)}</p>
              <h2>{stat.title === "currentRiskLevel" ? t(stat.value) : stat.value}</h2>
            </div>
          );
        })}
      </section>

      <section className="dashboard-content">

        <div className="panel map-panel">
          <div className="panel-heading">
            <div>
              <h3>{t("liveMonitoringMap")}</h3>
              <p>{t("monitoredLocations")}</p>
            </div>
            <span className="live-badge">{t("live")}</span>
          </div>

          <LiveMap />
        </div>

        <div className="panel alerts-panel">
          <div className="panel-heading">
            <div>
              <h3>{t("recentAlerts")}</h3>
              <p>	{t("latestNotifications")}</p>
            </div>
            <Activity size={20} />
          </div>

          <div className="alert-item">
            <div className="alert-icon red">
              <AlertTriangle size={19} />
            </div>
            <div>
              <h4>{t("heavyRainWarning")}</h4>
              <p>{t("highRainfallDetected")}</p>
              <span><Clock size={12} />{t("tenMinutesAgo")}</span>
            </div>
          </div>

          <div className="alert-item">
            <div className="alert-icon orange">
              <CloudRain size={19} />
            </div>
            <div>
              <h4>{t("moderateFloodRisk")}</h4>
              <p>	{t("riskIncreased")}</p>
              <span><Clock size={12} />{t("thirtyFiveMinutesAgo")}</span>
            </div>
          </div>

          <div className="alert-item">
            <div className="alert-icon green">
              <ShieldCheck size={19} />
            </div>
            <div>
              <h4>{t("safeRouteConfirmed")}</h4>
              <p>{t("routeCurrentlySafe")}</p>
              <span><Clock size={12} /> {t("oneHourAgo")}</span>
            </div>
          </div>
        </div>
       
      </section>
       <div className="recommendations-weather-grid">
           <TripRecommendations />
           <WeatherConditions />
        </div>

      <section className="bottom-grid">

        <div className="panel risk-panel">
          <div className="panel-heading">
            <div>
              <h3>{t("riskOverview")}</h3>
              <p>{t("riskDistribution")}</p>
            </div>
          </div>
            <RiskChart />
        </div>

        <div className="panel activity-panel">
          <div className="panel-heading">
            <div>
              <h3>{t("systemActivity")}</h3>
              <p>{t("latestUpdates")}</p>
            </div>
          </div>

          <div className="activity-item">
            <span className="activity-dot blue-dot"></span>
            <div>
              <strong>{t("newTripRegistered")}</strong>
              <p>{t("tripAdded")}</p>
            </div>
            <small>{t("today")}</small>
          </div>

          <div className="activity-item">
            <span className="activity-dot green-dot"></span>
            <div>
              <strong>{t("weatherDataUpdated")}</strong>
              <p>{t("dataRefreshed")}</p>
            </div>
            <small>{t("today")}</small>
          </div>
        </div>

      </section>

    </main>
  );
}

export default Dashboard;
