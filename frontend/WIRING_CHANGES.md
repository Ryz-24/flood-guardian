# Wiring changes

Changes made to connect the pages to the backend (branch `wiring`, Dec 2026).
In `.jsx` and `.css` files every change carries a `[wiring]` note on the line itself:
search the code for `[wiring]` to see them all. JSON files cannot hold comments, so their
changes are listed here.

## New files

| File | What it is |
| --- | --- |
| `src/api.js` | Every call to the backend (`createTrip`, `getRun`, `sendDecision`, `getLog`, `getOverview`, `getWeather`, `briefingUrl`) |
| `src/pages/RunPage.jsx`, `RunPage.css` | The live page of one agent run (`/runs/:runId`): plan, timeline, risk, map, decision, PDF |
| `src/components/RunMap.jsx` | The run's map: the six GeoJSON layers from the API |
| `src/pages/runTexts.js` | Arabic and English words for the new parts |

## Changed files

| File | Change |
| --- | --- |
| `src/App.jsx` | Route `/runs/:runId` → RunPage |
| `src/pages/RegisterTripPage.jsx` | Sends the form to `POST /api/trips` and opens the run page; destination is a text box with wadi suggestions; trip length box; `required` fix; 500-character limit; error message |
| `src/pages/RegisterTripPage.css` | Style of the error message |

## `src/i18n/en.json` and `src/i18n/ar.json`

Our rule: nothing is ever called "safe". Only these values changed (keys kept, so no code broke):

| Key | English before → after | Arabic before → after |
| --- | --- | --- |
| `safeRouteConfirmed` | Safe Route Confirmed → Route decision approved | تم تأكيد سلامة الطريق → تم اعتماد قرار المسار |
| `routeCurrentlySafe` | A recommended route is currently safe. → A route was approved after a risk check. | أحد المسارات الموصى بها آمن حالياً. → تم اعتماد مسار بعد فحص الخطر. |
| `filters.safe`, `risk.safe` | Safe → Low | آمن → منخفض |
| `safeRoute` | Safe Route → Low-risk route | مسار آمن → مسار منخفض الخطر |
| `unsafeRoute` | Unsafe Route → High-risk route | مسار غير آمن → مسار مرتفع الخطر |

## 14 Dec: exact places (approved by the team)

`RegisterTripPage.jsx` (each line marked `[wiring]`):
- Starting location: a text box with the city suggestions instead of the list of 10 cities, plus a
  "use my current location" button (the phone's GPS). Typing replaces the GPS point. The GPS point goes
  to our server only, never to the AI.
- Destination: under the box, a "pin the place on the map" button. It opens a small map (normal or
  terrain), jumps to the typed name, and the leader clicks the exact spot. The spot is sent as
  `destination_point`; the typed name stays as the trip's title.
- New files: `components/PlacePicker.jsx` and `PlacePicker.css` (the map). New words in `pages/runTexts.js`.
- Removed again: the "trip length" box (added by wiring earlier). Leaders rarely know it; the agent now
  works out when the group reaches the wadi from the driving time and watches until 5 hours after that.

## 15 Dec (approved by the team)
- `WeatherPage.jsx`: the place list now has all 12 governorates (each at its main city; Balqa at As-Salt),
  plus Petra and the Dead Sea. New names `cities.Balqa`, `cities.Mafraq`, `cities.Tafilah`, `cities.Maan` in
  `en.json` and `ar.json`; their points are in the backend's `CITIES` list.
- `RiskChart.jsx`: on the Risk Overview chart only, level 0 is labelled "No risk visible" / «لا يظهر خطر»
  (the team's choice). Everywhere else level 0 still reads "Not enough information".
- `WeatherPage.jsx`: "Feels like" shows "—" when the weather comes from the backup source (MET Norway has
  no "feels like"), instead of a wrong "0°C".

## 15 Dec, evening (approved by the team)
- `RegisterTripPage.jsx`: the departure date box now stops 15 days ahead (`max`), because rain forecasts
  don't reach further. Marked `[wiring] added`.
- `pages/runTexts.js`: a name for the new timeline line "plan choice" (Arabic and English).
