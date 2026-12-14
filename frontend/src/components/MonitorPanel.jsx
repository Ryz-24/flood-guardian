// [wiring] New file: the monitoring part of the run page (API part 2, docs/contract.md section 7).
// Shown after the leader approves the trip: the trip clock, the pre-departure check and its three
// answers, every check, the alerts with their "received" button, the group's location, and the
// TEST INPUT warning used in the demo.
import { useEffect, useRef, useState } from "react";
import { AlertTriangle, BellRing, CheckCircle2, Clock, Loader2, MapPin, FlaskConical } from "lucide-react";
import { ackAlert, answerPrecheck, endTrip, keepWatching, sendLocation, sendTestWarning, ApiError, WATCHED } from "../api";
import { useRunText, useLocalized } from "../pages/runTexts";

// The trip's clock, as the server counts it (sped up by the demo clock).
function tripTime(clock, now) {
  if (!clock) return null;
  const elapsed = now - new Date(clock.real_start).getTime();
  return new Date(new Date(clock.trip_start).getTime() + elapsed * clock.speed);
}

const show = (date, lang) =>
  date?.toLocaleString(lang === "ar" ? "ar-JO" : "en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Amman" });

// Distance in metres between two [lat, lon] points (good enough for "did the group move 500 m?").
function metres(a, b) {
  const rad = Math.PI / 180;
  const x = (b[1] - a[1]) * rad * Math.cos(((a[0] + b[0]) / 2) * rad);
  const y = (b[0] - a[0]) * rad;
  return Math.sqrt(x * x + y * y) * 6371000;
}

const MOVED_M = 500;

