# Improve analysis result API

`GET /api/raiders/{raider_id}/improve/result?boss=<name>` — the stored state of one Improve analysis as
JSON, without starting or advancing one. Documented in full under `docs/api/raiders.md`; tested in
`tests/test_api_raiders.py`. The app's raider page builds its Improve tab from it
(`web/src/app/raider/improve/`, typed in `improve.model.ts`): the server renders no Improve markup (the
`_improve.html` fragment and the state route's `html` went on 2026-12-31).

The routes that start and follow an analysis stay in `app/routers/improve.py`:
`GET /raiders/{raider_id}/improve?boss=<name>` answers the tab's state alone — `{status, message,
updated_at, new_pulls}`, plus `start: true` hosted for a queued analysis nothing blocks — and
`POST /raiders/{raider_id}/improve` with JSON `{"boss": "<name>"}` starts or updates the analysis and
answers that state. Neither is a page, and neither carries the result: the app reads the JSON route above
once the state says `done`.
