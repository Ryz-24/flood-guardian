// [wiring] New file: the live page of one agent run, at /runs/:runId.
// It asks the API for the run every 2 seconds while the agent works, then shows the plan, the
// timeline of tool calls, the risk with its reasons and measurements, the map, and the leader's
// decision (the human approval checkpoint). After the decision: the PDF summary.
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CheckCircle2, Circle, Loader2, FileDown, AlertTriangle } from "lucide-react";
import { getRun, sendDecision, briefingUrl, toDeparture, WORKING, WATCHED, LEVEL_COLOURS, ApiError } from "../api";
import RunMap from "../components/RunMap";
import MonitorPanel from "../components/MonitorPanel";
import { useTranslation } from "react-i18next";
import { useRunText, useLocalized, useEventTitle } from "./runTexts";
import "./RunPage.css";

function LevelBadge({ level }) {
  const t = useRunText();
  if (level === undefined || level === null) return null;
  return (
    <span className="run-level" style={{ background: LEVEL_COLOURS[level] ?? LEVEL_COLOURS[0] }}>
      {t("level", { n: level })} · {t(`level_${level}`)}
    </span>
  );
}

function formatNumber(key, value) {
  if (key === "ensemble_share_above") return `${Math.round(value * 100)}%`;
  if (typeof value === "object") return Object.entries(value).map(([route, n]) => `${route}: ${n}`).join(" · ");
  return value;
}

function Timeline({ events }) {
  const t = useRunText();
  const pick = useLocalized();
  const title = useEventTitle();
  return (
    <ol className="run-timeline">
      {events.map((e) => (
        <li key={e.seq} className={`event event-${e.kind} ${e.ok === false ? "event-failed" : ""}`}>
          <span className="event-time">{e.at?.slice(11, 19)}</span>
          <div>
            <strong>{title(e.title)}</strong>
            {e.ms != null && <span className="event-ms">{(e.ms / 1000).toFixed(1)} s</span>}
            <p>{pick(e, "detail")}</p>
            {e.source && <span className="event-source">{e.source}</span>}
          </div>
        </li>
      ))}
      {!events.length && <li className="event">{t("loading")}</li>}
    </ol>
  );
}

function Plan({ plan, events, working }) {
  const pick = useLocalized();
  const done = new Set(events.filter((e) => e.kind === "tool_result" || e.kind === "risk").map((e) => e.title.split(":")[0]));
  return (
    <ol className="run-plan">
      {plan.map((step) => {
        const finished = done.has(step.tool)
          || (step.tool === "rain_history" && done.has("rain_forecast"))      // a replay is saved as rain_forecast
          || (step.tool === "AI risk assessment" && done.has("trip risk"));
        return (
          <li key={step.step} className={finished ? "done" : ""}>
            {finished ? <CheckCircle2 size={17} /> : working ? <Loader2 size={17} className="spin" /> : <Circle size={17} />}
            <span>{pick(step, "why")}</span>
          </li>
        );
      })}
    </ol>
  );
}

// Level-0 choices that make no PDF or email: "try again" opens a new check, "fix" goes back to the form.
const NO_PDF = ["retry", "complete_information"];

