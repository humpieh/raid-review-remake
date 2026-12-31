# Improve analysis result API

`GET /api/raiders/{raider_id}/improve/result?boss=<name>` — the stored state of one Improve analysis as
JSON, without starting or advancing one. Documented in full under `docs/api/raiders.md`; tested in
`tests/test_api_raiders.py`.

The routes that start and follow an analysis stay in `app/routers/improve.py`:
`GET /raiders/{raider_id}/improve?boss=<name>` answers the same state with the rendered `html` of the
Improve fragment (`app/templates/_improve.html`), which the app's Improve tab inserts; `POST /raiders/{raider_id}/improve`
with JSON `{"boss": "<name>"}` starts or updates the analysis. Neither is a page: the server renders no
Improve page of its own.
