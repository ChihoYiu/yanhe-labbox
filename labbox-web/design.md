# Design — LabBox · 矿物墨 (Mineral Ink)

A locked design system for the LabBox research workbench. Every page reads this
file before emitting UI. Do not regenerate per page; amend this file when the
system needs to grow.

## Genre
editorial (technical-leaning, research-journal voice)

## Macrostructure family
- Marketing / home: **Narrative Workflow** — the research evidence chain is the
  page thesis (collect → align → judge → conclude), followed by the project index.
- App pages: **Workbench** — horizontal cockpit, list | detail, internal scroll
  only; no landing-page vertical stack.
- Content pages: **Long Document** — 68ch reading column, sticky marginalia,
  hairline rules, page markers.

## Theme — custom「矿物墨 Mineral Ink」
- `--color-paper`     oklch(97.2% 0.006 85)   warm mineral paper
- `--color-paper-2`   oklch(99.2% 0.003 85)   raised surface
- `--color-paper-3`   oklch(94.5% 0.007 85)   inset / code surface
- `--color-rule`      oklch(86.0% 0.008 85)   hairline
- `--color-ink`       oklch(20.0% 0.012 80)   graphite ink
- `--color-ink-2`     oklch(43.0% 0.012 80)   secondary text
- `--color-muted`     oklch(50.0% 0.010 80)   helper text (5.54:1 on paper)
- `--color-accent`    oklch(50.0% 0.140 255)  YInMn blue, scientific pigment anchor
- `--color-accent-ink`oklch(44.0% 0.140 255)  accent text / links (7.25:1)
- `--color-accent-soft` oklch(94.0% 0.020 255)
- `--color-focus`     oklch(55.0% 0.160 255)
- Dark: paper oklch(15% 0.008 255), surface oklch(18% 0.009 255),
  rule oklch(30% 0.010 255), ink oklch(94% 0.006 85),
  secondary oklch(76% 0.008 85), muted oklch(64% 0.008 85),
  accent oklch(72% 0.120 255).
- Accent occupies ≤ 5% of any viewport. It marks active states, focus, links,
  the single signature rule — never large fills or gradients behind body copy.
- Spectral layer (decorative only): five hues — YInMn blue 255°, jade 175°,
  ochre 80°, vermilion 30°, violet 310°. Used for polygon shards, workflow
  rails, diamonds, hover rules and animated hairlines, never for body text.

## Typography
- Display: **Newsreader** 300/400, optical sizing on, roman only. Chinese
  fallback Noto Serif SC 300/400. Light weights carry the premium editorial tone.
- Body: **IBM Plex Sans** 400/500/600. Chinese fallback Noto Sans SC.
- Outlier: **IBM Plex Mono** 400/500. Only metrics, page numbers, experimental
  conditions, tabular data, kickers. ≤ 2 roles per page.
- Display tracking: -0.03 to -0.035em; body measure 65ch; body line-height 1.7.
- Type scale anchor:
  `--text-display: clamp(2.6rem, 5.2vw, 4.6rem)`.
- Headings roman, sentence-case; no italic display; no all-caps outside kickers.

## Spacing
4-point named scale in `src/styles/tokens.css`; pages consume names, not raw px.
Layout density: generous on reading/home; compact 8–12px rhythm inside app tables.

## Motion
- Easings: `--ease-out: cubic-bezier(.16,1,.3,1)`;
  `--ease-standard: cubic-bezier(.2,0,0,1)`.
- Durations: 150 / 200 / 240ms for UI. Editorial entrance ≤ 0.9s
  (line clip reveal + 18px rise). Ambient drift 26–38s, amplitude ≤ 22px.
- Reduced motion: opacity-only ≤ 150ms; no drift, no parallax, no scroll-snap,
  no panel entrance.

## Microinteractions stance
- Silent success over celebratory toasts.
- Hover reveal on index rows; focus visible instantly (2px accent ring).
- The box under the pointer lifts 8px, scales 1.2%, rises above its neighbours
  (z-index) and takes a 2px accent ring plus a soft shadow; no bounce.
- No bounce, no overshoot, no glow on data.

