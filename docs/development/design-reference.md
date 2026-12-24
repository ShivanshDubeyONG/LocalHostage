# Design reference

## Current look (after the frontend redesign that followed Phase 10)

This section wins where it disagrees with the Phase 10 notes below, which are kept for history.

- Paper is pale sage, ink and actions are deep green, olive is only for the drawn name. Green that means "verified"
  has its own token (`--verified`). States are ink on tinted paper, never a loud fill: forest on pale sage for a pass, rust
  on clay for a fail, ochre with a dashed edge for blocked or incomplete. Each stamp also has its own small shape.
- Local is always solid, live is always hollow: the drawn name and the dots over the Requests and Steps columns.
- A run's page is for reading, not for show. The header is small and the same on every tab: the project and the route (without its
  query) or the name of the flow, the verdict, then in one small line the kind of run, when it ran and both hosts, and the two exports
  as plain links on the right. The report carries the dashed "Private evidence" tag, the summary says "No URLs or page text".
- All four tabs are built alike (`.tab-panel` in run.css): a lead, which is an h2 and one line of facts, then h3 groups, with every
  table on the same `.sheet` with the same columns. Everything starts at the same left edge, and the header, the tabs and the lead stay
  where they are from tab to tab. A tab does not repeat what another one says: the outcome is on Overview, the exact record on the others.
- Overview has one order: verdict, what happened, both statuses, what was covered, the button, the answers, Private evidence, then
  the table. A clean check of one page has no table, since it would only repeat two equal statuses.
- The result says what happened in the words of the evidence: "Live returned HTTP 500", the exact browser error, "Local did not
  open: connection refused", or what a pass covered. One filled button goes to the step, request or console it was recorded
  in. Under it are up to three short lines: "Look first" (one place to open, with the method, path, time and request id a log can be
  searched for), "Not known" (what the evidence cannot tell) and "Verify the fix". A blocked or incomplete run says what is
  missing, a Quick Check that passed says what it did not check. A value that was not recorded is left out with its label. A
  cause is never named, and a check that could only list guesses gets no "Look first". Full URLs, times, request ids and code
  snippets are under Private evidence, closed until it is asked for.
- Two records are called the same event only when the run allows one reading: the same request, the same host, or the only answer
  with that status. Everything else stays its own finding. A browser error is "On both sides", "Only on live" or "Cannot be compared".
- The table has a row per step and one per browser error, with Local and Live side by side in the same type. Only the row the
  result is about is tinted: clay for a fail, ochre for blocked or incomplete. "Not logged" and "Cannot be compared" are different
  words, because a side that stopped at step 1 never ran the page's scripts. Quiet stretches of a long flow and quiet variants are
  one row. On a phone Local and Live stand under the step with their own labels. The full step list stays in Steps & Console.
- Type has three jobs. Display is a condensed bold system face for the wordmark, and page headings:
  Bahnschrift on Windows, then DIN Condensed, Avenir Next Condensed, Roboto Condensed, Liberation Sans Narrow, Arial Narrow.
  Interface is the system sans for everything one reads or presses. Evidence is mono, for URLs, ids and code. Bahnschrift needs
  `font-stretch: 75%`, and the `font:` shorthand resets it, so display text is set in one rule in base.css.
- Sizes, row height, panel padding, rules and surfaces are tokens in base.css.
- Depth has three steps, all in the page's own sage and forest: the page with a fine grain, sheets a little lighter with a soft
  shadow (lists, the comparison of a run), and the comparison form as a raised tray. The grain is only on the page background,
  never on anything that moves, and nothing that moves has a blur: both cost frames on a freshly opened browser.
- The stage on New check is the name as a comparison: LOCAL with HOSTAGE stepped in under it, drawn twice. On the left it is
  local, solid olive on paper; on the right live, pale hatched outlines on green up to the edge of the window. At rest the edge
  runs down the stem of the T. One live letter has come loose from its dashed outline, in clay: that is what the tool looks for.
  The stage is decoration, hidden from the accessibility tree. The live side is a window that lies over the local one; `--at` in
  workbench.css says how far it is pushed to the right, and it carries a light copy of the heading for when it covers it.
