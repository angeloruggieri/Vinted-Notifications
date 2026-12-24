# Vetrina Restyle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use `- [ ]`.

**Goal:** Direction A of the mockups, with Liquid Glass. **Spec:** ../specs/2026-12-24-vetrina-restyle-design.md
**Architecture:** `static/css/vetrina.css` overrides `custom.css`; three data helpers; template changes.
**Tech Stack:** Flask, Jinja, SQLite, plain CSS/JS.

## Global Constraints
- Keep ids and classes the scripts use: `.deal[data-id]`, `.deal-photo img`, `.price-tag`, `.deal-title`, `.js-del-item`,
  `#liveBar`, `#refreshNow`, `#autoRefreshBar`, `#autoRefreshCountdown`, `#cardViewBtn`, `#listViewBtn`, `data-live`.
- Tint `#00666F`, deal yellow `#FFD43B`, ink `#13201F`, secondary `#55625F`. Every new string goes in `it.json`.

## Review Focus
- No deal today / no items / no queries: dashboard renders with a sensible headline and no broken hero.
- Item without photo, price or seller: card renders.
- Query with fewer than four photos, or none: card keeps a link to its items.
- Unknown currency or non-numeric price: shown as stored.
- Narrow desktop (992-1199px): top bar does not overflow the page.

### Task 1: data helpers (`db.py`, `web_ui.py`, `tests/test_vetrina.py`)
- Produces: `ITEM_SORTS["deal"]`; `db.get_query_thumbnails(user_id, per_query=4) -> {query_id: [url]}`;
  `format_money(value, currency, lang) -> str`, Jinja filter `money`.
- [ ] Tests: `format_money(31.9,"EUR","it") == "31,90 €"`, `(..,"en") == "€31.90"`, unknown code `"31,90 XXX"`,
  `None -> ""`, `"abc" -> "abc €"`; deal sort returns the deepest discount first; thumbnails newest first,
  max 4, other users' and empty photos excluded.
- [ ] Fail, implement, pass, commit.

### Task 2: templates and styles
- [ ] `vetrina.css`: tokens (light, dark), flat surfaces, deal block, cards, hero, query strips, top bar, glass, fallbacks.
- [ ] `_macros.html` card; `index.html` hero; `items.html` + `_items_results.html` header and filters; `queries.html`.
- [ ] `base.html` (stylesheet, viewport, gesture handlers), `theme.js` colours, `sw.js` v7 + precache, `it.json`.
- [ ] Route tests: `/`, `/items`, `/items/fragment`, `/queries` return 200 with data and with an empty account.
- [ ] Screenshots on a copy with invented data at 390px and 1280px, light and dark; fix what is wrong; commit.

### Task 3: independent review, then release after the user's go-ahead
