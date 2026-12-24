# Restyle "A · Vetrina" with Liquid Glass

## Intent
Make the web UI visually striking and show good deals at a glance. The user picked direction A from the mockups
and asked for it to be optimised with Liquid Glass on iPhone, then released to their server.

## Goals
- Photo-led layout: best deal of the day as the dashboard hero, deals full width in Items, photo strips on query cards.
- One deal signal everywhere: a solid yellow block with the discount.
- Liquid Glass on the floating chrome (tab bar, header buttons, controls over photos, sheets, toasts).
- Fixes: price covering the discount, contrast, pinch zoom, 44px targets, localised prices, keyboard access to cards.

## Non-goals / anti-goals
No change to scraping, notifications, accounts or data. No existing function may become unreachable.
No new runtime dependency, no web fonts (CSP).

## Approaches
1. **New stylesheet `vetrina.css` over `custom.css`, plus template changes** (chosen): small diff, easy to revert.
2. Rewrite `custom.css`: cleaner, but touches every screen including ones A does not redraw.
3. New front-end framework: out of proportion.

## Decisions (builder's calls)
- System font (San Francisco on iPhone) instead of the mockup's Schibsted Grotesk: native next to Liquid Glass.
- Safari has no web API for Apple's material: simulated with blur, saturation and specular edges; no refraction.
  Opaque fallback for "reduce transparency" where the browser reports it; iOS Safari does not, so there
  it follows "increase contrast".
- The push bell on a query card is an indicator; push is still changed in the edit sheet.
- "Clear results" moves into the Filters sheet. On phones grid cards drop "Open": the card opens the sheet, which has it.
- Desktop: the sidebar becomes a top bar.
- Dark theme derived from the same tokens; shown to the user before release.
