
import { useState } from "react";
import { useTranslation } from "react-i18next"; 
import { MapPin, Users, User } from "lucide-react";
import "./RegisterTripPage.css";

function RegisterTripPage() {
  const { t } = useTranslation(); 
  const [trip, setTrip] = useState({ startLocation: "", destination: "", date: "", time: "", participants: "",emergencyEmail: "", leaderName: "", leaderEmail: "",tripType: "",
                          tripDescription: "", });
  const [submitted, setSubmitted] = useState(false);
  const handleChange = (e) => { setTrip({ ...trip, [e.target.name]: e.target.value }); };
  const handleSubmit = (e) => { e.preventDefault();if (!trip.startLocation.trim() || !trip.destination.trim()) {return;} 
                              console.log("Trip details:", trip);if (trip.startLocation === trip.destination) {alert(t("differentLocations")); return;} 
                              setSubmitted(true);  };
  const today = new Date();
  const minDate = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`; 
  const locations = [ "Amman", "Zarqa", "Irbid", "Aqaba", "Petra", "Dead Sea", "Jerash", "Ajloun", "Madaba", "Karak",];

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
              <select name="startLocation" value={trip.startLocation} onChange={handleChange} require >
                  <option value="">{t("selectStartingLocation")}</option>
                  {locations.map((location) => ( <option key={location} value={location}>{t(`cities.${location}`)} </option> ))}
                </select>
            </label>

            <label>
              {t("destination")}
              <select name="destination" value={trip.destination} onChange={handleChange} require >
                  <option value="">{t("selectDestination")}</option>
                  {locations.map((location) => (<option key={location} value={location}>{t(`cities.${location}`)}</option>))}
              </select>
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
              placeholder={t("tripDescriptionPlaceholder")} rows="3" />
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
        <button type="submit" className="register-trip-button">
          {t("submitTrip")}
        </button>
      </form>
      {submitted && ( <p className="trip-success-message"> {t("tripSubmitted")} </p> )}
    </main>
  );
}

export default RegisterTripPage;
