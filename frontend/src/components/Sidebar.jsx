import "./Sidebar.css";
import { LayoutDashboard, Map, ClipboardList, CloudRain, ShieldCheck, History, Settings} from "lucide-react";

const menuItems = [
  { name: "Dashboard", icon: LayoutDashboard },
  { name: "Register a Trip", icon: ClipboardList },
  { name: "Live Map", icon: Map },
  { name: "Weather Monitoring", icon: CloudRain },
  { name: "Approval Center", icon: ShieldCheck },
  { name: "Trip History", icon: History },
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
          {menuItems.map((item, index) => { const Icon = item.icon;

            return (
              <div key={item.name} className={`sidebar-item ${index === 0 ? "active" : ""}`}>
                <Icon size={19} />
                <span>{item.name}</span>
              </div>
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
