// [wiring] New file: every call to the backend goes through here (docs/contract.md, section 7).
// While developing, the API runs at http://localhost:8000 (uvicorn) and these pages at :5173 (Vite).
// When hosted, the API and the pages share one address, so BASE is "".
const BASE = import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "http://localhost:8000" : "");

export class ApiError extends Error {
  constructor(status, detail) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail ?? status));
    this.status = status; // 0 = the server could not be reached
    this.detail = detail; // FastAPI's reason (for 422 it is a list of the wrong fields)
  }
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(BASE + path, { headers: { "Content-Type": "application/json" }, ...options });
  } catch {
    throw new ApiError(0, "network");
  }
  if (!response.ok) {
    let detail;
    try { detail = (await response.json()).detail; } catch { detail = response.statusText; }
    throw new ApiError(response.status, detail);
  }
  return response.json();
}

export const createTrip = (trip) => request("/api/trips", { method: "POST", body: JSON.stringify(trip) });
export const getRun = (runId) => request(`/api/runs/${encodeURIComponent(runId)}`);
export const sendDecision = (runId, decision) =>
  request(`/api/runs/${encodeURIComponent(runId)}/decision`, { method: "POST", body: JSON.stringify(decision) });
export const getLog = () => request("/api/log");
export const getOverview = () => request("/api/overview");
export const getWeather = (place) => request(`/api/weather?place=${encodeURIComponent(place)}`);
export const findPlace = (name) => request(`/api/place?q=${encodeURIComponent(name)}`);
export const briefingUrl = (runId) => `${BASE}/api/runs/${encodeURIComponent(runId)}/briefing.pdf`;

// Part 2: after the decision (monitoring)
const runUrl = (runId, rest) => `/api/runs/${encodeURIComponent(runId)}/${rest}`;
const post = (url, body) => request(url, { method: "POST", body: JSON.stringify(body ?? {}) });
export const sendLocation = (runId, where) => post(runUrl(runId, "location"), where);
export const sendTestWarning = (runId, text) => post(runUrl(runId, "test-warning"), { text });
export const ackAlert = (runId, n) => post(runUrl(runId, `alerts/${n}/ack`));
export const answerPrecheck = (runId, choice) => post(runUrl(runId, "precheck"), { choice });
export const endTrip = (runId) => post(runUrl(runId, "end-trip"));
export const keepWatching = (runId) => post(runUrl(runId, "keep-watching"));

// While the agent is in one of these statuses, the page asks again every 2 seconds.
export const WORKING = ["understanding", "planning", "running_tools", "acting"];
// While the trip is watched, the page asks again every 5 seconds.
export const WATCHED = ["scheduled", "monitoring"];

// The date and time boxes give "2026-12-17" and "09:00"; the API wants Amman time with its offset.
export const toDeparture = (date, time) => `${date}T${time}:00+03:00`;

// Risk levels 0-3 (docs/contract.md, section 2). Never "safe".
export const LEVEL_COLOURS = { 0: "#64748b", 1: "#22c55e", 2: "#f59e0b", 3: "#ef4444" };
