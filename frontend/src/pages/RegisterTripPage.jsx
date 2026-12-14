
import { useState } from "react";
import { useNavigate } from "react-router-dom"; // [wiring] added: open the run page after submitting
import { createTrip, findPlace, toDeparture, ApiError } from "../api"; // [wiring] added: send the trip to the backend
import PlacePicker from "../components/PlacePicker"; // [wiring] added: pin the exact spot of the trip on a map
import { useRunText } from "./runTexts"; // [wiring] added: words for the new form parts
import { useTranslation } from "react-i18next"; 
import { MapPin, Users, User } from "lucide-react";
import "./RegisterTripPage.css";

function RegisterTripPage() {
  const { t } = useTranslation(); 
  const w = useRunText(); // [wiring] added
  const navigate = useNavigate(); // [wiring] added
  const [sending, setSending] = useState(false); // [wiring] added: disables the button while sending
  const [problem, setProblem] = useState(""); // [wiring] added: the server's reason if it refuses the trip
  const [trip, setTrip] = useState({ startLocation: "", destination: "", date: "", time: "", participants: "",emergencyEmail: "", leaderName: "", leaderEmail: "",tripType: "",
                          tripDescription: "", durationH: "", }); // [wiring] added durationH (trip length in hours)
  const [submitted, setSubmitted] = useState(false);
  // [wiring] added: exact places. startPoint = the phone's location [lat, lon] (instead of a name);
  // destPoint = the spot pinned on the map (a wadi name alone is a long line, not one place).
  const [startPoint, setStartPoint] = useState(null);
  const [destPoint, setDestPoint] = useState(null);
  const [showMap, setShowMap] = useState(false);
  const [mapFocus, setMapFocus] = useState(null);
  const [placeNote, setPlaceNote] = useState("");
  const [locating, setLocating] = useState(false);
  const handleChange = (e) => { setTrip({ ...trip, [e.target.name]: e.target.value });
                                if (e.target.name === "startLocation") setStartPoint(null); }; // [wiring] typing replaces the phone location
  // [wiring] added: the start point from the phone (GPS). Only sent to our server, never to the AI.
  const useMyLocation = () => {
    if (!navigator.geolocation) { setPlaceNote(w("form_noGps")); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { const point = [Number(p.coords.latitude.toFixed(5)), Number(p.coords.longitude.toFixed(5))];
               setStartPoint(point); setTrip((old) => ({ ...old, startLocation: w("form_myLocation") }));
               setPlaceNote(""); setLocating(false); },
      (err) => { setPlaceNote(`${w("form_noGps")} (${err.message})`); setLocating(false); },
      { enableHighAccuracy: true, timeout: 15000 });
  };
  // [wiring] added: show the typed destination on the map; the leader then clicks the exact spot.
  const showOnMap = async () => {
    setShowMap(true); setPlaceNote("");
    if (!trip.destination.trim()) return;
    try {
      const found = await findPlace(trip.destination.trim());
      setMapFocus([found.lat, found.lon]);
      setPlaceNote(w("form_foundHint", { name: found.name }));
    } catch (err) {
      setPlaceNote(w("form_notFound", { detail: err instanceof ApiError ? err.message : String(err) }));
    }
  };
  // [wiring] changed: the form is now sent to the backend (POST /api/trips) instead of console.log,
  // then the run page opens and shows the agent working. The leader's name stays on this page only:
  // the API does not take names (they must never reach the AI).
  const handleSubmit = async (e) => { e.preventDefault();if (!trip.startLocation.trim() || !trip.destination.trim()) {return;} 
                              if (trip.startLocation === trip.destination) {alert(t("differentLocations")); return;} 
                              setSending(true); setProblem("");
                              try {
                                const body = {
                                  goal: `${trip.startLocation} → ${trip.destination.trim()}`,
                                  start_point: startPoint ?? trip.startLocation.trim(), // [wiring] the phone location if used
                                  destination: trip.destination.trim(),
                                  destination_point: destPoint ?? undefined, // [wiring] the pinned spot, if any
                                  departure: toDeparture(trip.date, trip.time),
                                  group_size: Number(trip.participants),
                                  group_type: trip.tripType,
                                  leader_email: trip.leaderEmail.trim(),
                                  backup_email: trip.emergencyEmail.trim() || undefined,
                                  notes: trip.tripDescription.trim() || undefined,
                                  duration_h: trip.durationH ? Number(trip.durationH) : undefined,
                                };
                                const { run_id } = await createTrip(body);
                                setSubmitted(true);
                                navigate(`/runs/${run_id}`);
                              } catch (err) {
                                setProblem(w("form_error", { detail: err instanceof ApiError ? err.message : String(err) }));
                              } finally {
                                setSending(false);
                              }
                            };
  const today = new Date();
  const minDate = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`; 
  const locations = [ "Amman", "Zarqa", "Irbid", "Aqaba", "Petra", "Dead Sea", "Jerash", "Ajloun", "Madaba", "Karak",];
  // [wiring] added: suggested wadis for the destination box (the flood check needs the wadi itself, not a city)
  const wadis = ["Wadi Mujib", "Wadi Bin Hammad", "Wadi Hasa", "Wadi Zarqa Ma'in", "Wadi Ghuweir", "Wadi Numeira", "Wadi Shu'ayb", "Wadi Rum"];

  return (
    <main className="register-trip-page">
      <header className="register-trip-header">
        <h1>{t("registerTripTitle")}</h1>
        <p>{t("registerTripDescription")}</p>
      </header>

      <form className="register-trip-form" onSubmit={handleSubmit}>
       <div className="trip-form-grid">
        <section className="trip-form-section">
          <h2><MapPin size={20} /> {t("tripInformation")}</h2>

          <div className="trip-form-grid">
            <label>
              {t("startingLocation")}
              {/* [wiring] changed: any place (with city suggestions) or the phone's location, instead of a list of 10 cities */}
              <input name="startLocation" value={trip.startLocation} onChange={handleChange} required list="start-suggestions"
                placeholder={w("form_startHint")} maxLength={200} />
              <datalist id="start-suggestions">
                {locations.map((location) => (<option key={location} value={location}>{t(`cities.${location}`)}</option>))}
              </datalist>
              <span className="place-tools">
                <button type="button" onClick={useMyLocation} disabled={locating}>{locating ? w("form_locating") : w("form_useMyLocation")}</button>
                {startPoint && <span className="place-chosen">✓ {startPoint[0]}, {startPoint[1]}</span>}
              </span>
            </label>

            <label>
              {t("destination")}
              {/* [wiring] changed: a text box with suggestions instead of a city list, so the leader can name the wadi */}
              <input name="destination" value={trip.destination} onChange={handleChange} required list="destination-suggestions"
                placeholder={w("form_destinationHint")} maxLength={200} />
              <datalist id="destination-suggestions">
                {wadis.map((wadi) => (<option key={wadi} value={wadi} />))}
                {locations.map((location) => (<option key={location} value={location}>{t(`cities.${location}`)}</option>))}
              </datalist>
              <span className="place-hint">{w("form_pinHint")}</span>
            </label>

            {/* [wiring] added: pin the exact spot on a map (sent as destination_point; the name stays as the trip's title) */}
            <div style={{ gridColumn: "1 / -1" }}>
              <div className="place-tools">
                <button type="button" onClick={showOnMap}>{w("form_showOnMap")}</button>
                {destPoint && <span className="place-chosen">✓ {w("form_pinned", { lat: destPoint[0], lon: destPoint[1] })}</span>}
                {destPoint && <button type="button" onClick={() => setDestPoint(null)}>{w("form_clearPin")}</button>}
                {placeNote && <span className={placeNote.startsWith("✗") ? "place-problem" : ""}>{placeNote}</span>}
              </div>
              {showMap && <PlacePicker value={destPoint} onPick={setDestPoint} focus={mapFocus}
                mapLabel={w("form_mapPlain")} terrainLabel={w("form_mapTerrain")} />}
            </div>

            <label>
              {t("departureDate")}
              <input type="date" name="date" value={trip.date} 
                onChange={handleChange} min={minDate} required />
            </label>

            <label>
              {t("departureTime")}
              <input type="time" name="time" value={trip.time}
                onChange={handleChange} required />
            </label>

            {/* [wiring] added: trip length (optional; the API assumes 6 hours without it) */}
            <label>
              {w("form_duration")}
              <input type="number" name="durationH" value={trip.durationH} onChange={handleChange}
                min="0.5" max="72" step="0.5" placeholder={w("form_durationHint")} />
            </label>
          </div>
        </section>
        
        <section className="trip-form-section">
          <h2><MapPin size={20} /> {t("tripDetails")}</h2>

          <div className="trip-form-grid">
            <label> {t("tripType")}
              <select name="tripType" value={trip.tripType} onChange={handleChange} required >
                <option value="">{t("selectTripType")}</option>
                <option value="hiking">{t("hiking")}</option>
                <option value="tourism">{t("tourism")}</option>
                <option value="educational">{t("educational")}</option>
                <option value="other">{t("other")}</option>
              </select>
            </label>
        
            <label>
              {t("tripDescription")}
              <textarea name="tripDescription" value={trip.tripDescription} onChange={handleChange} 
              placeholder={t("tripDescriptionPlaceholder")} rows="3" maxLength={500} /> {/* [wiring] added maxLength: the API's limit */}
            </label>
          </div>
        </section>
         
        <section className="trip-form-section">
          <h2><Users size={20} /> {t("participants")}</h2>

          <label>
            {t("numberOfParticipants")}
            <input type="number" name="participants" min="1" step="1"
              value={trip.participants} onChange={handleChange}
              placeholder={t("participantsPlaceholder")} required />
          </label>
        
          <label>
           {t("emergencyEmail")}
           <input type="email" name="emergencyEmail" value={trip.emergencyEmail} onChange={handleChange}
            placeholder={t("emergencyEmailPlaceholder")} required />
          </label>
        </section>

        <section className="trip-form-section">
          <h2><User size={20} /> {t("groupLeaderInformation")}</h2>

          <div className="trip-form-grid">
            <label>
              {t("leaderName")}
              <input name="leaderName" value={trip.leaderName}
                onChange={handleChange} placeholder={t("leaderNamePlaceholder")} required />
            </label>

            <label>
              {t("leaderEmail")}
              <input type="email" name="leaderEmail" value={trip.leaderEmail}
                onChange={handleChange} placeholder={t("leaderEmailPlaceholder")} required />
            </label>
          </div>
        </section>
       </div>
        {problem && <p className="trip-error-message">{problem}</p>} {/* [wiring] added: why the server refused */}
        <button type="submit" className="register-trip-button" disabled={sending}> {/* [wiring] disabled while sending */}
          {sending ? w("form_sending") : t("submitTrip")}
        </button>
      </form>
      {submitted && ( <p className="trip-success-message"> {t("tripSubmitted")} </p> )}
    </main>
  );
}

export default RegisterTripPage;
