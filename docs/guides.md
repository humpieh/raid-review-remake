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
| `web/public/guides/<id>/NN-<name>.webp` | Its pictures, served to the app at `/live/guides/<id>/`, each with a copy `NN-<name>@2x.webp` that holds two pixels per page pixel |
| `web/src/app/guides/guides.page.{ts,html,css}` | The page: the tabs, each picture with its circles, the explanations |
| `web/src/app/guides/guides.model.ts` | What a guide's file may hold; `readGuide` checks a file once, when the page's code loads; `denserFile` names a picture's copy |
| `web/src/app/guides/guide-link.component.ts` | The Guide button beside a page's title |
| `web/src/styles.css` | `--rr-guide-mark` and `--rr-guide-mark-ink`, a circle's two colours: the same in both themes, because the pictures are dark in both |
| `tests/test_guides.py`, `web/src/app/guides/guides.page.spec.ts` | The files, and the page |
| `scripts/dev/guides/` | The tools that take the pictures (below), and `shots/` with each guide's scenes |

## A guide's file

A guide is `id`, `title`, `intro` and `blocks`. Each block is one of:

- `paragraph`: `text`.
- `picture`: an optional `heading`, the `picture` (`file`, `alt`, `width`, `height`, `caption`, `markers`) and
  `items`. `width` and `height` are the file's own size. A marker is `n`, `x`, `y`: its place as a share (0 to
  100) of the picture's width and height. The markers are numbered 1, 2, 3, and every one has its explanation: an
  item with the same `n`, a `title` and a `text`.
- `steps`: a `heading` and `steps`.
- `notes`: a `heading`, an optional `intro`, and `notes` of `title` and `text`: what the page can say, and what
  to do then.
- `quote`: words a window of the browser says, with an optional `after`.

The rules (AGENTS.md; the tests hold most of them): every text is plain, the app inserts no HTML; difficulties
are said by name; times are 24-hour; no Warcraft terms are explained; a picture is referred to by the number of
its heading ("picture 7"), so number the headings in order and let the text say "picture" only for parts that
have one; a picture is no wider than the reading width, 1600 px, and its copy is there beside it.

A new guide is: its line in `topics.json` (with `written: true`), `content/<id>.json`, the file's import and one
entry in `GUIDES` (`guides.page.ts`), its pictures and their copies, and its counts in `guides.page.spec.ts`. A
tab that is not written is disabled and says "Not written yet"; its address shows a card that says so, with a
link to what is written.

## The page

- It loads when it is opened, and so do its pictures: nothing of the guides is in the app's first load.
- A circle and its explanation light each other. Resting the pointer on a circle also shows the explanation at the
  circle, in a small card; on a touch screen a tap does, and it stays until a tap elsewhere on the picture; with
  the keyboard it shows while the circle has the focus. Clicking a circle brings its explanation under the picture
  into view.
- A picture is shown at its own size, never wider. The content is wider than that in a window of about 1930 px or
  wider, which is what the pictures are made for: there a browser shows them pixel for pixel. A browser softens a
  picture it has to shrink, so a narrower window shows it a little softer; that cannot be helped.
- Each picture has a copy with two pixels per page pixel, named with the picture in its `srcset`. A browser takes
  the copy on a screen with dense pixels, so the picture is sharp there too.
- The picture's edge is a shadow, not a border: a border would make the picture two px narrower than its own
  size, and the browser would soften it.
- "Open the picture full size" shows the picture alone, at its own size.
- The **Guide** button stands beside the page's title, in the page's title row (`.rr-title-row`,
  `web/src/app/shared/rr-common.css`); on a raider's page at the end of the name card's row of quiet links,
  because the card's corner holds the number tiles.

## Taking the pictures

The pictures are captures of the built app, served on this computer with answers from files: the real site and
Warcraft Logs are never asked, and the guild is invented.

