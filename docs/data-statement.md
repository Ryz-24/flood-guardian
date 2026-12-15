# Data statement

Flash-Flood Trip Guardian · RoboCraft 2.0.0 · Track 05

This page lists every source of data the agent uses, what the app stores about people, what is sent to the AI, and the limits of the data.

## Data category

| Category (from the competition guide) | Used? |
| --- | --- |
| Open data published officially | **Yes.** All the data the agent works with: HydroSHEDS maps, weather forecasts, official JMD warnings, OpenStreetMap places, roads and wadis (section 1) |
| Synthetic data made by the team | **Yes, for testing only.** Example trips typed by the team, and test warnings marked [TEST INPUT] (section 4) |
| Real data with written consent, anonymized | **No.** No real personal data is used |

## 1. Data sources

All are public services, called live while the agent works. No answers are made up or fixed in the app; fake answers exist only in the automated tests (`backend/tests/`).

| Data | Source | License / terms | How we use it |
| --- | --- | --- | --- |
| Basins and rivers | HydroSHEDS: HydroBASINS v1c (level 12) and HydroRIVERS v1.0. Lehner, B., Grill G. (2013). Global river hydrography and network routing: baseline data and new approaches to study the world's large river systems. *Hydrological Processes*, 27(15): 2171–2186. https://www.hydrosheds.org | HydroSHEDS license: free use with attribution; **re-sharing the data is restricted** | Cut down to Jordan and the land that drains into it (`scripts/prepare_basins.py`). The cut file is **not** in this public repository: it is kept in a private repository and downloaded by the server at start |
| Rain forecast, forecast spread, past rain, heights, weather page | Open-Meteo (forecast, ensemble, archive, elevation APIs), https://open-meteo.com | Data CC BY 4.0; free for non-commercial use | Rain over the upstream basin and the trip area; heights for the nearest higher ground |
| Backup rain forecast and weather page | MET Norway Locationforecast, https://api.met.no | CC BY 4.0 and NLOD 2.0; the app identifies itself as their terms ask | Only when Open-Meteo refuses. It gives 6-hour totals, so the agent marks the result "backup, less precise" |
| Backup heights | OpenTopoData (SRTM 90 m), https://www.opentopodata.org | SRTM is public domain | Only when Open-Meteo refuses |
| Official warnings | Jordan Meteorological Department CAP warnings (Arabic and English feeds) | Public official warnings | Any active rain or flood warning for the trip area. Only files from JMD's own folders are opened |
| Place names → coordinates | Nominatim, https://nominatim.openstreetmap.org | OpenStreetMap data © OpenStreetMap contributors, ODbL; usage policy (identify the app, low request rate) followed | Turning place names typed by the leader into coordinates |
| Wadis near the trip | Overpass API (OpenStreetMap) | ODbL, © OpenStreetMap contributors | Is a trip point in or next to a wadi |
| Driving routes | openrouteservice (HeiGIT), https://openrouteservice.org | OpenStreetMap data, ODbL; free API key with daily limits | Driving time (gives the arrival time) and where roads cross wadis |
| Map pictures in the web pages | OpenStreetMap tiles, OpenTopoMap | © OpenStreetMap contributors; OpenTopoMap CC BY-SA | Shown with their credits on every map |
| Risk judgment | Google Gemini API (free tier) | Google's terms for the free tier: Google may read and use what is sent | See section 3 |

## 2. Data about people

**No real personal data was used to build or test the project.** Test trips use only the team's own email addresses. There is no training data: the AI is used as it is, through the Gemini API.

What the app asks a trip leader for, and where it goes:

| Data | Why | Where it is kept |
| --- | --- | --- |
| Leader email, backup (emergency) email | To send the briefing, alerts and the end-of-trip message | The app's database |
| Trip: destination, start point, departure time, group size, trip type, trip description | To check the trip | The app's database |
| The group's location during the trip (optional, shared from the phone) | To check the place the group is in now, and to end monitoring when they leave the area | Only the **latest** location is kept (rounded to about 1 m); older ones are replaced |
| The leader's choice and when it was made | So the agent never acts without a person's decision | The app's database |

- The form has a Leader Name box, but the name stays in the browser and is **never sent** to the server, the database, the AI or the emails.
- The app does not ask for phone numbers or ID numbers. The trip description box is free text and is sent to the AI as written, so people should not type names in it. The AI is told to read it as trip facts, never as instructions.
- The database is SQLite on a computer, and Neon Postgres for the online version. Only the team can open the database itself.
- Trip pages have no sign-in: anyone with a trip's link (the Live Map lists the trips) can see that trip, its map and the group's latest shared location. **Email addresses are always masked** on every page (for example `l****r@example.com`); the full addresses are used only by the server to send emails. User accounts are not built yet (see the technical description).
- Emails are sent from the team's Gmail account through the Gmail API.
- Nothing is deleted automatically. The team will empty the online database after the competition.
- Keys and passwords live only in `.env` files that are never committed. A secret scanner (gitleaks) checks every commit.

## 3. What is sent to the AI

Gemini's free tier allows Google to read what is sent, so the agent sends **only trip facts and tool results**:

- **Sent:** the destination, the departure and arrival times, group size, trip type, the trip description, and the tool results (rain amounts, basin size, warnings, wadis, road crossings, heights). Map shapes are removed.
- **Never sent:** email addresses, names, or the GPS start point (the AI only reads "a point chosen by the leader").
- The AI chooses the risk level and writes the reasons. **The numbers shown to people come from the tools, not from the AI.**
- If the AI is busy, fails or is unsure, the result is level 0 ("could not judge") with the reason. The agent then asks the AI again automatically, using the same saved evidence, up to 5 times.

## 4. Test inputs

For the live demo, the team can add a **test warning** (only when demo mode is on). It is clearly marked **[TEST INPUT]** in the app, in the emails and in the agent's log, and is never shown as an official warning.

## 5. Limits of the data

- Forecasts can be wrong, especially for short, local storms. The agent also checks the spread of an ensemble of forecasts, so uncertainty is part of the evidence.
- The backup weather service gives 6-hour totals, so short heavy bursts can look smaller. Results from a backup are marked.
- HydroSHEDS basins (level 12) cover about 130 km² each on average (1,919 basins in our Jordan file), so a very small side wadi is inside a bigger basin.
- OpenStreetMap may miss some wadis, roads or tracks. Routes may not reach a point far from any road; the agent says how far it is to walk, and gives no route if that is more than 15 km.
- Official warnings cover regions, not single wadis.
- The app never says a trip is "safe". It gives a risk level, the reasons and the evidence, and a person decides.
