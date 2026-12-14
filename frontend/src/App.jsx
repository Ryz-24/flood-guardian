import { useState } from "react";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import Sidebar from "./components/Sidebar";
import Dashboard from "./pages/Dashboard";
import LiveMapPage from "./pages/LiveMapPage";
import WeatherPage from "./pages/WeatherPage";
import RegisterTripPage from "./pages/RegisterTripPage";
import RunPage from "./pages/RunPage"; // [wiring] added: the live page of one agent run

function App() {
  const [sidebarExpanded, setSidebarExpanded] = useState(false);

  return (
    <BrowserRouter>
      <div style={{ minHeight: "100vh" }}>
        <Sidebar
          isExpanded={sidebarExpanded}
          onToggle={() => setSidebarExpanded(!sidebarExpanded)}
        />

        <div className={`app-content ${sidebarExpanded ? "expanded" : ""}`}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/live-map" element={<LiveMapPage />} />
            <Route path="/weather" element={<WeatherPage />} />
            <Route path="/register-trip" element={<RegisterTripPage />} />
            <Route path="/runs/:runId" element={<RunPage />} /> {/* [wiring] added: opened after a trip is submitted */}
          </Routes>
        </div>
      </div>
    </BrowserRouter>
  );
}

export default App;