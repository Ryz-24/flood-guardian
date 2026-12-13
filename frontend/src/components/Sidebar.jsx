import "./Sidebar.css";
import { LayoutDashboard, Map, ClipboardList, CloudRain, ShieldCheck, History, Settings} from "lucide-react";
import { NavLink } from "react-router-dom";
import LanguageSwitcher from "./LanguageSwitcher"; 
import { useTranslation } from "react-i18next"; 

const menuItems = [
  { name: "dashboard", icon: LayoutDashboard, path: "/" },
  { name: "registerTrip", icon: ClipboardList, path: "/register-trip" },
  { name: "liveMap", icon: Map, path: "/live-map" },
  { name: "weather", icon: CloudRain, path: "/weather" },
  { name: "tripHistory", icon: History, path: "/history" },
];

function Sidebar() {
  const { t } = useTranslation(); 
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
        <span>{t(item.name)}</span> 
      </NavLink>
    );
  })}
</nav>
      </div>
     <LanguageSwitcher /> 
     

    </aside>
  );
}

export default Sidebar;