function Decision({ run, onDecided }) {
  const t = useRunText();
  const navigate = useNavigate();
  const pick = useLocalized();
  const options = run.proposal?.options || [];
  // The roads offered for "another route": only those that cross fewer wadis than the fastest (with the
  // count). Runs saved before that rule offered every road on the map.
  const offered = options.find((o) => o.id === "change_route")?.routes;
  const routes = offered
    ? offered.map((r) => ({ properties: r }))
    : [run.map?.route, ...(run.map?.alt_routes?.features || [])].filter((r) => r?.properties?.id);
  const [choice, setChoice] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [routeId, setRouteId] = useState((offered ? routes[0] : routes[1])?.properties.id || "");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState("");

  async function submit(e) {
    e.preventDefault();
    setSending(true);
    setProblem("");
    const body = { option_id: choice };
    if (choice === "delay") body.new_departure = toDeparture(date, time);
    if (choice === "change_route") body.route_id = routeId;
    try {
      const answer = await sendDecision(run.run_id, body);
      if (choice === "retry" && answer.next_run_id) navigate(`/runs/${answer.next_run_id}`);   // straight to the new check
      else onDecided(answer);
    } catch (err) {
      setProblem(err instanceof ApiError ? err.message : String(err));
    } finally {
      setSending(false);
    }
  }

  return (
    <form className="panel run-decision" onSubmit={submit}>
      <h3>{t("decision")}</h3>
      <p className="muted">{pick(run.proposal, "message")} {t("decisionHelp")}</p>
      {options.map((o) => (
        <label key={o.id} className={`run-option ${choice === o.id ? "chosen" : ""}`}>
          <input type="radio" name="option" value={o.id} checked={choice === o.id} onChange={() => setChoice(o.id)} />
          <div>
            <strong>{pick(o, "label")}</strong>
            <p>{pick(o, "why")}</p>
          </div>
        </label>
      ))}
      {choice === "delay" && (
        <div className="run-extra">
          <span>{t("newDate")}</span>
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
          <input type="time" value={time} onChange={(e) => setTime(e.target.value)} required />
        </div>
      )}
      {choice === "change_route" && (
        <div className="run-extra">
          <span>{t("whichRoute")}</span>
          <select value={routeId} onChange={(e) => setRouteId(e.target.value)} required>
            {routes.map((r) => (
              <option key={r.properties.id} value={r.properties.id}>
                {r.properties.id} · {t("minutes", { n: r.properties.duration_min })} · {r.properties.distance_km} km
                {r.properties.crossings != null && ` · ${t("crossesWadis", { n: r.properties.crossings })}`}
              </option>
            ))}
          </select>
        </div>
      )}
      {problem && <p className="run-problem"><AlertTriangle size={16} /> {problem}</p>}
      <button type="submit" disabled={!choice || sending}>{sending ? t("sending") : t("send")}</button>
    </form>
  );
}

