// [wiring] New file: the real data behind the Dashboard, the Live map and the Weather page.
// useOverview() asks /api/overview every 30 s; useWeather(place) asks /api/weather when the place changes.
import { useEffect, useState } from "react";
import { getOverview, getWeather } from "./api";

export function useOverview(everyMs = 30000) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let stopped = false;
    let timer;
    async function load() {
      try {
        const fresh = await getOverview();
        if (!stopped) { setData(fresh); setError(null); }
      } catch (err) {
        if (!stopped) setError(err);
      } finally {
        if (!stopped) timer = setTimeout(load, everyMs);
      }
    }
    load();
    return () => { stopped = true; clearTimeout(timer); };
  }, [everyMs]);
  return { data, error };
}

export function useWeather(place) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let stopped = false;
    getWeather(place)
      .then((fresh) => { if (!stopped) { setData(fresh); setError(null); } })
      .catch((err) => { if (!stopped) setError(err); });
    return () => { stopped = true; };
  }, [place]);
  return { data: data?.place === place ? data : null, error };
}

// The trips of /api/overview in the shape the Live map draws: one dot per trip with a known position.
export const mapTrips = (trips = []) =>
  trips.filter((t) => t.position).map((t) => ({
    id: t.run_id, name: t.goal, destination: t.destination, level: t.level,
    participants: t.group_size ?? 0, position: t.position, status: t.status, departure: t.departure,
  }));

// WMO weather codes → the condition words the pages already have in ar.json / en.json.
export function conditionKey(code) {
  if (code == null) return null;
  if (code <= 1) return "sunny";
  if (code === 2) return "partlyCloudy";
  if (code === 3 || code === 45 || code === 48) return "cloudy";
  return "rainy";
}

const locale = (lang) => (lang === "ar" ? "ar-JO" : "en-GB");
export const dayName = (date, lang) => new Date(`${date}T12:00:00`).toLocaleDateString(locale(lang), { weekday: "long" });
export const shortTime = (iso, lang) =>
  iso ? new Date(iso).toLocaleString(locale(lang), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
