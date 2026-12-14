
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine,} from "recharts";
import "./RiskChart.css";
import { useTranslation } from "react-i18next";

const riskData = [ { time: "10 AM", risk: 20 }, { time: "11 AM", risk: 24 }, { time: "12 PM", risk: 35 }, { time: "1 PM", risk: 43 },
     { time: "2 PM", risk: 55 }, { time: "3 PM", risk: 68 }, { time: "4 PM", risk: 82 }, { time: "5 PM", risk: 78 }, { time: "6 PM", risk: 80 },
];

function RiskChart() {
  const { t } = useTranslation();
  return (
    <div className="risk-chart">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={riskData} margin={{ top: 15, right: 20, left: 15, bottom: 15 }}>
          <CartesianGrid stroke="#26354b" strokeDasharray="3 3" vertical={true} />
          <XAxis dataKey="time" stroke="#8493a9" 
           tick={{ fill: "#94a3b8", fontSize: 12 }} axisLine={false} tickLine={false} height={35} tickMargin={12}/>

          <YAxis domain={[0, 100]} ticks={[20, 50, 80]} tickFormatter={(value) => value <= 20 ? t("low") : value <= 50 ? t("medium") : t("high") }
           stroke="#8493a9" tick={{ fill: "#94a3b8", fontSize: 12 }} axisLine={false} tickLine={false} width={65} tickMargin={10}/>

          <Tooltip contentStyle={{ background: "#101c30", border: "1px solid #26354b", borderRadius: "8px", color: "#e2e8f0", }}
            formatter={(value) => [`${value}%`, t("riskLevel")]}/>
          <ReferenceLine y={50} stroke="#f59e0b" strokeDasharray="4 4" opacity={0.5} />
          <Line type="monotone" dataKey="risk" stroke="#f59e0b" strokeWidth={3} 
           dot={{ fill: "#f59e0b", stroke: "#101c30", strokeWidth: 2, r: 4, }}
           activeDot={{ r: 7 }}/>
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export default RiskChart;