- The stage does not react to the pointer or to the form. That was tried and felt sticky. On the page of a run in progress it
  goes to the side that is running, once per phase, and no letter is loose, because there is no result yet. A run that stopped with
  an error has something to read instead, so there the stage is gone.
- The comparison form is one raised tray: four cells and the button, the URLs widest. Below 78rem it has two rows, URLs first.
  On a phone the form comes before the name. The waiting page has the same panel in the same place, with the project and the route
  above it and one status under it (`.run-status`): a sentence, the time, and a bar for each stage. There is no percentage, because none is known.
- Every list of runs is one grid, on New check, in History and for the demo runs: two lines to a row, all rows equally high, what
  stands on one line shares a baseline. First line: the check, its verdict, what happened, when. Second line, small: the kind of run and its address,
  the next fact, Use targets. Runs are put together by project: New check has one row for each, which unfolds to its checks one step
  in on the same columns (chevron down); History has a section for each. The project or the name of the list stands in the margin, so the columns of both pages match. On a phone
  the check and its verdict come first, then what happened and when.
- A title is a name, never a link: "Hotels" for /hotels/?location=Goa&guests=2, "Rooms / Deluxe suite" for a deeper page, "Front page"
  for "/", or the name of the flow. The address under it has the path, the first query value, "+3" for the rest and the live host,
  on one line that may be cut at the host. A flow nobody named is "Example flow" or "Unnamed flow". What happened is said the way
  the run's own page says it. Seconds only appear where two rows would read the same, and a year only when it is not this one.
- A window that is wide but not high (up to 46rem) gets a lower drawing of the same name, so the whole form is on the first screen.
- An example in an empty field is sans and starts with "e.g."; a value is mono. A message about a field stands in its cell.
- In a list the verdict is a plain word with a small coloured mark (`.outcome`), a different shape for each verdict. The boxed
  stamp (`.verdict`) is only at the top of a run, small, and of its report.
- A row that opens something is one link with a chevron at its end. Rows, navigation and tabs answer the pointer with a quiet
  surface and a press with a darker one, never an underline, and do not move; the current page and tab keep that surface.
  A second link in such a row (Use targets) is small and underlined and has its own focus ring.
  Focus outlines the whole row, from edge to edge of its sheet. Links inside a sentence are underlined.
- Labels are sentence case. No side stripes, no uppercase labels. A list is one sheet; its rows are not cards.
- The mark is a startled little terminal (`_brand.html.j2`). It is only in the top bar and the icon of the page.
- Motion happens once and stops, 2.6 seconds in all: the letters rise out of their baselines, LOCAL first; the live side slides
  over the whole name; the loose letter slips; the live side goes back to its place. The letters and the live side move by
  transform only. The form stands still and works from the first frame. The entrance waits for the first painted frames, because an animation clock
  starts before a freshly opened browser has drawn anything (see the comment in workbench.css). It does not play after a form
  error or when the form was filled from an earlier run. No bounce, no scripts. Under `prefers-reduced-motion: reduce` everything is in place at once. Only the bar of the
  stage that is running loops.

- The public showcase (`showcase/`) uses the same templates and sheets. Its front page and the Save a flow guide have a layout of their own:
  the name on one line (two on phones, `_stage.html.j2`), the sentence under it on the local side, the Windows download (solid) and the demo (outlined) on the live
  side, all on a 1366 x 650 screen. Then the two recorded screenshots as equal halves, then "Your first check": three steps, each beside a screenshot of the published ZIP. A privacy page has the plain layout of the guide. The guide has each step beside its
  example, or above it on phones. Times and exception text stay in the reports. In the recorded runs it replaces only what needs the server: the navigation (the two runs), the exports (the "Recorded demo"
  tag) and the retest form. Its own rules are in `showcase/showcase.css`.

## Phase 10 notes

Phase 10 borrows the layout and graphic principles of the author's SecondLook frontend. The loop cannot read
outside this repo, so this note records what those files do. It describes principles; do not copy SecondLook
code, copy text, icons or its web fonts.