// While switched on and this page is open, send the phone's location by itself: every 30 trip
// minutes (the same rhythm as the checks; faster with the demo clock), and sooner if the group moved
// 500 m. Phones stop giving the location when the screen locks or the page is closed: a web page
// cannot track in the background (that would need an installed app).
function useAutoLocation(runId, on, speed, onProblem) {
  const last = useRef(null);
  useEffect(() => {
    if (!on || !navigator.geolocation) return undefined;
    const everyMs = (30 * 60 * 1000) / (speed || 1);
    const send = (p, force) => {
      const here = [Number(p.coords.latitude.toFixed(5)), Number(p.coords.longitude.toFixed(5))];
      const before = last.current;
      if (!force && before && Date.now() - before.at < everyMs && metres(before.point, here) < MOVED_M) return;
      last.current = { at: Date.now(), point: here };
      sendLocation(runId, { lat: here[0], lon: here[1], source: "gps" }).catch((e) => onProblem(String(e.message || e)));
    };
    const fail = (e) => onProblem(e.message);
    const options = { enableHighAccuracy: true, timeout: 20000, maximumAge: 60000 };
    navigator.geolocation.getCurrentPosition((p) => send(p, true), fail, options);       // once at the start
    const watch = navigator.geolocation.watchPosition((p) => send(p, false), fail, options);  // when it moves
    const timer = setInterval(() => navigator.geolocation.getCurrentPosition((p) => send(p, true), fail, options), everyMs);
    return () => { navigator.geolocation.clearWatch(watch); clearInterval(timer); };
  }, [runId, on, speed, onProblem]);
}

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
  const [testText, setTestText] = useState("");
  const [sharing, setSharing] = useState(() => {
    try { return localStorage.getItem(`share-location:${run.run_id}`) === "1"; } catch { return false; }
  });
  const [shareProblem, setShareProblem] = useState("");
  const [confirmEnd, setConfirmEnd] = useState(false);

  const mon = run.monitor;
  const watched = WATCHED.includes(run.status);
  useAutoLocation(run.run_id, sharing && watched && !!mon, mon?.clock?.speed, setShareProblem);

  function toggleSharing(on) {
    setSharing(on);
    setShareProblem("");
    try { localStorage.setItem(`share-location:${run.run_id}`, on ? "1" : "0"); } catch { /* storage can be off */ }
  }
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
  const demoClock = mon.clock?.speed > 1;      // only then is the trip's clock different from the real one
  const pre = mon.precheck || {};
  const checks = [...(mon.checks || [])].reverse();

  return (
    <section className="panel run-monitor">
      <div className="run-monitor-head">
        <h3>{t("mon_title")}</h3>
        {mon.clock?.speed > 1 && <span className="run-demo">{t("mon_demo", { n: mon.clock.speed })}</span>}
      </div>
      {watched && clock && <p className="muted"><Clock size={14} /> {t("mon_tripClock")}: {show(clock, lang)}</p>}
      {watched && run.window?.arrival && (
        <p className="muted">{t("mon_window", { arrival: show(new Date(run.window.arrival), lang),
          end: show(new Date(mon.end_override || run.window.end), lang) })}</p>
      )}

      {watched && (
        <div className="run-monitor-actions run-end">
          {!confirmEnd ? (
            <button type="button" className="btn-go" disabled={!!busy} onClick={() => setConfirmEnd(true)}>{t("mon_end")}</button>
          ) : (
            <>
              <span>{t("mon_endSure")}</span>
              <button type="button" className="btn-go" disabled={!!busy}
                onClick={() => act("end", () => endTrip(run.run_id))}>{t("mon_endYes")}</button>
              <button type="button" disabled={!!busy} onClick={() => setConfirmEnd(false)}>{t("mon_endNo")}</button>
            </>
          )}
        </div>
      )}
      {mon.ended && <p><CheckCircle2 size={15} /> {t(`mon_ended_${mon.ended.via}`, { at: show(new Date(mon.ended.at), lang) })}</p>}
      {/* It stopped by itself (time limit, or the location shows they left): "we are still here" restarts it. */}
      {run.status === "done" && ["time_limit", "location"].includes(mon.ended?.via) && (
        <div className="run-monitor-actions">
          <button type="button" disabled={!!busy} onClick={() => act("keep", () => keepWatching(run.run_id))}>
            {t("mon_keepWatching")}
          </button>
        </div>
      )}

      {/* The pre-departure check shows only when the leader has to answer it (or has answered). */}
      {pre.sent_at && !pre.answer && watched && (
        <div className="run-monitor-actions">
          <span>{t("mon_precheckAsk")}</span>
          {["go", "delay", "cancel"].map((c) => (
            <button key={c} type="button" className={`btn-${c}`} disabled={!!busy}
              onClick={() => act(c, () => answerPrecheck(run.run_id, c))}>{t(`mon_choice_${c}`)}</button>
          ))}
        </div>
      )}
      {pre.answer && <p><CheckCircle2 size={15} /> {t(`mon_answer_${pre.answer}`)}</p>}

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
        <thead>
          <tr>
            <th>{t("mon_col_time")}</th>
            {demoClock && <th>{t("mon_col_tripTime")}</th>}
            <th>{t("mon_col_check")}</th>
            <th>{t("mon_col_rain")}</th>
            <th>{t("mon_col_warnings")}</th>
            <th>{t("mon_col_result")}</th>
          </tr>
        </thead>
        <tbody>
          {checks.slice(0, 6).map((c, i) => (
            <tr key={i}>
              <td>{show(new Date(c.at), lang)}</td>
              {demoClock && <td>{show(new Date(c.trip_time), lang)}</td>}
              <td>{t(`mon_reason_${c.reason}`)}</td>
              <td>{c.max_3h_mm != null ? t("live_mm", { n: c.max_3h_mm }) : "—"}</td>
              <td>{c.warnings_here}</td>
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
          <label className="run-share">
            <input type="checkbox" checked={sharing} onChange={(e) => toggleSharing(e.target.checked)} />
            <span>{t("mon_autoShare")}</span>
          </label>
          <p className="muted small">{t("mon_autoShareHelp")}</p>
          {shareProblem && <p className="run-problem"><AlertTriangle size={16} /> {t("mon_noGps")} ({shareProblem})</p>}
          {mon.location && <p className="muted">{t("mon_lastLocation", { lat: mon.location.lat, lon: mon.location.lon, s: t(`mon_src_${mon.location.source}`) })}</p>}
          <div className="run-monitor-actions">
            <button type="button" disabled={!!busy} onClick={gps}>{busy === "gps" ? t("sending") : t("mon_gps")}</button>
          </div>

          {demoClock && <>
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
          </>}
        </>
      )}
      {problem && <p className="run-problem"><AlertTriangle size={16} /> {problem}</p>}
    </section>
  );
}

export default MonitorPanel;
