# Design reference

## Current look (after the frontend redesign that followed Phase 10)

This section wins where it disagrees with the Phase 10 notes below, which are kept for history.

- Paper is pale sage, ink and actions are deep green, olive is only for the drawn name. Green that means "verified"
  has its own token (`--verified`). States are ink on tinted paper, never a loud fill: forest on pale sage for a pass, rust
  on clay for a fail, ochre with a dashed edge for blocked or incomplete. Each stamp also has its own small shape.
- Local is always solid, live is always hollow: line, step marker and legend. On a run's page two lines run side by side
  and live turns away only where a finding's evidence says so.
- The name is composed: LOCAL with HOSTAGE stepped in under it, the heading in the space the step leaves. Nothing lies
  behind the letters or crosses them, and they keep one colour. It is decoration, hidden from the accessibility tree, and
  has no caption.
- There are two layouts for runs. Recent runs is compact: name and one line of context, then verdict and short time. History
  has the columns Check, Result and When, the same on every day. On a phone the name and the verdict share the first line.
  A bare "/" or "Example" is replaced as the row's name by the route or live site from the same report, and the context line
  says what ran; the run itself is not renamed.
- The verdict is always the same boxed label, in rows and on the run's page, and stays as it is on hover and focus. No row has
  a drawing or an icon beside it. Ids, file names and full URLs are on the run's page or under Details.
- A row that opens something is one link with a chevron at its end. Rows, navigation and tabs answer the pointer with a quiet
  surface, never an underline, and do not move; the current page and tab keep that surface. Focus outlines the whole row.
  Links inside a sentence are underlined.
- Headlines are a light system sans, labels are sentence case, mono is for URLs, ids and code. No side stripes, no cards
  around every block, no uppercase labels.
- The mark is a startled little terminal (`_brand.html.j2`). Its eyes follow the verdict in a run's header.
- Motion happens once and stops: LOCAL rises out of its baseline, HOSTAGE follows 0.3 seconds later, and both slide the last
  bit into place from opposite sides while text and form stay where they are. The page of a run in progress reloads, so there
  the name just stands. The surface under the current tab slides over. No bounce, no scripts, and everything is in place at
  once under `prefers-reduced-motion: reduce`. Only a run in progress loops.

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
