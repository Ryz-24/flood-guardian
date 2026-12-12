import "./Dashboard.css"
import LiveMap from "../components/LiveMap";
import RiskChart from "../components/RiskChart";
import WeatherConditions from "../components/WeatherConditions";
import TripRecommendations from "../components/TripRecommendations";
import { Activity, Users, MapPin, CloudRain, AlertTriangle, ArrowUpRight, ArrowDownRight, Clock, ShieldCheck,} from "lucide-react";


const stats = [
  { title: "Active Trips", value: "24", change: "+12%", icon: MapPin, color: "blue", trend: "up", },
  { title: "Total Participants", value: "186", change: "+8%", icon: Users, color: "purple", trend: "up", },
  { title: "Current Risk Level", value: "Moderate", change: "2 areas", icon: AlertTriangle, color: "orange", trend: "down", },
  { title: "Weather Alerts", value: "03", change: "1 new alert", icon: CloudRain, color: "red", trend: "up", },
];

function Dashboard() {
  return (
    <main className="dashboard">

      <header className="dashboard-header">
        <div>
          <h1>Dashboard</h1>
          <p>Welcome back! Here's your emergency monitoring overview.</p>
        </div>

        <div className="header-right">
          <div className="system-status">
            <span className="status-dot"></span>
            All Systems Operational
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
                <span className="stat-change">{stat.change}</span>
              </div>

              <p>{stat.title}</p>
              <h2>{stat.value}</h2>
            </div>
          );
        })}
      </section>

      <section className="dashboard-content">

        <div className="panel map-panel">
          <div className="panel-heading">
            <div>
              <h3>Live Monitoring Map</h3>
              <p>Overview of monitored trip locations</p>
            </div>
            <span className="live-badge">LIVE</span>
          </div>

          <LiveMap />
        </div>

        <div className="panel alerts-panel">
          <div className="panel-heading">
            <div>
              <h3>Recent Alerts</h3>
              <p>Latest weather and safety notifications</p>
            </div>
            <Activity size={20} />
          </div>

          <div className="alert-item">
            <div className="alert-icon red">
              <AlertTriangle size={19} />
            </div>
            <div>
              <h4>Heavy Rainfall Warning</h4>
              <p>High rainfall detected in monitored area.</p>
              <span><Clock size={12} /> 10 minutes ago</span>
            </div>
          </div>

          <div className="alert-item">
            <div className="alert-icon orange">
              <CloudRain size={19} />
            </div>
            <div>
              <h4>Moderate Flood Risk</h4>
              <p>Risk level increased to moderate.</p>
              <span><Clock size={12} /> 35 minutes ago</span>
            </div>
          </div>

          <div className="alert-item">
            <div className="alert-icon green">
              <ShieldCheck size={19} />
            </div>
            <div>
              <h4>Safe Route Confirmed</h4>
              <p>A recommended route is currently safe.</p>
              <span><Clock size={12} /> 1 hour ago</span>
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
              <h3>Risk Overview</h3>
              <p>Current distribution of monitored areas</p>
            </div>
          </div>
            <RiskChart />
        </div>

        <div className="panel activity-panel">
          <div className="panel-heading">
            <div>
              <h3>System Activity</h3>
              <p>Latest system updates</p>
            </div>
          </div>

          <div className="activity-item">
            <span className="activity-dot blue-dot"></span>
            <div>
              <strong>New trip registered</strong>
              <p>Trip #TR-1024 was added.</p>
            </div>
            <small>Today</small>
          </div>

          <div className="activity-item">
            <span className="activity-dot green-dot"></span>
            <div>
              <strong>Weather data updated</strong>
              <p>Monitoring data refreshed.</p>
            </div>
            <small>Today</small>
          </div>
        </div>

      </section>

    </main>
  );
}

export default Dashboard;
