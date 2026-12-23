---
title: Christmas, the seasonal theme (Google Play product christmas), on the app, then the sites
type: feature
pillar: feel
size: M
model: opus
status: building
created: 2026-12-05
by: Claude
skills: guideline-audit
repo: app
---

An outside designer's handoff (one HTML file, 2026-12-04) reworked into Lightning: the Home mockup, with every change
and the owner's decisions, is the canvas at https://claude.ai/artifact/VtrxdQwbocPpGCfxxC68f2.

## Owner decisions

- 2026-12-04: the one motion is the garland's slow twinkle (an exception to the app's glow drift, `guideline/themes.md`
  section 4); the night accent is candle gold `#E9C46A`, the day accent Nile `#0A2442`, never green (A03).
- 2026-12-05: its name is Christmas, not the designer's Noel (Arabic الكريسماس); build it now; the Google Play product id is `christmas`, so the theme's id is `christmas` (night:
  `christmas-night`, worn on the same purchase).
- 2026-12-22: build all of the "better Christmas" mockup (https://claude.ai/artifact/TySANMLecdgo7HUqJgf1PL): the garland
  hangs from the PC header band's top edge, the bow is tied over the lead card's edge clear of its heading, the Nile scene
  wears a star and lights, and the cookie tree and page snow (both ran behind words) come off. Only paint; nothing moves.
- 2026-12-22: the theme's `version` stays at 1 through this change, an exception to themes.md section 5: the store matches
  versions exactly on redeem, so 2 in the app alone would refuse buyers.

## Done when

1. **App (this pull request):** `christmas.json` and `christmas-night.json`; the palette's fifteenth key `ornament`
   (drawings only); recipes `garland` (header frieze), `slow-twinkle` (header thread), `ribbon-bow` (hero, whole, on the
   card's top edge), `cookie-tree` (day ground), `snow` (night texture); tests; `docs/google-play.md` lists the product.
2. **Website:** the `catalog_items` row `christmas` (theme, motion tier, 1,000 coins, seasonal 2026-12-01 to
   2027-01-19, sold on the market in season: owner, 2026-12-05) and a disabled `bundled_item_versions` row, so `redeem-play` and `redeem-purchase` accept it; copies of
   the manifests, `slots.json` (with `ornament`) and `cosmetics/assets/christmas/`; its line in the website's own `guideline/themes.md`.
3. **Sites' own Christmas** (themes.md section 5 step 7): For Geeks tokens (done with step 2), the main site's seed and texture.
4. **Owner:** create and activate the Play product `christmas` at 200 EGP; ship the app release; turn on unlock.
