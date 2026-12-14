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