function RunPage() {
  const { runId } = useParams();
  const t = useRunText();
  const pick = useLocalized();
  const { i18n } = useTranslation();
  const [run, setRun] = useState(null);
  const [error, setError] = useState(null);
  const [next, setNext] = useState(null);
  const [refresh, setRefresh] = useState(0);     // a button in the monitoring panel asks for a fresh copy

  useEffect(() => {
    let stopped = false;
    let timer;
    async function load() {
      try {
        const fresh = await getRun(runId);
        if (stopped) return;
        setRun(fresh);
        setError(null);
        const pdfPending = fresh.decision && !NO_PDF.includes(fresh.decision.option_id) && !fresh.briefing_pdf && fresh.status !== "error";
        if (WORKING.includes(fresh.status) || pdfPending) timer = setTimeout(load, 2000);
        else if (WATCHED.includes(fresh.status)) timer = setTimeout(load, 5000);   // monitoring: every 5 s
        else if (fresh.status === "awaiting_approval" && fresh.auto_retry?.active) timer = setTimeout(load, 5000);  // AI retry
      } catch (err) {
        if (stopped) return;
        setError(err instanceof ApiError && err.status === 404 ? "notFound" : "network");
        timer = setTimeout(load, 4000);
      }
    }
    load();
    return () => { stopped = true; clearTimeout(timer); };
  }, [runId, next, refresh]);

  if (error && !run) return <main className="run-page"><p className="run-problem">{t(error)}</p></main>;
  if (!run) return <main className="run-page"><p className="muted">{t("loading")}</p></main>;

  const working = WORKING.includes(run.status);
  const risk = run.risk;
  const chosen = run.decision && (run.proposal?.options || []).find((o) => o.id === run.decision.option_id);
  // The group's last known location (sent from the monitoring panel) is drawn on the map too.
  const where = run.monitor?.location;
  const layers = where && run.map?.places ? {
    ...run.map,
    places: { ...run.map.places, features: [...run.map.places.features, {
      type: "Feature", geometry: { type: "Point", coordinates: [where.lon, where.lat] },
      properties: { role: "group", name: t("mon_groupHere") } }] },
  } : run.map;

  return (
    <main className="run-page">
      <header className="run-header">
        <div>
          <h1>{t("title")}</h1>
          <p className="muted">{run.trip?.goal} · {run.trip?.departure?.replace("T", " ").slice(0, 16)}</p>
        </div>
        <span className={`run-status status-${run.status}`}>
          {working && <Loader2 size={15} className="spin" />} {t(`status_${run.status}`)}
        </span>
      </header>

      <section className="run-grid">
        <div className="panel">
          <h3>{t("plan")}</h3>
          <Plan plan={run.plan || []} events={run.events || []} working={working} />
        </div>

        <div className="panel run-risk">
          <h3>{t("risk")}</h3>
          {risk ? (
            <>
              <LevelBadge level={risk.level} />
              {run.status === "awaiting_approval" && run.auto_retry?.active && (
                <p className="run-retrying">
                  <Loader2 size={15} className="spin" />{" "}
                  {t("autoRetry", { n: run.auto_retry.tries + 1, max: run.auto_retry.max,
                    at: run.auto_retry.next_at?.slice(11, 16) })}
                </p>
              )}
              <h4>{t("reasons")}</h4>
              <ul>{(pick(risk, "reasons") || []).map((r, i) => <li key={i}>{r}</li>)}</ul>
              {Object.keys(risk.numbers || {}).length > 0 && (
                <>
                  <h4>{t("numbers")}</h4>
                  <table>
                    <tbody>
                      {Object.entries(risk.numbers).map(([k, v]) => (
                        <tr key={k}><td>{t(`num_${k}`)}</td><td>{formatNumber(k, v)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}
              <p className="run-disclaimer">{t("disclaimer")}</p>
            </>
          ) : <p className="muted">{t("loading")}</p>}
        </div>
      </section>

      <section className="panel">
        <h3>{t("map")}</h3>
        <RunMap layers={layers} />
      </section>

      {run.status === "awaiting_approval" && <Decision run={run} onDecided={(answer) => setNext(answer)} />}

      {run.decision?.option_id === "retry" && run.next_run_id && (
        <section className="panel run-after">
          <p>{t("retried")}</p>
          <Link to={`/runs/${run.next_run_id}`}>{t("openNextRun")}</Link>
        </section>
      )}
      {run.decision?.option_id === "complete_information" && (
        <section className="panel run-after">
          <p>{t("fixTrip")}</p>
          <Link to="/register-trip">{t("registerAgain")}</Link>
        </section>
      )}
      {run.decision && !NO_PDF.includes(run.decision.option_id) && (
        <section className="panel run-after">
          <p>{t("decided", { label: pick(chosen, "label") || run.decision.option_id })}</p>
          {run.briefing_pdf
            ? <a className="run-pdf" href={briefingUrl(run.run_id)} target="_blank" rel="noreferrer"><FileDown size={17} /> {t("pdf")}</a>
            : <p className="muted"><Loader2 size={15} className="spin" /> {t("pdfPreparing")}</p>}
        </section>
      )}
      <MonitorPanel run={run} lang={i18n.language} onChange={() => setRefresh((n) => n + 1)} />

      {next?.next_run_id && (
        <section className="panel run-after">
          <p>{t("nextRun")}</p>
          <Link to={`/runs/${next.next_run_id}`}>{t("openNextRun")}</Link>
        </section>
      )}

      <section className="panel">
        <h3>{t("timeline")}</h3>
        <Timeline events={run.events || []} />
      </section>
    </main>
  );
}

export default RunPage;
