"""The error page's picture and words (owner, 2026-12-05, r61): a felucca drifted off its course on the Nile.

One drawing for every page that says something went wrong: the in-app pages (not_found.html, error.html,
validation_error.html) draw it inside the app, and the runtime's refusal page (a form that expired, a profile that
changed, a request that timed out) draws it on a page of its own, since it runs before the app and its stylesheet.
Every such page has Go back first and Home beside it: the Windows window has no Back button.
"""
from __future__ import annotations

import html

from markupsafe import Markup

# The scene is drawn in classes, so each surface colours it from its own theme; the standalone page sets them inline.
SCENE = """<svg class="adrift-scene" viewBox="0 0 320 170" role="img" aria-hidden="true">
  <defs><linearGradient id="adrift-sky" x1="0" x2="0" y1="0" y2="1"><stop offset="0" class="sky-a"/><stop offset="1" class="sky-b"/></linearGradient></defs>
  <rect width="320" height="170" rx="24" fill="url(#adrift-sky)"/>
  <circle class="halo" cx="236" cy="54" r="30"/><circle class="orb" cx="236" cy="54" r="15"/>
  <path class="far" d="M150 112l30-36 30 36zM196 112l20-24 20 24z"/><path class="far-edge" d="M180 76l5 36M216 88l3 24"/>
  <path class="water" d="M0 110h320v36a24 24 0 0 1-24 24H24A24 24 0 0 1 0 146z"/>
  <path class="wake" d="M40 150c30-6 52-4 70-14s30-18 44-16"/>
  <path class="shine" d="M200 128h30M246 138h40M30 126h24M262 152h26"/>
  <g class="adrift-boat"><g class="near tilt"><path d="M150 124h46l-7 8h-33z"/><path class="mast" d="M173 124V90"/><path class="sail" d="M173 92l22 30h-22z"/></g></g>
  <g class="buoy"><path class="near" d="M96 128h10l-2 6h-6z"/><path class="mark" d="M101 128v-12M101 116l7 3-7 3"/></g>
  <g class="near palm"><path class="trunk" d="M282 112c-2-14 0-28 5-40"/><path d="M287 72c-9-5-19-3-24 3 8-1 15-1 24-3zM287 72c7-8 17-9 24-3-8 0-15 2-24 3zM287 72c-3-8-12-12-20-10 7 2 13 5 20 10zM287 72c3-9 10-14 19-14-7 3-12 8-19 14z"/></g>
</svg>"""


def scene() -> Markup:
    """The drawing for the in-app error pages (a Jinja global)."""
    return Markup(SCENE)


# The standalone page's words, in the two languages the app speaks; the runtime knows the language only from the
# small `lightning_lang` cookie the app sets on the pages it shows.
_WORDS = {
    "en": {"title": "That did not go through", "back": "Go back", "home": "Home", "safe": "Your records are safe; nothing was changed.",
           "fallback": "That request could not be completed."},
    "ar": {"title": "الطلب ده ما اتنفذش", "back": "ارجع", "home": "الرئيسية", "safe": "بياناتك في أمان، وما اتغيرش أي حاجة.",
           "fallback": "الطلب ده ما اكتملش."},
}

_STANDALONE_CSS = """
:root{--ink:#0D2233;--ink-2:#304A5C;--muted:#566E7E;--surface:#FFFFFF;--azure:#0B6DD6;--meadow:#14A874;--line:#DDE9E6}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:32px 20px;color:var(--ink);
  font:16px/1.5 Manrope,"Noto Sans Arabic",system-ui,sans-serif;background:linear-gradient(160deg,#EAF6F1,#F5F8F7 50%,#E8F1FB)}
.adrift{width:min(440px,100%);padding:28px;border-radius:28px;background:var(--surface);box-shadow:0 20px 48px rgba(13,34,51,.10);text-align:center}
.adrift h1{margin:20px 0 6px;font:800 26px/1.2 "Bricolage Grotesque",system-ui,sans-serif;letter-spacing:-.02em}
.adrift p{margin:0 0 4px;color:var(--ink-2)}
.adrift .adrift-safe{color:var(--muted);font-size:14px}
.adrift-actions{display:flex;gap:10px;justify-content:center;margin-top:22px}
.adrift-actions a{display:inline-flex;align-items:center;height:44px;padding:0 22px;border-radius:999px;font-weight:700;text-decoration:none}
.adrift-actions .go-back{background:#0A2442;color:#fff}
.adrift-actions .go-home{border:1px solid var(--line);color:var(--ink)}
""" + """
.adrift-scene{display:block;width:100%;height:auto}
.adrift-scene .sky-a{stop-color:#E6F2FC}.adrift-scene .sky-b{stop-color:#F3F9F6}
.adrift-scene .halo{fill:#fff;opacity:.6}.adrift-scene .orb{fill:#FFF6DC;stroke:#E9D9A8}
.adrift-scene .far{fill:#D7E3E6}.adrift-scene .far-edge{stroke:#C4D3D7;fill:none}
.adrift-scene .water{fill:#D3E6F8}.adrift-scene .shine{stroke:#fff;stroke-width:2;stroke-linecap:round}
.adrift-scene .wake{fill:none;stroke:#9FC3E8;stroke-width:2;stroke-dasharray:4 6;stroke-linecap:round}
.adrift-scene .near{fill:#5D7584}.adrift-scene .near .sail{fill:#fff}.adrift-scene .mast{stroke:#5D7584;stroke-width:2}
.adrift-scene .mark{stroke:#E0566B;stroke-width:2;fill:none;stroke-linecap:round}
.adrift-scene .palm .trunk{fill:none;stroke:#5D7584;stroke-width:3;stroke-linecap:round}
.adrift-scene .tilt{transform-box:fill-box;transform-origin:50% 100%;transform:rotate(-9deg)}
@media (prefers-reduced-motion:no-preference){.adrift-scene .adrift-boat{animation:adrift 7s ease-in-out infinite alternate}}
@keyframes adrift{from{transform:translate(-6px,0) rotate(-2deg)}to{transform:translate(8px,2px) rotate(3deg)}}
html[dir=rtl] .adrift-scene{transform:scaleX(-1)}
"""


def standalone_page(text: str, back: str, locale: str = "en") -> str:
    """A refusal (form expired, profile changed, timed out...) as a calm page with the drifting felucca, Go back and Home."""
    words = _WORDS.get(locale, _WORDS["en"])
    if locale == "ar":
        from lightning.ui.i18n import translate
        text = translate(text.strip(), "ar") if text.strip() else ""
    text = html.escape(text.strip() or words["fallback"])
    back = html.escape(back, quote=True)
    lang, direction = ("ar-EG", "rtl") if locale == "ar" else ("en", "ltr")
    return (f"<!doctype html><html lang='{lang}' dir='{direction}'><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'><title>Lightning</title>"
            "<link rel=stylesheet href='/static/fonts/fonts.css'>"
            f"<style>{_STANDALONE_CSS}</style><body><main class='adrift'>{SCENE}"
            f"<h1>{words['title']}</h1><p>{text}</p><p class='adrift-safe'>{words['safe']}</p>"
            f"<div class='adrift-actions'><a class='go-back' href='{back}'>{words['back']}</a>"
            f"<a class='go-home' href='/'>{words['home']}</a></div></main></body></html>")
