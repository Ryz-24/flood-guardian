
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine,} from "recharts";
import "./RiskChart.css";
import { useTranslation } from "react-i18next";

import { useRunText } from "../pages/runTexts"; // [wiring] added: level names 0-3
import { shortTime } from "../useLiveData"; // [wiring] added

// [wiring] removed: the fixed example curve (riskData). The chart now shows the real level (0-3)
// of each trip the agent checked, in time order, from /api/overview (passed in by the Dashboard).

function RiskChart({ points = [] }) { // [wiring] changed: real points come in as a prop
  const { t, i18n } = useTranslation(); // [wiring] i18n added for the time format
  const w = useRunText(); // [wiring] added
  const riskData = points.map((p) => ({ time: shortTime(p.at, i18n.language), level: p.level })); // [wiring] added
  if (!riskData.length) return <div className="risk-chart"><p style={{ color: "#8493a9" }}>{w("live_noLevels")}</p></div>; // [wiring] added
  return (
    <div className="risk-chart">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={riskData} margin={{ top: 15, right: 20, left: 15, bottom: 15 }}>
          <CartesianGrid stroke="#26354b" strokeDasharray="3 3" vertical={true} />
          <XAxis dataKey="time" stroke="#8493a9" 
           tick={{ fill: "#94a3b8", fontSize: 12 }} axisLine={false} tickLine={false} height={35} tickMargin={12}/>

          <YAxis domain={[0, 3]} ticks={[0, 1, 2, 3]} tickFormatter={(value) => w(value === 0 ? "chart_level_0" : `level_${value}`)} /* [wiring] changed: levels 0-3; 0 named by the team's choice */
           stroke="#8493a9" tick={{ fill: "#94a3b8", fontSize: 12 }} axisLine={false} tickLine={false} width={115} tickMargin={10}/> {/* [wiring] wider: "not enough information" is a long label */}

          <Tooltip contentStyle={{ background: "#101c30", border: "1px solid #26354b", borderRadius: "8px", color: "#e2e8f0", }}
            formatter={(value) => [w(value === 0 ? "chart_level_0" : `level_${value}`), t("riskLevel")]}/> {/* [wiring] changed: level name, not a percentage */}
          <ReferenceLine y={2} stroke="#f59e0b" strokeDasharray="4 4" opacity={0.5} /> {/* [wiring] changed: the "medium" line is level 2 */}
          <Line type="linear" dataKey="level" /* [wiring] changed: the real level */ stroke="#f59e0b" strokeWidth={3} 
           dot={{ fill: "#f59e0b", stroke: "#101c30", strokeWidth: 2, r: 4, }}
           activeDot={{ r: 7 }}/>
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export default RiskChart;
