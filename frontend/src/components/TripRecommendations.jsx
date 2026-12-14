import { useTranslation } from "react-i18next";
import { useState } from "react";
import { AlertTriangle, Check, Route, X, ShieldCheck, } from "lucide-react";
import "./TripRecommendations.css";

function TripRecommendations() {
  const [status, setStatus] = useState("pending");
  const { t } = useTranslation();
  return (
    <div className="panel recommendations-panel">

      <div className="panel-heading">
        <div>
          <h3>{t("tripRecommendations")}</h3>
          <p>{t("aiRouteSafety")}</p>
        </div>

        <Route size={20} color="#60a5fa" />
      </div>

      <div className="recommendation-card">
        <div className="recommendation-icon">
          <AlertTriangle size={23} />
        </div>

        <div className="recommendation-content">
          <span className="recommendation-label">
            {t("safetyRecommendation")}
          </span>

          <h4>{t("changeRecommendedRoute")}</h4>

          <p>{t("elevatedFloodRisk")}</p>

          <div className="route-details">
            <div>
              <span>	{t("currentRoute")}</span>
              <strong>Route A</strong>
            </div>

            <div>
              <span>{t("suggestedRoute")}</span>
              <strong>Route B</strong>
            </div>
          </div>
        </div>
      </div>

      {status === "pending" ? (
        <div className="recommendation-actions">
          <button className="recommendation-button approve" onClick={() => setStatus("approved")} >
            <Check size={16} />
            {t("approve")}
          </button>

          <button className="recommendation-button change" onClick={() => setStatus("changed")} >
            <Route size={16} />
            {t("changeRoute")}
          </button>

          <button className="recommendation-button cancel" onClick={() => setStatus("cancelled")} >
            <X size={16} />
            {t("cancelTrip")}
          </button>
        </div>
      ) : (
        <div className={`recommendation-result ${status}`}>
          <ShieldCheck size={19} />

          <div>
            <strong>
              {status === "approved" && t("recommendationApproved")}
              {status === "changed" && t("alternativeRouteSelected")}
              {status === "cancelled" && t("tripCancelled")}
            </strong>

            <p>
              {status === "approved" && t("approvedLocally")}
              {status === "changed" && t("routeSelectedDemo")}
              {status === "cancelled" && t("tripCancelledDemo")}
            </p>
          </div>

          <button className="reset-recommendation" onClick={() => setStatus("pending")} >
            {t("reset")}
          </button>
        </div>
      )}

    </div>
  );
}

export default TripRecommendations;
