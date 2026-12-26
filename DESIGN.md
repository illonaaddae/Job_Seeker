# DESIGN.md

How JobSeeker looks and speaks. The values live in `dashboard/src/index.css` and
are used by name. The sign-in page (`jobseeker/server/login_page.py`) carries a
copy of the few it needs.

## Direction

A calm personal assistant, not a control room. White cards on a soft warm grey,
aubergine for the brand and the main action, apricot for warmth. The first screen
answers one question: does anything need me?

It should never look like an analytics product or a developer tool.

## Type

Figtree for everything, self-hosted (`dashboard/public/fonts`, SIL Open Font
License). Body 16px, small text 14px, never under 13px.

| Role | Size | Weight |
|---|---|---|
| Page title | 28 to 38px | 700 |
| Section title | 19px | 700 |
| Table head | 17px | 700 |
| Body | 16px | 400 |
| Buttons | 15px | 600 |
| Small | 14px | 400 |

## Colour

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f6f4f5` | `#141113` | page |
| `--card` | `#ffffff` | `#1f1a1d` | cards, inputs |
| `--tint` | `#f5eef2` | `#2c2429` | quiet fills, hover, selection |
| `--line` | `#e6e1e4` | `#373034` | dividers, card edges |
| `--field` | `#8b8087` | `#8b8087` | input edges, neutral dot |
| `--ink` / `--soft` | `#1b1518` / `#645a60` | `#f5eff2` / `#b8abb2` | text |
| `--brand` / `--on` | `#4a2140` / `#ffffff` | `#f4b196` / `#24131f` | main action, focus |
| `--deep` / `--on-deep` | `#4a2140` / `#ffffff` | `#3a1c33` / `#ffffff` | table head, autopilot card, toasts |
| `--warm` / `--warm-bg` | `#e9855d` / `#fdeee7` | `#e9855d` / `#3b251d` | bars, counts, "needs you" |
| `--ok` `--wait` `--bad` | `#1e6b3f` `#8a4f00` `#b42318` | `#7fd3a2` `#f2bd6b` `#ff9a8f` | status |

Status is a dot next to words. The words carry the meaning.

## Shape

Cards 20px, buttons and inputs 12px. One small shadow on cards in light, none in
dark. Only the side panel, the menu, open dropdowns and toasts float.

## Patterns

- **Shell.** Side navigation from 861px, five tabs at the bottom below that.
- **Tables.** A solid `--deep` head at 17px. Pages of 10, 25, 50 or 100 rows, and
  the choice is remembered. On a phone each row stacks and the head goes away.
- **Dropdowns** use `Select`, never a native `<select>`. The list is 44px rows, opens
  up when there is no room below, and works from the keyboard like a native one.
- **Side panel.** A native `<dialog>`. Matches shows the job beside the list
  instead when there is room (1061px).
- **One main button** in a group. Destructive choices offer Undo where possible.
- **Loading** is a skeleton, an error says what happened and offers another try,
  and an empty list says what to do next.

## Words

Plain and short. Say what happens to the person, not to the system: "Waiting for
your yes", not "Draft". Never call something sent when it was practice. No stage
names, status codes or setting names, except on the one line that has to be typed.

## Access

WCAG 2.2 AA in both themes. Targets are 44px. Focus is a 3px `--brand` ring,
except on inputs and dropdowns, where the edge itself becomes 2px `--brand`.
Changing screens moves focus to the page title. Motion is short and stops for
`prefers-reduced-motion`. No sideways scrolling at 390px.
