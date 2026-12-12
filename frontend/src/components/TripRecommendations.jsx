
import { useState } from "react";
import { AlertTriangle, Check, Route, X, ShieldCheck, } from "lucide-react";
import "./TripRecommendations.css";

function TripRecommendations() {
  const [status, setStatus] = useState("pending");

  return (
    <div className="panel recommendations-panel">

      <div className="panel-heading">
        <div>
          <h3>Trip Recommendations</h3>
          <p>AI-assisted route safety recommendations</p>
        </div>

        <Route size={20} color="#60a5fa" />
      </div>

      <div className="recommendation-card">
        <div className="recommendation-icon">
          <AlertTriangle size={23} />
        </div>

        <div className="recommendation-content">
          <span className="recommendation-label">
            SAFETY RECOMMENDATION
          </span>

          <h4>Change Recommended Route</h4>

          <p>Elevated flood risk detected along the current route.
            Consider using an alternative route.</p>

          <div className="route-details">
            <div>
              <span>Current route</span>
              <strong>Route A</strong>
            </div>

            <div>
              <span>Suggested route</span>
              <strong>Route B</strong>
            </div>
          </div>
        </div>
      </div>

      {status === "pending" ? (
        <div className="recommendation-actions">
          <button className="recommendation-button approve" onClick={() => setStatus("approved")} >
            <Check size={16} />
            Approve
          </button>

          <button className="recommendation-button change" onClick={() => setStatus("changed")} >
            <Route size={16} />
            Change Route
          </button>

          <button className="recommendation-button cancel" onClick={() => setStatus("cancelled")} >
            <X size={16} />
            Cancel Trip
          </button>
        </div>
      ) : (
        <div className={`recommendation-result ${status}`}>
          <ShieldCheck size={19} />

          <div>
            <strong>
              {status === "approved" && "Recommendation approved"}
              {status === "changed" && "Alternative route selected"}
              {status === "cancelled" && "Trip marked as cancelled"}
            </strong>

            <p>
              {status === "approved" &&
                "The recommendation has been approved locally."}
              {status === "changed" &&
                "Route B has been selected in this demo."}
              {status === "cancelled" &&
                "The trip has been marked as cancelled in this demo."}
            </p>
          </div>

          <button className="reset-recommendation" onClick={() => setStatus("pending")} >
            Reset
          </button>
        </div>
      )}

    </div>
  );
}

export default TripRecommendations;
