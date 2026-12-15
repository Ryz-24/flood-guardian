// [wiring] rewritten: this card used to show a fixed example ("Route A / Route B") whose buttons only
// changed the card itself. It now shows the newest REAL trip waiting for the leader's decision
// (from /api/overview, passed in by the Dashboard) and opens that trip's run page, where the real
// decision is made. The original heading, layout and styles are kept.
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom"; // [wiring] added
import { AlertTriangle, Route, ArrowUpRight } from "lucide-react"; // [wiring] changed icons
import { useRunText } from "../pages/runTexts"; // [wiring] added
import { LEVEL_COLOURS } from "../api"; // [wiring] added
import "./TripRecommendations.css";

function TripRecommendations({ trips = [] }) { // [wiring] changed: real trips come in as a prop
  const { t } = useTranslation();
  const w = useRunText(); // [wiring] added
  const pending = trips.find((trip) => trip.status === "awaiting_approval"); // [wiring] added: newest first

  return (
    <div className="panel recommendations-panel">
      <div className="panel-heading">
        <div>
          <h3>{t("tripRecommendations")}</h3>
          <p>{t("aiRouteSafety")}</p>
        </div>
        <Route size={20} color="#60a5fa" />
      </div>

      {pending ? ( /* [wiring] changed: a real trip instead of the fixed example */
        <div className="recommendation-card">
          <div className="recommendation-icon" style={{ color: LEVEL_COLOURS[pending.level] }}>
            <AlertTriangle size={23} />
          </div>
          <div className="recommendation-content">
            <span className="recommendation-label">{w("live_pending")}</span>
            <h4>{pending.goal}</h4>
            <p>{w(`level_${pending.level ?? 0}`)} · {pending.departure?.replace("T", " ").slice(0, 16)}</p>
            <div className="recommendation-actions">
              <Link className="recommendation-button approve" to={`/runs/${pending.run_id}`}>
                <ArrowUpRight size={16} /> {w("live_openRun")}
              </Link>
            </div>
          </div>
        </div>
      ) : (
        <p style={{ color: "#8493a9" }}>{w("live_noPending")}</p> /* [wiring] added: nothing waiting */
      )}
    </div>
  );
}

export default TripRecommendations;
