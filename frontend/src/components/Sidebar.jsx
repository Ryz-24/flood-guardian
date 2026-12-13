import "./Sidebar.css";
import { LayoutDashboard, Map, ClipboardList, CloudRain, ShieldCheck, History, Settings} from "lucide-react";
import { NavLink } from "react-router-dom";

const menuItems = [
  { name: "Dashboard", icon: LayoutDashboard, path: "/" },
  { name: "Register a Trip", icon: ClipboardList, path: "/register-trip" },
  { name: "Live Map", icon: Map, path: "/live-map" },
  { name: "Weather Monitoring", icon: CloudRain, path: "/weather" },
  { name: "Trip History", icon: History, path: "/history" },
];

function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="sidebar-logo">
        
        <div className="logo-icon">
          <ShieldCheck size={28} />
        </div>
        
        <div>
          <h2>Trip Guardian</h2>
          <span>FLASH FLOOD MONITOR</span>
        </div>
      </div>

      <div className="sidebar-section">
        <p className="sidebar-label">MENU</p>
        <nav>
  {menuItems.map((item) => {
    const Icon = item.icon;

    return (
      <NavLink key={item.name} to={item.path} end={item.path === "/"} className={({ isActive }) => `sidebar-item ${isActive ? "active" : ""}` } >
        <Icon size={19} />
        <span>{item.name}</span>
      </NavLink>
    );
  })}
</nav>
      </div>

      <div className="sidebar-bottom">
        <Settings size={19} />
        <span>Settings</span>
      </div>

    </aside>
  );
}

export default Sidebar;
