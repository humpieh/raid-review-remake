# Improve analysis result API

`GET /api/raiders/{raider_id}/improve/result?boss=<name>` — the stored state of one Improve analysis as
JSON, without starting or advancing one. Documented in full under `docs/api/raiders.md`; tested in
`tests/test_api_raiders.py`. The form/state routes that start and follow an analysis remain
`/raiders/{raider_id}/improve` in `app/routers/improve.py`.
