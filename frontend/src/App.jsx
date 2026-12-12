import Sidebar from "./components/Sidebar";
import Dashboard from "./pages/Dashboard";
import "leaflet/dist/leaflet.css";
function App() {
  return (
    <div style={{ display: "flex", minHeight: "100vh" }}>
      <Sidebar />
      <Dashboard />
    </div>
  );
}

export default App;
