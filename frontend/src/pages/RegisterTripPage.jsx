
import { useState } from "react";
import { useNavigate } from "react-router-dom"; // [wiring] added: open the run page after submitting
import { createTrip, toDeparture, ApiError } from "../api"; // [wiring] added: send the trip to the backend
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
  const handleChange = (e) => { setTrip({ ...trip, [e.target.name]: e.target.value }); };
  // [wiring] changed: the form is now sent to the backend (POST /api/trips) instead of console.log,
  // then the run page opens and shows the agent working. The leader's name stays on this page only:
  // the API does not take names (they must never reach the AI).
  const handleSubmit = async (e) => { e.preventDefault();if (!trip.startLocation.trim() || !trip.destination.trim()) {return;} 
                              if (trip.startLocation === trip.destination) {alert(t("differentLocations")); return;} 
                              setSending(true); setProblem("");
                              try {
                                const body = {
                                  goal: `${trip.startLocation} → ${trip.destination.trim()}`,
                                  start_point: trip.startLocation,
                                  destination: trip.destination.trim(),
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
              <select name="startLocation" value={trip.startLocation} onChange={handleChange} required > {/* [wiring] fixed: "require" → "required" */}
                  <option value="">{t("selectStartingLocation")}</option>
                  {locations.map((location) => ( <option key={location} value={location}>{t(`cities.${location}`)} </option> ))}
                </select>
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
            </label>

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
