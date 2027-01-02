# Guides

The **Guides** page teaches officers how to use the site, one guide per page: real captures of the page with
numbered circles, each circle explained under the picture in plain words for people who are not used to navigating
such sites. The owner's decisions of 2 January 2027:

- One page with a tab for every page of the menu that officers can open, plus one for the raider page. The
  admin-only pages (Officers, Watcher, Rule tester) get none.
- The pictures are taken from the app itself with a **made-up guild** (the repository is public), in dark mode
  only.
- The guides explain the site, not the game: no Warcraft terms are explained.
- A small **Guide** button at the top of each page opens that page's guide.

The page is at `/live/#/guides/<id>` ("Help" in the menu); `/live/#/guides` opens the first guide that is written.

## Where things live

| Path | What |
|---|---|
| `web/src/app/guides/topics.json` | The tabs, in order: `id`, the tab's word, the guide's `title`, and `written` |
| `web/src/app/guides/content/<id>.json` | A written guide: its `title`, `intro` and `blocks` |
| `web/public/guides/<id>/NN-<name>.webp` | Its pictures, served to the app at `/live/guides/<id>/` |
| `web/src/app/guides/guides.page.{ts,html,css}` | The page: the tabs, each picture with its circles, the explanations |
| `web/src/app/guides/guides.model.ts` | What a guide's file may hold; `readGuide` checks a file once, when the page's code loads |
| `web/src/app/guides/guide-link.component.ts` | The Guide button beside a page's title |
| `web/src/styles.css` | `--rr-guide-mark` and `--rr-guide-mark-ink`, a circle's two colours: the same in both themes, because the pictures are dark in both |
| `tests/test_guides.py`, `web/src/app/guides/guides.page.spec.ts` | The files, and the page |
| `scripts/dev/guides/` | The tools that take the pictures (below) |

## A guide's file

A guide is `id`, `title`, `intro` and `blocks`. Each block is one of:

- `paragraph`: `text`.
- `picture`: an optional `heading`, the `picture` (`file`, `alt`, `width`, `height`, `caption`, `markers`) and
  `items`. A marker is `n`, `x`, `y`: its place as a share (0 to 100) of the picture's width and height. The
  markers are numbered 1, 2, 3, and every one has its explanation: an item with the same `n`, a `title` and a
  `text`.
- `steps`: a `heading` and `steps`.
- `notes`: a `heading`, an optional `intro`, and `notes` of `title` and `text`: what the page can say, and what
  to do then.
- `quote`: words a window of the browser says, with an optional `after`.

The rules (AGENTS.md; the tests hold most of them): every text is plain, the app inserts no HTML; difficulties
are said by name; times are 24-hour; no Warcraft terms are explained; a picture is referred to by the number of
its heading ("picture 7"), so number the headings in order and let the text say "picture" only for parts that
have one.

A new guide is: its line in `topics.json` (with `written: true`), `content/<id>.json`, the file's import and one
entry in `GUIDES` (`guides.page.ts`), its pictures, and its counts in `guides.page.spec.ts`. A tab that is not
written is disabled and says "Not written yet"; its address shows a card that says so, with a link to what is
written.

## The page

- It loads when it is opened, and so do its pictures: nothing of the guides is in the app's first load.
- A circle and its explanation light each other. Resting the pointer on a circle also shows the explanation at the
  circle, in a small card; on a touch screen a tap does, and it stays until a tap elsewhere on the picture; with
  the keyboard it shows while the circle has the focus. Clicking a circle brings its explanation under the picture
  into view.
- "Open the picture full size" shows the capture alone, at its own size.
- A picture wider than the content is shown smaller; a narrower one keeps its own size (the sidebar close-up).
- The **Guide** button stands beside the page's title, in the page's title row (`.rr-title-row`,
  `web/src/app/shared/rr-common.css`); on a raider's page at the end of the name card's row of quiet links,
  because the card's corner holds the number tiles.

## Taking the pictures

The pictures are captures of the built app, served on this computer with answers from files: the real site and
Warcraft Logs are never asked, and the guild is invented.

1. Build the app: `cd web; npm run build`.
2. Once, write the answers: `uv run python scripts/dev/guides/preview_fixtures.py`. They land in the folder
   `raid-review-guides-preview/fixtures` of the system's temp folder, one folder per *state*. A state is one
   scene of a guide (`new`, `running`, `done`, `switches`, `waiting`, `signin`, `guild-missing`: the Ingest
   page's). The files are `<METHOD>__<path, slashes as underscores>.json`; a list in a file gives one answer per
   request; a `.delay` file makes an answer wait. A guide for another page adds what that page asks.
3. Serve: `uv run python scripts/dev/guides/preview_server.py`, then open `http://127.0.0.1:8765/live/`. Switch the
   state with `http://127.0.0.1:8765/__state?name=<state>`: it starts that state's answers over. The request log
   is at `/__log` (clear: `/__log?clear=1`): a question without an answer is listed there, and the page shows it
   as "Raid Review answered HTTP 404".
4. Capture, in the browser, in dark mode, with the window about 1900 px wide:
   - reload the page after switching state (the app asks its questions then);
   - set the size: `document.body.style.zoom = '1.5'` (1.3 to 1.6 for a whole page, 2 for the menu alone; the
     menu keeps its shape down to a 900 px window);
   - run `scripts/dev/guides/markers.js` in the page, and call `__cap({ crop, pad, right, marks })`: it answers
     the `crop` (the box to cut out of the screenshot) and each mark's `x` and `y`. Its comment says what a mark
     may point at (`gutter` between the menu and the page, `left`, `right`, `above`, `below`);
   - take the screenshot at once, without scrolling.
5. Cut: `uv run --with pillow python scripts/dev/guides/crop_pictures.py jobs.json` (a list of `src`, `box`,
   `dest`), into `web/public/guides/<id>/NN-<name>.webp`. Put each file's `width` and `height` in the guide file.
6. Rebuild, open the guide, and look at every picture: does each circle sit on the thing its explanation names?
   Judge that on the built guide, not on the raw capture: a position read from a screenshot can be some 25 px
   off. Then the contrast audit (`/dev/contrast_audit.js` is served by the preview) in both themes, and the two
   test files.

The Ingest guide's pictures:

| File | State | Zoom | Shows |
|---|---|---|---|
| `01-the-page-as-it-opens` | `new` | 1.37 | the page when no import is going on: 17 circles |
| `02-while-the-import-runs` | `running` | 1.35 | the panel, the menu's own panel, the list's statuses |
| `03-when-the-run-has-ended` | `done`, Ingest open | 1.6 | the result in the page's panel |
| `04-the-note-in-the-sidebar` | `done`, Dashboard open | 2 | the same result as the note under Ingest in the menu |
| `05-the-two-switches-on` | `switches` | 1.5 | live mode and auto-import on, with their lines |
| `06-waiting-for-warcraft-logs` | `waiting` | 1.5 | the points line and the red message |
| `07-sign-in-to-warcraft-logs` | `signin` | 1.5 | the card that stands in place of the rest |

## Status

Written: **Ingest** (2 January 2027, a draft for the owner's review). To write, one at a time after that review:
Start here, Dashboard, Bosses, Defensives, Mechanics, Guilds, Tiers, Raider page.
