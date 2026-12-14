// [wiring] New file: the monitoring part of the run page (API part 2, docs/contract.md section 7).
// Shown after the leader approves the trip: the trip clock, the pre-departure check and its three
// answers, every check, the alerts with their "received" button, the group's location, and the
// TEST INPUT warning used in the demo.
import { useEffect, useState } from "react";
import { AlertTriangle, BellRing, CheckCircle2, Clock, Loader2, MapPin, FlaskConical } from "lucide-react";
import { ackAlert, answerPrecheck, sendLocation, sendTestWarning, ApiError, WATCHED } from "../api";
import { useRunText, useLocalized } from "../pages/runTexts";

// The trip's clock, as the server counts it (sped up by the demo clock).
function tripTime(clock, now) {
  if (!clock) return null;
  const elapsed = now - new Date(clock.real_start).getTime();
  return new Date(new Date(clock.trip_start).getTime() + elapsed * clock.speed);
}

const show = (date, lang) =>
  date?.toLocaleString(lang === "ar" ? "ar-JO" : "en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Amman" });

function useNow(ms) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}

function MonitorPanel({ run, onChange, lang }) {
  const t = useRunText();
  const pick = useLocalized();
  const now = useNow(1000);
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [testText, setTestText] = useState("");

  const mon = run.monitor;
  const watched = WATCHED.includes(run.status);
  if (!mon) {
    return watched ? (
      <section className="panel run-monitor">
        <h3>{t("mon_title")}</h3>
        <p className="muted"><Loader2 size={15} className="spin" /> {t("mon_starting")}</p>
      </section>
    ) : null;
  }

  async function act(name, fn) {
    setBusy(name);
    setProblem("");
    try {
      await fn();
      onChange();
    } catch (err) {
      setProblem(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy("");
    }
  }

  function gps() {
    if (!navigator.geolocation) return setProblem(t("mon_noGps"));
    setBusy("gps");
    navigator.geolocation.getCurrentPosition(
      (p) => act("gps", () => sendLocation(run.run_id, { lat: p.coords.latitude, lon: p.coords.longitude, source: "gps" })),
      (e) => { setBusy(""); setProblem(`${t("mon_noGps")} (${e.message})`); },
      { enableHighAccuracy: true, timeout: 15000 },
    );
  }

  const clock = tripTime(mon.clock, now);
  const pre = mon.precheck || {};
  const checks = [...(mon.checks || [])].reverse();

  return (
    <section className="panel run-monitor">
      <div className="run-monitor-head">
        <h3>{t("mon_title")}</h3>
        {mon.clock?.speed > 1 && <span className="run-demo">{t("mon_demo", { n: mon.clock.speed })}</span>}
      </div>
      {watched && clock && <p className="muted"><Clock size={14} /> {t("mon_tripClock")}: {show(clock, lang)}</p>}

      <h4>{t("mon_precheck")}</h4>
      {pre.skipped ? <p className="muted">{t("mon_precheckSkipped")}</p>
        : !pre.sent_at ? <p className="muted">{t("mon_precheckLater")}</p>
        : pre.answer ? <p><CheckCircle2 size={15} /> {t(`mon_answer_${pre.answer}`)}</p>
        : (
          <div className="run-monitor-actions">
            <span>{t("mon_precheckAsk")}</span>
            {["go", "delay", "cancel"].map((c) => (
              <button key={c} type="button" className={`btn-${c}`} disabled={!!busy}
                onClick={() => act(c, () => answerPrecheck(run.run_id, c))}>{t(`mon_choice_${c}`)}</button>
            ))}
          </div>
        )}

      {(mon.alerts || []).length > 0 && <h4>{t("mon_alerts")}</h4>}
      {[...(mon.alerts || [])].reverse().map((a) => (
        <div key={a.n} className={`run-alert ${a.test ? "test" : ""}`}>
          <BellRing size={17} />
          <div>
            <strong>{a.test && "[TEST INPUT] "}{t("mon_alert", { n: a.n })}</strong>
            <ul>{(pick(a, "lines") || []).map((line, i) => <li key={i}>{line}</li>)}</ul>
            <small>
              {a.acked_at ? t("mon_acked") : a.escalated_at
                ? (a.escalated_to_backup ? t("mon_escalated") : t("mon_noBackup"))
                : t("mon_waitingAck")}
            </small>
          </div>
          {!a.acked_at && (
            <button type="button" disabled={!!busy} onClick={() => act(`ack${a.n}`, () => ackAlert(run.run_id, a.n))}>
              {t("mon_ack")}
            </button>
          )}
        </div>
      ))}

      <h4>{t("mon_checks")}</h4>
      {!checks.length && <p className="muted">{t("loading")}</p>}
      <table className="run-checks">
        <tbody>
          {checks.slice(0, 6).map((c, i) => (
            <tr key={i}>
              <td>{show(new Date(c.trip_time), lang)}</td>
              <td>{t(`mon_reason_${c.reason}`)}</td>
              <td>{c.max_3h_mm != null ? t("live_mm", { n: c.max_3h_mm }) : "—"}</td>
              <td>{t("mon_warnings", { n: c.warnings_here })}</td>
              <td className={c.worse ? "worse" : c.problems?.length ? "failed" : ""}>
                {c.worse ? t("mon_worse") : c.problems?.length ? t("mon_failed") : t("mon_same")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {watched && (
        <>
          <h4><MapPin size={15} /> {t("mon_location")}</h4>
          {mon.location && <p className="muted">{t("mon_lastLocation", { lat: mon.location.lat, lon: mon.location.lon, s: t(`mon_src_${mon.location.source}`) })}</p>}
          <div className="run-monitor-actions">
            <button type="button" disabled={!!busy} onClick={gps}>{busy === "gps" ? t("sending") : t("mon_gps")}</button>
            <input type="number" step="any" placeholder={t("mon_lat")} value={lat} onChange={(e) => setLat(e.target.value)} />
            <input type="number" step="any" placeholder={t("mon_lon")} value={lon} onChange={(e) => setLon(e.target.value)} />
            <button type="button" disabled={!!busy || lat === "" || lon === ""}
              onClick={() => act("manual", () => sendLocation(run.run_id, { lat: Number(lat), lon: Number(lon), source: "manual" }))}>
              {t("mon_sendManual")}
            </button>
          </div>

          <h4><FlaskConical size={15} /> {t("mon_test")}</h4>
          <p className="muted">{t("mon_testHelp")}</p>
          <div className="run-monitor-actions">
            <input className="wide" maxLength={300} value={testText} placeholder={t("mon_testPlaceholder")}
              onChange={(e) => setTestText(e.target.value)} />
            <button type="button" className="btn-test" disabled={!!busy || testText.trim().length < 3}
              onClick={() => act("test", async () => { await sendTestWarning(run.run_id, testText.trim()); setTestText(""); })}>
              {t("mon_testSend")}
            </button>
          </div>
        </>
      )}
      {problem && <p className="run-problem"><AlertTriangle size={16} /> {problem}</p>}
    </section>
  );
}

export default MonitorPanel;
