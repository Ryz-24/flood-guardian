
import "./Sidebar.css";
import {
  LayoutDashboard, Map, ClipboardList, CloudRain,
  ShieldCheck, History, Menu, X
} from "lucide-react";
import { NavLink } from "react-router-dom";
import LanguageSwitcher from "./LanguageSwitcher";
import { useTranslation } from "react-i18next";

const menuItems = [
  { name: "dashboard", icon: LayoutDashboard, path: "/" },
  { name: "registerTrip", icon: ClipboardList, path: "/register-trip" },
  { name: "liveMap", icon: Map, path: "/live-map" },
  { name: "weather", icon: CloudRain, path: "/weather" },
];

function Sidebar({ isExpanded, onToggle }) {
  const { t } = useTranslation();

  return (
    <aside className={`sidebar ${isExpanded ? "expanded" : ""}`}>

      {/* Expand / collapse button */}
      <button className="sidebar-toggle" onClick={onToggle}>
        {isExpanded ? <X size={22} /> : <Menu size={22} />}
      </button>

      {/* Logo */}
      <div className="sidebar-logo">
        <div className="logo-icon">
          <ShieldCheck size={28} />
        </div>

        {isExpanded && (
          <div>
            <h2>Trip Guardian</h2>
            <span>{t("sidebarSubtitle")}</span>
          </div>
        )}
      </div>

      <div className="sidebar-section">
        {isExpanded && (
          <p className="sidebar-label">{t("menu")}</p>
        )}

        <nav>
          {menuItems.map((item) => {
            const Icon = item.icon;

            return (
              <NavLink
                key={item.name}
                to={item.path}
                end={item.path === "/"}
                title={!isExpanded ? t(item.name) : ""}
                className={({ isActive }) =>
                  `sidebar-item ${isActive ? "active" : ""}`
                }
              >
                <Icon size={21} />
                {isExpanded && <span>{t(item.name)}</span>}
              </NavLink>
            );
          })}
        </nav>
      </div>

      <div className="sidebar-language">
        <LanguageSwitcher />
      </div>

    </aside>
  );
}

export default Sidebar;