1. Build the app: `cd web; npm run build`.
2. Write the answers: `uv run python scripts/dev/guides/preview_fixtures.py`, again whenever it changes. They
   land in the folder `raid-review-guides-preview/fixtures` of the system's temp folder, one folder per *state*.
   A state is one scene of a guide (`new`, `running`, `done`, `switches`, `waiting`, `signin`, `guild-missing`: the
   Ingest page's; `start`: the Dashboard, full). The files are `<METHOD>__<path, slashes as underscores>.json`; a
   list in a file gives one answer per request; a `.delay` file makes an answer wait. A guide for another page
   adds what that page asks. The script takes the raid's boss names from the app itself, so run it with `uv`. The
   made-up guild has one set of numbers everywhere: what the sidebar's two difficulty buttons say is counted from
   the pulls the Dashboard counts.
3. Serve: `uv run python scripts/dev/guides/preview_server.py`, then open `http://127.0.0.1:8765/live/`. Switch the
   state with `http://127.0.0.1:8765/__state?name=<state>`: it starts that state's answers over. The request log
   is at `/__log` (clear: `/__log?clear=1`): a question without an answer is listed there, and the page shows it
   as "Raid Review answered HTTP 404". The page takes the zoom it is to be shown at:
   `http://127.0.0.1:8765/live/?zoom=1.1561#/ingest`. It comes with the desktop mark, so the app registers no
   service worker, and with the cookie question answered beforehand. A list's answers are counted per page: each
   page that opens gets its own mark, so a tab that is merely open (it asks the queue every 5 seconds) cannot
   take the answers a captured page is waiting for.
4. Say what each picture shows and where its circles go. A scene's line can name the box and the circles itself
   (`around`, `marks`: step 5 says how), and the tool finds their places and prints them: that is the way for a new
   picture. To find a box or a circle's place by hand instead (a cut that needs a certain shape, a circle to move),
   in a browser whose window is as wide as the scene's (`window` in its line of `shots/`, 1936 by 1246 by
   default), open the scene at its zoom, run `scripts/dev/guides/markers.js` in the page, and call
   `__cap({ crop, pad, right, marks })`: it answers the `crop` (the box, in the page's px at that zoom) and each
   circle's `x` and `y`. Its comment says what a circle may point at (`gutter` between the menu and the page,
   `left`, `right`, `above`, `below`). The Ingest guide's circles were placed and tuned that way.
5. Capture: `uv run --with pillow --with websocket-client python scripts/dev/guides/capture_pictures.py
   scripts/dev/guides/shots/<id>.json`. Numbers after the file limit the run to the pictures whose names start so
   (`03 07`): to take one again. Each line of that file names a scene: the preview's `state`; the app's `page`
   (what stands after the `#`); the `zoom`; the browser's `window` in px when it is not 1936 by 1246; a text the
   page must show before the capture (`until`, as the page shows it: a label it prints in capitals is capitals) and
   one it must have stopped showing (`gone`); the `settle` time in
   milliseconds after that (1500 by default); the box, either given (`box`, in the page's px at that zoom) or found
   (`around`: the selectors of the elements it is grown around; `from`: a point to include; `pad`: the px around
   them, and `padBottom`: another number at the bottom; `rightEl`: an element whose right edge it reaches;
   `extraRight`: px more on the right); `marks`, the
   circles to place (`n` and what each one points at, as in step 4: the tool prints every circle's place as a share
   of the box, ready for the guide file's markers, and names a circle that points at nothing); and the `dest` of
   the picture, from the repository's root.
   The tool opens the computer's Chrome or Edge without a window, speaks to it through its DevTools
   protocol (the way Chrome DevTools MCP does), and takes a scene when its page shows what it is there for, not
   after a fixed time: the command line's own screenshot fires on a clock, and gave empty pages here. It writes
   two files per scene: the picture, and its `@2x` copy. Put the picture's `width` and `height` (the box) in the
   guide file.
6. Keep each picture within the reading width, 1600 px. A browser softens whatever it has to shrink, and on
   2 January 2027 the owner found the text slightly blurry: the pictures were about 1,900 px wide and were shown
   in 1,620. A sharper file does not help there (measured: a file with two pixels per page pixel, shown at the
   same width, is as soft); only not shrinking it does. A whole page is wider than 1600 px at a zoom that makes
   its text readable, and the page's layout depends on the width it is given in its own px (the window's width
   divided by the zoom). So a wide scene keeps its layout, and every circle's place (the places are shares), when
   it is taken at a lower zoom in a narrower window: the new zoom is the old one times 1600 divided by the old
   box's width; the new window's width is 1936 times the new zoom divided by the old one; the box's width
   becomes 1600 and its height is scaled by the same factor. The text in the picture is then about 2% smaller
   than it looked when the wider picture was shrunk. The Ingest guide's scenes 1, 2, 3 and 6 were taken again
   that way on 2 January 2027, and no circle moved. The same four were taken once more that day, after the
   made-up guild's two difficulty buttons came to be counted from its own pulls (they now say Heroic 31 and
   Mythic 140, as the Dashboard counts); no circle moved.
