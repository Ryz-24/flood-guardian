import "./Dashboard.css"
import LiveMap from "../components/LiveMap";
import RiskChart from "../components/RiskChart";
import WeatherConditions from "../components/WeatherConditions";
import TripRecommendations from "../components/TripRecommendations";
import { Activity, Users, MapPin, CloudRain, AlertTriangle, ArrowUpRight, ArrowDownRight, Clock,} from "lucide-react"; // [wiring] ShieldCheck removed: only the old "safe route" alert used it
import { useTranslation } from "react-i18next";
import { useOverview, mapTrips, shortTime } from "../useLiveData"; // [wiring] added: real data from /api/overview
import { useRunText } from "./runTexts"; // [wiring] added


// [wiring] removed: the fixed example numbers (24 trips, 186 people, ...). They are now counted from real trips.

function Dashboard() {
  const { t, i18n } = useTranslation(); // [wiring] i18n added for dates
  const w = useRunText(); // [wiring] added
  const { data: overview, error } = useOverview(); // [wiring] added
  const counts = overview?.counts; // [wiring] added
  const wait = "…"; // [wiring] added: shown while loading
  const stats = [ // [wiring] changed: real values from /api/overview
    { title: "activeTrips", value: counts?.active_trips ?? wait, change: "", icon: MapPin, color: "blue" },
    { title: "totalParticipants", value: counts?.participants ?? wait, change: "", icon: Users, color: "purple" },
    { title: "currentRiskLevel", value: counts ? (counts.highest_level != null ? w(`level_${counts.highest_level}`) : "—") : wait,
      change: counts ? w("live_highRiskTrips", { n: counts.high_risk_trips }) : "", icon: AlertTriangle, color: "orange" },
    { title: "weatherAlerts", value: counts?.warnings_now ?? wait, change: "", icon: CloudRain, color: "red" },
  ];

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
            {error ? w("live_unavailable") : t("allSystemsOperational")} {/* [wiring] changed: says so when the server can't be reached */}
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
                <span className="stat-change">{stat.change}</span> {/* [wiring] changed: real note, no example trend */}
              </div>

              <p>{t(stat.title)}</p>
              <h2>{stat.value}</h2> {/* [wiring] changed: values are ready to show */}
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

          <LiveMap trips={mapTrips(overview?.trips)} /> {/* [wiring] changed: real trips on the map */}
        </div>

        <div className="panel alerts-panel">
          <div className="panel-heading">
            <div>
              <h3>{t("recentAlerts")}</h3>
              <p>	{t("latestNotifications")}</p>
            </div>
            <Activity size={20} />
          </div>

          {/* [wiring] changed: the three example alerts are replaced by the real official warnings in force
              now (JMD) and the agent's latest risk assessments. */}
          {(overview?.warnings || []).slice(0, 3).map((warning, i) => (
            <div className="alert-item" key={`w${i}`}>
              <div className={`alert-icon ${warning.mentions_flood || warning.mentions_rain ? "red" : "orange"}`}>
                <AlertTriangle size={19} />
              </div>
              <div>
                <h4>{warning.title}</h4>
                <p>{warning.area_text}</p>
                <span><Clock size={12} /> {shortTime(warning.starts_at, i18n.language)} → {shortTime(warning.expires_at, i18n.language)}</span>
              </div>
            </div>
          ))}
          {(overview?.activity || []).filter((a) => a.kind === "risk").slice(0, 2).map((a, i) => (
            <div className="alert-item" key={`a${i}`}>
              <div className="alert-icon orange">
                <CloudRain size={19} />
              </div>
              <div>
                <h4>{w("act_risk")}</h4>
                <p>{(i18n.language !== "ar" && a.detail_en) || a.detail}</p> {/* [wiring] English copy when the page is in English */}
                <span><Clock size={12} /> {shortTime(a.at, i18n.language)}</span>
              </div>
            </div>
          ))}
          {overview && !overview.warnings?.length && !overview.activity?.some((a) => a.kind === "risk") && (
            <p style={{ color: "#8493a9" }}>{w("live_noAlerts")}</p>
          )}
        </div>
       
      </section>
       <div className="recommendations-weather-grid">
           <TripRecommendations trips={overview?.trips} /> {/* [wiring] changed: the real trip waiting for a decision */}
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
            <RiskChart points={overview?.levels_over_time} /> {/* [wiring] changed: real levels over time */}
        </div>

        <div className="panel activity-panel">
          <div className="panel-heading">
            <div>
              <h3>{t("systemActivity")}</h3>
              <p>{t("latestUpdates")}</p>
            </div>
          </div>

          {/* [wiring] changed: the two example lines are replaced by the agent's real latest activity. */}
          {(overview?.activity || []).slice(0, 5).map((a, i) => (
            <div className="activity-item" key={i}>
              <span className={`activity-dot ${a.kind === "error" ? "red-dot" : a.kind === "action" ? "green-dot" : "blue-dot"}`}></span>
              <div>
                <strong>{w(`act_${a.kind}`)}</strong>
                <p>{(i18n.language !== "ar" && a.detail_en) || a.detail}</p> {/* [wiring] English copy when the page is in English */}
              </div>
              <small>{shortTime(a.at, i18n.language)}</small>
            </div>
          ))}
          {overview && !overview.activity?.length && <p style={{ color: "#8493a9" }}>{w("live_noTrips")}</p>}
        </div>

      </section>

    </main>
  );
}

export default Dashboard;
