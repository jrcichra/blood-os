# docs/web.md — writing a page for this engine

This engine is not a browser vendor's engine: it is the page side the BloodOS
browser runs, on a ring-3 program and on the host reference. A page written for
it stands on the subset below. Where a feature is absent, the naming line says
so; absent features are not simulated.

## The DOM, CSS and JS that stand

* **DOM.** The parser (`kernel/html.blood`) and layout (`kernel/layout.blood`)
  handle documents, divs, paragraphs, spans, links, headings, tables and lists
  with the usual attributes (id, class, style, src, href). A script can read and
  write nodes through `document.getElementById`, `className`, `innerText`; the
  stand-in in `test/libs/standin.js` parses simple HTML, clones subtrees and
  reflects attributes, which is what the library round asked of it.
* **CSS.** `kernel/css.blood` stands `background` (solid, named colours,
  `linear-gradient(to <side>, ...)`), `border`, `margin`, `width`, `height` and
  the cascade of a style block. Nothing beyond that: no flexbox, no grid, no
  media queries, no pseudo-classes beyond what the parser names.
* **JS.** `kernel/js.blood` is the engine: prototypes (including
  `Function.prototype` so `.call`/`.apply`/`.bind` hang from no void), private
  `#` fields and methods with `#x in obj` as a brand check, computed class
  members, get/set before a computed key, `WeakMap`/`WeakSet` sharing the
  Map/Set storage, `for-in` over a full Expression, regexp with a raw NUL told
  apart from the end, async/await eager, host functions running at once at any
  depth through `bloodos.web.host_call` with `.Err(msg)` a catchable exception.
* **The three jQuery waves.** The jQuery family landed in three waves (see
  `NOTES-js.md`, round 8): (1) load-time checks on the stand-in — arrays in,
  sort/map/grep/merge/each/Deferred/parseJSON; (2) the whole toolchain once
  `Function.prototype` existed, so `.call`/`.apply`/`.bind` and dayjs's
  `startOf` stopped dying on undefined; (3) the stand-in's DOM reflect — parse
  simple HTML, clone subtrees, reflect attributes — which is all the load-time
  checks ask for. dayjs and htmx load and run in the same round.

## Naming what does not stand

* **No wall-clock timer and no animation frames.** There is no `setTimeout`
  loop that fires between frames and no `requestAnimationFrame`; a GIF's frames
  are the engine's only animation. A page whose look depends on a timer running
  is not deterministic here, and the compare cannot stand on it.
* **No live jQuery DOM manipulation beyond the stand-in.** The waves above are
  load-time and stand-in reflect; a page relying on jQuery mutating a live DOM
  the way node's jsdom does is beyond the engine.
* **No https.** It stands behind the connect race (below); a page fetched over
  https in the ring-3 browser does not load today.

## The budget, and the error line it stands

The window holds a room: the host reference spends 32 MiB, the ring-3 browser
spends 4 MiB (`set_room`). Layout holds several times the page, so
`load_at` refuses early: when `html.len() * 3 + 1 MiB` exceeds the room, the
window calls `fail_page` and **stands an error line on the page instead of
trapping mid parse**. The machine lives and keeps answering whatever page it is
given; `test/ring3budget.py` proves both halves (the line stood, by the
dark-pixel mean of the render, and the machine answering a follow-up).

## Running each yardstick

* **The web driver:** `sh test/web.sh` is the web yardstick (main's name); the
  prelude and the hostile walk beside it are `test/webprelude.sh` and
  `test/webhostile.sh`.
* **Load and speed:** `sh test/webload.sh`, `sh test/speed.sh` and
  `python3 test/heavy.py`. `webspeed.sh` does NOT exist — speed.sh and heavy.py
  are the load and speed yardsticks (speed.sh runs the tagged speed tests alone,
  nothing else beside them; heavy.py is the heavy load walk).
* **The ring-3 budget safety:** `python3 test/ring3budget.py` (machine yardstick,
  under 60 s).
* **The network for programs:** `python3 test/netprog.py` (points 2, 4 and 6,
  under 60 s, waiting for text).
* **The render compares:** `pngcmp.sh` and `vbisect.sh` are tools/ scripts that
  live OUTSIDE the repo, not in its tree; run them from tools/ (for example
  `sh <tools>/pngcmp.sh HOST.png RING3.png`). This tree's own driver over http is
  `test/httpyard.sh` (twice in one script).

## What does not work

* **The connect race.** The ring-3 browser's socket connect opens in some runs
  and times out in others on byte-identical arguments; the unit
  (`netsys_tests.blood`) proves the ordering in code is right, so the race is
  QEMU timing. It stays documented and untouched.
* **https behind it.** The https fetch is wired (tls12 over the `u_net_*` calls,
  the fixture CA, real RDRAND) but cannot complete until the connect settles.
* **The missing jQuery family** beyond the stand-in waves above.
* **The animation gap.** No timer, no animation frames; GIF frames only.

See `NOTES-js.md` for the engine's rounds and `NOTES-web.md` for the network
and render gaps as measured.