7. Rebuild, open the guide, and look at every picture: does each circle sit on the thing its explanation names?
   Judge that on the built guide, not on the raw capture: a position read from a screenshot can be some 25 px
   off. Then the contrast audit (`/dev/contrast_audit.js` is served by the preview) in both themes, and the two
   test files.

The Ingest guide's pictures (their scenes are in `scripts/dev/guides/shots/ingest.json`):

| File | State | Zoom (window) | Own size | Shows |
|---|---|---|---|---|
| `01-the-page-as-it-opens` | `new` | 1.1561 (1633) | 1600 × 1019 | the page when no import is going on: 17 circles |
| `02-while-the-import-runs` | `running` | 1.1262 (1615) | 1600 × 989 | the panel, the menu's own panel, the list's statuses |
| `03-when-the-run-has-ended` | `done`, Ingest open | 1.3347 (1615) | 1600 × 962 | the result in the page's panel |
| `04-the-note-in-the-sidebar` | `done`, Dashboard open | 2 (1936) | 500 × 451 | the same result as the note under Ingest in the menu |
| `05-the-two-switches-on` | `switches` | 1.5 (1936) | 1579 × 398 | live mode and auto-import on, with their lines |
| `06-waiting-for-warcraft-logs` | `waiting` | 1.2513 (1615) | 1600 × 239 | the points line and the red message |
| `07-sign-in-to-warcraft-logs` | `signin` | 1.5 (1936) | 1579 × 277 | the card that stands in place of the rest |

The Start here guide's pictures (`scripts/dev/guides/shots/start.json`; their boxes and their circles' places are
found by the tool, from what each scene names):

| File | State | Zoom (window) | Own size | Shows |
|---|---|---|---|---|
| `01-the-site-as-it-opens` | `start` | 1.1561 (1633) | 1600 × 1246 | the Dashboard with the menu: 9 circles |
| `02-the-menu-upper-part` | `start` | 2 (1936 × 2400) | 534 × 751 | the name, the guild, the difficulty, Analyse and its four pages: 8 |
| `03-the-menu-data-and-help` | `start` | 2 (1936 × 2400) | 534 × 592 | Data with its three pages, Help with Guides, Copy page: 6 |
| `04-the-bottom-of-the-menu` | `start` | 2 (1936 × 1660) | 534 × 225 | the switch, the name, Password and Sign out: 3 |
| `05-the-filters-above-a-page` | `start` | 1.6 (1936) | 1299 × 171 | the four filters: 4 |

A close-up of the menu is taken in a taller window, so that the whole menu is on it; its box is found from the
elements it is to show (`around`) and widened 60 px past the menu's edge (`extraRight`), where its circles stand
(`gutter`). The switch and the account sit at the bottom of the window, far below the pages, so they have a picture
of their own, in a window just tall enough to keep them near the rest. A circle is not placed at the right edge of a
wide picture, where its explanation would have no room beside what it points at. The circles of a whole page are
numbered from the top down, as the eye reads.

## Status

Written: **Ingest** (2 January 2027, a draft the owner took as approved) and **Start here** (2 January 2027). To
write, one at a time: Dashboard, Bosses, Defensives, Mechanics, Guilds, Tiers, Raider page.