Source: https://github.com/ShivanshDubeyONG/SecondLook/tree/0122221/frontend/src (read from a local checkout
whose `frontend/src` is identical to commit 0122221).

## Files and what to take from each

- `App.module.css`: the "poster" layout. A 12-column split, 7fr for the headline and the working input on the
  left and 5fr for a tall illustration plate on the right (`grid-template-areas: "head art" "main art"`). The
  gap is `clamp(2rem, 4.5vw, 5rem)`. The input block sits under a 2px ink top rule. On wide screens the plate
  runs off the right page edge. At 64rem and below it stacks headline, then input, then plate; the drawing
  keeps a reading size (max about 35rem) instead of growing. There is one short mono caption under the plate.
- `styles/global.css`: the token system.
  - Paper theme: paper `#efe7d7`, surface `#f6f0e4`, ink `#121c33`, ink-2 `#394158`, ink-3 `#565e6e`, rule
    `#d3c8b2`, rule-strong `#9f927a`. Accent ("measure") `#1f56c9`, with tints of it at 6–30% alpha.
  - Color by role. Ink and paper are the foundation, and one blue family is the routine accent for selection,
    data and focus. One coral-orange (`#b5380a` on paper) is reserved for high severity and failure; neutral
    states are told apart by shape, not by a third color. No blur, glass, glow, gradients or texture.
  - "Plates" are planes printed in the opposite tone (navy `#13203a` with cream ink) that remap every token
    inside them, so a drawing needs no special cases.
  - Line roles: 1px hairlines for lists, 2px strong rules for section dividers and frames, 3px heavy rules
    rarely. Every line connects, divides, contains, encodes data or shows interaction. Radius 2–4px.
  - Type: a condensed, heavy display face for headlines (weight 800, line-height about 0.86, slightly negative
    tracking); `.tag` labels are mono, uppercase, 0.08em tracking, never below 12px; `.mono` values are tabular.
  - Spacing scale 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4.5rem. Target size 44px. Easing `cubic-bezier(0.16,1,0.3,1)`,
    durations 160ms and 380ms.
  - Buttons: primary is a solid ink block with paper text; quiet is a hairline outline.
- `components/QuestionForm.module.css`: the input as an instrument. A 2px ink frame holds the field, and the
  submit control is a solid block attached to its right edge with a 2px divider. A 1px second frame sits 7px down
  and right behind it, out of register. A 3px accent rule draws along the bottom edge while the frame has
  focus (`:focus-within`, scaleX transition). Labels are mono uppercase tags. Visible focus outlines use their
  own color.
- `views/ResultsHero.tsx`: one dominant figure, not a grid of equal cards. One large value with its scope
  sentence, then two subordinate values beside it, then a separate band. Every value comes from real data,
  and nothing is typed in by hand. Bars draw once on entry and appear at their final width under reduced motion.
- `graphics/Convergence.tsx`: an inline SVG built only from the result's own data (nodes for samples and
  groups, curved paths between them). It uses hairline strokes and highlights the selected path in the accent
  with a heavier stroke. It is `aria-hidden` because the lists beside it carry the meaning.

## How this maps onto LocalHostage

- Theme: one light "paper and ink" theme. Translate the measure blue into a deeper mineral blue for
  LocalHostage's own accent. Keep orange for fail or high only; blocked and incomplete use a neutral or amber
  treatment told apart by shape or line style, never green.
- Fonts: system stacks only. The CSP is `default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:`, so
  web fonts and external stylesheets are blocked. For display type use a heavy weight of a system face
  (for example "Segoe UI Variable Display", system-ui), and for evidence use ui-monospace, "Cascadia Mono", Consolas.
- No scripts. Disclosure, tabs and selection use links, anchors, `:target`, `<details>` and `:focus-within`.
- Illustrations: original inline SVG or CSS. A schematic of "local vs live" on New Check must be captioned as
  illustrative and must not look like a run result. Graphics on run pages are drawn only from recorded data.
- Motion: subtle, only where it reveals a comparison or selection, and switched off under
  `prefers-reduced-motion: reduce`.
- The standalone `report.html` stays offline and self-contained (inline CSS, no network).
