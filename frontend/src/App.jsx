import { BrowserRouter, Routes, Route } from "react-router-dom";
import Sidebar from "./components/Sidebar";
import Dashboard from "./pages/Dashboard";
import LiveMapPage from "./pages/LiveMapPage";
import WeatherPage from "./pages/WeatherPage"; 

function App() {
  return (
    <BrowserRouter>
      <div style={{ display: "flex", minHeight: "100vh" }}>
        <Sidebar />

        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/live-map" element={<LiveMapPage />} />
          <Route path="/weather" element={<WeatherPage />} /> 
        </Routes>
      </div>
    </BrowserRouter>
  );
}

export default App;