## CTA voice
- Primary: solid ink, paper text, 6px radius, padding 10/16, hover sheen.
- Secondary: transparent, 1px rule, ink text.
- Text action: accent underline only on hover; arrow moves 2px.

## Signature element
Two linked motifs: a spectral "evidence lattice" of translucent interlocking
polygons on the home hero, and the measurement rail (01 收拢 / 02 对齐 /
03 判断 / 04 结论) rendered as five-color vertical rails. Echoes elsewhere are
limited to hairlines, diamonds and index-row edges — never competing with data.
A scroll-driven polygon field sits behind the whole home page: the hero's
translucent evidence lattice, promoted to a single fixed backdrop. A settled
cluster drifts on the right; nine loose triangle fragments on the left settle
into their lattice as reading progress grows, the way scattered points converge
on a fit. Fragments drift on 32–40s loops. The hero's polygon layer was removed
so there is exactly one polygon layer; a soft left-side wash under the hero
text (and the glass panels on later pages) keeps copy legible. On roomy
desktops (≥1024×880) the home reads as one full-viewport page at a time via
mandatory scroll snap — one page of text, one step of the fit.
Small or short viewports fall back to normal flow; the field is hidden on small
screens and holds still under reduced motion.

## Per-page allowances
- Home MAY use the measurement rail, a subtle graph-paper field, the continuous
  polygon lattice, floating glass panels, page-by-page scroll snap on roomy
  desktops.
- App pages MUST NOT use enrichment; function carries the page.
- Reader MAY use marginalia and page markers; no imagery.

## What pages MUST share
- Wordmark 研盒 / LabBox, Newsreader display + IBM Plex Sans body.
- Mineral Ink palette and the YInMn accent placement.
- Hairline rules, 6px control radius, 4px media radius.
- Mono only for numbers, metadata, conditions.
- Section heading rhythm: small mono kicker above a Newsreader heading.

## What pages MAY differ on
- Home may be narrative; app pages remain cockpit; reader remains long-form.
- Table density may increase inside dataset/analysis surfaces.
- Dark mode mirrors the same hues with adjusted lightness/chroma.

## Exports

### tokens.css
Canonical tokens live in [`src/styles/tokens.css`](src/styles/tokens.css).
The root `tokens.css` re-exports them for portability.

### Tailwind v4 `@theme`
```css
@theme {
  --color-paper: oklch(97.2% 0.006 85);
  --color-ink: oklch(20% 0.012 80);
  --color-accent: oklch(50% 0.140 255);
  --font-display: "Newsreader", "Noto Serif SC", Georgia, serif;
  --font-body: "IBM Plex Sans", "Noto Sans SC", system-ui, sans-serif;
  --spacing-md: 1.5rem;
  --text-md: 1.0625rem;
  --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
}
```

### DTCG `tokens.json`
```json
{
  "color": {
    "paper": { "$value": "oklch(97.2% 0.006 85)", "$type": "color" },
    "ink": { "$value": "oklch(20% 0.012 80)", "$type": "color" },
    "accent": { "$value": "oklch(50% 0.140 255)", "$type": "color" }
  },
  "font": {
    "display": { "$value": "Newsreader", "$type": "fontFamily" },
    "body": { "$value": "IBM Plex Sans", "$type": "fontFamily" }
  },
  "space": { "md": { "$value": "1.5rem", "$type": "dimension" } }
}
```

### shadcn/ui CSS variables
```css
:root {
  --background: 97.2% 0.006 85;
  --foreground: 20% 0.012 80;
  --primary: 50% 0.140 255;
  --primary-foreground: 99.2% 0.003 85;
  --muted: 86% 0.008 85;
  --muted-foreground: 50% 0.010 80;
  --border: 86% 0.008 85;
  --input: 86% 0.008 85;
  --ring: 55% 0.160 255;
  --radius: 6px;
}
```

## Provenance
- Requested by the user: high artistic quality + research/scientific feel.
- Existing brand preserved: Newsreader display, Noto Chinese fallback, three-pane
  workbench, YInMn-adjacent blue accent.
- No fabricated metrics, logos, or testimonials. All UI copy comes from existing
  product copy or is functional.
