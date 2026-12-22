"""Validate bundled data-only themes and generate CSS plus the boot registry.

Run from the repository root: python tools/build_themes.py [--check]
External packages: python tools/build_themes.py --validate path/to/theme.json
"""
from __future__ import annotations
import argparse
import json
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lightning.security.cosmetic_parts import require_complete, resolve_parts, slot_keys
ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "lightning/ui/static"
SOURCE = STATIC / "cosmetics"
ALIASES = {
    "background": "bg paper paper-end canvas-start canvas-mid canvas-end",
    "surface": "surface white", "raised": "surface-2 field field-focus track hover accent-soft",
    "text": "text ink ink-900 c-ink c-nile on-focal",
    "muted": "muted ink-2 ink-700 ink-500 c-muted c-ink-2",
    "border": "border line edge c-line c-track",
    "accent": "accent", "focus": "focus line-control",
}
PARTS = {
    "header": {"surface": "theme-header topbar", "seam": "theme-header-seam"},
    "navigation": {"surface": "theme-nav", "activeMark": "theme-active"},
    "hero": {"surface": "theme-hero focal-1 focal-2 focal-3", "edge": "theme-hero-edge"},
    "cards": {"surface": "theme-card c-surface", "border": "theme-card-border"},
    "charts": {"grid": "theme-chart-grid", "accent": "theme-chart-accent"},
    "controls": {"fill": "action action-hover", "label": "on-action", "focus": "focus"},
    "overlays": {"surface": "theme-overlay", "backdrop": "theme-backdrop"},
    "menus": {"surface": "theme-menu", "divider": "theme-divider"},
    "buttons": {"surface": "theme-button", "label": "theme-button-label", "border": "theme-button-border"},
    "tabs": {"surface": "theme-tab", "chosen": "theme-tab-chosen", "chosenLabel": "theme-tab-chosen-label"},
    "fields": {"surface": "field field-focus theme-field", "border": "theme-field-border"},
    "progress": {"track": "track theme-track"},
}
def contrast(a, b):
    def luminance(h):
        rgb = [int(h[i:i+2], 16) / 255 for i in (1,3,5)]
        return sum(w * (v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                   for w,v in zip((.2126,.7152,.0722), rgb))
    x,y = sorted((luminance(a), luminance(b)))
    return (y+.05)/(x+.05)

def mix(a, b, percent):
    """b laid over a at percent, as CSS color-mix(in srgb, b percent, a) does."""
    return "#" + "".join(f"{round(int(a[i:i+2], 16) * (100 - percent) / 100 + int(b[i:i+2], 16) * percent / 100):02X}"
                         for i in (1,3,5))

def worst(p, parts, slot, surface, limits):
    """The surface at its most text-tinted point: the finish's lift plus the grain, from slots.json limits."""
    material = parts.get(slot, {})
    lift = limits["lift"].get(material.get("finish", "flat"), 0) + limits["grain"].get(material.get("grain", "none"), 0)
    shaded = mix(surface, p["text"], lift)
    return under_artwork(shaded, p, material.get("artwork", "none"))

def under_artwork(surface, p, name):
    """The surface under a drawing's lines at their watermark strength: of the drawing's colours (the accent, and any
    p-<key> part), the one that leaves text the least contrast."""
    if name == "none" or name in CLEAR_OF_TEXT:
        return surface
    marks = [mix(surface, p[key], artwork_alpha(name)) for key in ["accent", *drawing_keys(name)]]
    return min(marks, key=lambda colour: contrast(p["text"], colour))

HELD = "#7FB2FF"  # Azure held (guideline A03) as themes wear it on their own surfaces: its hue never moves
POSITIVE = "#097852"  # the app's own green for gains and income text (A03 --positive): its hue never moves
HELD_TINT = 16  # theme-surfaces.css lays a money colour at 16% over the card for its tint (--theme-tint-info, -good)

def readable(base, card):
    """A money colour for this card: the same hue and saturation, darker on a light card and lighter on a dark one,
    until its glyph reads at 4.5:1 on the card and on its own tint. A money meaning keeps its colour family; only its
    lightness answers the ground (BT-8U4, NF-10C3)."""
    import colorsys
    r, g, b = (int(base[i:i+2], 16) / 255 for i in (1, 3, 5))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    step = -0.01 if contrast(card, "#FFFFFF") < contrast(card, "#000000") else 0.01
    while 0 <= light <= 1:
        colour = "#" + "".join(f"{round(v * 255):02X}" for v in colorsys.hls_to_rgb(hue, light, sat))
        if min(contrast(colour, card), contrast(colour, mix(card, colour, HELD_TINT))) >= 4.5:
            return colour
        light += step
    raise ValueError(f"{base} cannot reach 4.5:1 on {card}")

def held(card):
    """Azure held for this card (BT-8U4)."""
    return readable(HELD, card)

TIERS = ("palette", "texture", "motion")  # the store's tiers (themes.md section 7: recolour, texture, animation)
NEUTRAL = {"none", "flat", "hairline", "bar", "dim", "subtle"}  # material values that add no material

def check_tier(manifest, parts, contract):
    """A paid theme names its store tier and fills exactly that tier: a palette is colour only, a textured theme adds
    material and no motion, an animated one runs exactly one continuous motion (BT-8U7)."""
    tier = manifest.get("tier")
    if tier is None and manifest.get("status") != "paid":
        return
    if tier not in TIERS:
        raise ValueError(f"{manifest['id']}: tier must be one of {', '.join(TIERS)}")
    material = [f"{s}.{k}" for s, spec in contract["slots"].items() if s != "brand"
                for k in spec.get("material", {}) if parts[s][k] not in NEUTRAL]
    motions = [parts[s][k] for s, spec in contract["slots"].items() for k in spec.get("motion", {})]
    running = [n for n in contract["limits"]["continuous"] if parts[n.split(".")[0]][n.split(".")[1]] != "none"]
    if tier == "palette" and (material or any(v != "none" for v in motions)):
        raise ValueError(f"{manifest['id']}: a palette theme is colour only, not {', '.join(material) or 'motion'}")
    if tier != "palette" and not material:
        raise ValueError(f"{manifest['id']}: a {tier} theme has a material")
    if len(running) != (1 if tier == "motion" else 0):
        raise ValueError(f"{manifest['id']}: only the motion tier runs one continuous motion")

def load(path):
    contract = json.loads((SOURCE / "slots.json").read_text())
    default = json.loads((SOURCE / "lightning-default.json").read_text())
    manifest = json.loads(path.read_text())
    require_complete(manifest, contract)
    if not isinstance(manifest.get("name"), str) or not manifest["name"].strip():
        raise ValueError("A theme name is required")
    parts, _ = resolve_parts(manifest, default, contract)
    check_tier(manifest, parts, contract)
    p, limits = parts["palette"], contract["limits"]
    checks = [(p["text"], p["background"], 7), (p["muted"], p["background"], 4.5)]
    # the ground's texture is drawn in the text colour at most at its strength: text still reads on it
    ground = mix(p["background"], p["text"], {"whisper": 2, "subtle": 4, "rich": 6}[parts["ground"]["textureStrength"]]
                 if parts["ground"]["texture"] != "none" else 0)
    ground = under_artwork(ground, p, parts["ground"]["artwork"])
    checks += [(p["text"], ground, 7), (p["muted"], ground, 4.5)]
    surfaces = [(slot, p[parts[slot]["surface"]]) for slot in ("header", "navigation", "hero", "cards", "overlays", "menus")]
    surfaces += [("", p[key]) for key in ("background", "surface", "raised")]
    surfaces += [("fields", p[parts["fields"]["surface"]]), ("buttons", p[parts["buttons"]["surface"]])]
    for slot, surface in surfaces:
        shaded = worst(p, parts, slot, surface, limits)
        checks.extend((p[t], shaded, 4.5) for t in ("text", "muted"))
        checks.append((p[parts["controls"]["focus"]], surface, 3))
    fill, label = p[parts["controls"]["fill"]], p[parts["controls"]["label"]]
    fills = [fill, worst(p, parts, "controls", fill, limits)]
    if parts["controls"]["finish"] == "foil":
        light, light_pct, dark, dark_pct = limits["foilStops"]
        fills += [mix(fill, light, light_pct), mix(fill, dark, dark_pct)]
    tab, tab_label = p[parts["tabs"]["chosen"]], p[parts["tabs"]["chosenLabel"]]
    tabs = [tab] + ([mix(tab, limits["foilStops"][0], limits["foilStops"][1]), mix(tab, limits["foilStops"][2], limits["foilStops"][3])]
                    if parts["tabs"]["finish"] == "foil" else [])
    checks += [(label, f, 4.5) for f in fills] + [(tab_label, t, 4.5) for t in tabs]
    checks += [(p[parts["buttons"]["label"]], p[parts["buttons"]["surface"]], 4.5),
               (p[parts["navigation"]["activeMark"]], p[parts["navigation"]["surface"]], 3)]
    for a,b,minimum in checks:
        if contrast(a,b) < minimum:
            raise ValueError(f"{manifest['id']}: {a} on {b} needs {minimum}:1 contrast")
    return manifest, parts

def materials(parts, contract):
    """Every material and motion choice, as the root attributes theme-runtime.js sets (data-m-cards-finish="satin")."""
    chosen = {}
    for slot, spec in contract["slots"].items():
        for key, values in slot_keys(spec).items():
            if values is not None and slot != "brand":
                chosen[f"{slot}-" + re.sub(r"([A-Z])", r"-\1", key).lower()] = parts[slot][key]
    return chosen

# Material recipes drawn per theme in the theme's own colours (theme-materials.css picks them by attribute). Inline
# SVG only: no file, request or script. Grain is the text colour at the grain limit in slots.json; artwork the accent.
def svg(body, w=240, h=240):
    return 'url("data:image/svg+xml,' + quote(f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}'>{body}</svg>", safe=" ='/:;,.()-") + '")'

def noise(colour, percent, frequency, seed=3, octaves=2, w=240, h=240):
    r, g, b = (int(colour[i:i+2], 16) / 255 for i in (1,3,5))
    k = round(percent / 50, 3)  # fractal noise averages half alpha: k doubles it back to the stated strength
    return svg(f"<filter id='n' x='0' y='0' width='100%' height='100%'><feTurbulence type='fractalNoise' baseFrequency='{frequency}' "
               f"numOctaves='{octaves}' seed='{seed}' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 {r:.3f} 0 0 0 0 {g:.3f} "
               f"0 0 0 0 {b:.3f} 0 0 0 {k} 0'/></filter><rect width='100%' height='100%' filter='url(#n)'/>", w, h)

SNOW = ((22, 30, 2.2, 1), (96, 14, 1.2, .75), (150, 64, 1.8, .9), (58, 92, 1.1, .6), (124, 128, 2.4, 1), (18, 150, 1.3, .7),
        (88, 168, 1.6, .8))  # x, y, radius, share of the strength
TEXTURES = {  # each is a list of layers; percent is the strength
    "film": lambda c, pc: [noise(c, pc, ".9", octaves=3, w=200, h=200)],
    "paper": lambda c, pc: [noise(c, pc * .6, ".035 .05", seed=7, octaves=4, w=320, h=320), noise(c, pc * .5, ".9", w=200, h=200)],
    "fibre": lambda c, pc: [noise(c, pc * .6, ".004 .22", seed=11, octaves=3, w=480, h=240),
                             noise(c, pc * .45, ".2 .006", seed=5, octaves=3, w=240, h=480)],
    "papyrus": lambda c, pc: [noise(c, pc * .55, ".003 .18", seed=11, octaves=3, w=600, h=300),
                               noise(c, pc * .35, ".16 .004", seed=5, octaves=3, w=300, h=600),
                               noise(c, pc * .3, ".9", w=200, h=200)],
    "linen": lambda c, pc: [noise(c, pc * .5, ".8 .03", seed=2, w=200, h=200), noise(c, pc * .5, ".03 .8", seed=9, w=200, h=200)],
    "laid": lambda c, pc: [svg(f"<path d='M0 .5H6' stroke='{c}' stroke-opacity='{pc / 100 * 1.4:.3f}'/>", 6, 5),
                            noise(c, pc * .6, ".05 .4", seed=4, octaves=3, w=320, h=320)],
    # Christmas's snow: seven soft flakes per 180px tile, each at most the strength itself, so text reads as the check says
    "snow": lambda c, pc: [svg("".join(f"<circle cx='{x}' cy='{y}' r='{r}' fill='{c}' fill-opacity='{pc / 100 * a:.3f}'/>"
                                       for x, y, r, a in SNOW), 180, 180)],
}
# Drawings live as plain SVG files in each theme's asset folder (cosmetics/assets/<theme>/<recipe>.svg): the theme
# that introduced a recipe keeps its drawing, and every theme may then wear it. The build recolours a drawing in the
# wearer's palette and inlines it, so nothing is fetched. Lines draw in currentColor (the accent); an element with
# class p-<key> takes that palette colour instead. Only shapes are allowed: no links, scripts, images or styles of
# the file's own (its <style> is for opening the file and is replaced).
ASSETS = SOURCE / "assets"
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
SHAPES = {"svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon"}
SHAPE_ATTRS = {"xmlns", "viewBox", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "x1", "y1", "x2", "y2", "width", "height",
               "points", "transform", "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "opacity", "class"}

def drawings():
    found = {}
    for path in sorted(ASSETS.glob("*/*.svg")):
        if path.stem in found:
            raise ValueError(f"Two drawings named {path.stem}: {found[path.stem]} and {path}")
        found[path.stem] = path
    return found

def drawing_keys(name):
    """The palette keys a drawing paints parts in (class="p-<key>"), besides its accent lines."""
    root = ET.fromstring(drawings()[name].read_text())
    return sorted({cls[2:] for node in root.iter() for cls in node.attrib.get("class", "").split() if cls.startswith("p-")})

def drawing(name, palette, opacity=1.0):
    """A drawing from the asset folders, in this palette, as an inline data URL. Refuses anything but shapes."""
    palette = {**NATURAL["light"], **palette}  # a theme's side passes its own set
    root = ET.fromstring(drawings()[name].read_text())
    for parent in list(root.iter()):
        for child in list(parent):
            if child.tag in (f"{{{SVG_NS}}}title", f"{{{SVG_NS}}}desc", f"{{{SVG_NS}}}style"):
                parent.remove(child)
    keys = set()
    for node in root.iter():
        tag = node.tag.replace(f"{{{SVG_NS}}}", "")
        if tag not in SHAPES or set(node.attrib) - SHAPE_ATTRS:
            raise ValueError(f"{name}.svg: only plain shapes are allowed, not {tag} {sorted(set(node.attrib) - SHAPE_ATTRS)}")
        if any(re.search(r"url|#[^0-9a-fA-F]|javascript|data:", v) for v in node.attrib.values()):
            raise ValueError(f"{name}.svg: no references or links")
        for cls in node.attrib.get("class", "").split():
            if not cls.startswith("p-") or cls[2:] not in palette:
                raise ValueError(f"{name}.svg: class {cls} is not p-<palette or natural key>")
            keys.add(cls[2:])
    root.set("color", palette["accent"])
    if opacity < 1:  # each line fades on its own, so crossings darken a little, as engraved lines do
        root.set("stroke-opacity", f"{opacity:g}")
        root.set("fill-opacity", f"{opacity:g}")
    body = ET.tostring(root, encoding="unicode").replace("\n", "").replace('"', "'")
    body = re.sub(r">\s+<", "><", body)
    if keys:
        body = body.replace(">", "><style>" + "".join(f".p-{k}{{color:{palette[k]}}}" for k in sorted(keys)) + "</style>", 1)
    return 'url("data:image/svg+xml,' + quote(body, safe=" ='/:;,.()-") + '")'

_CONTRACT = json.loads((SOURCE / "slots.json").read_text())
ARTWORK = {name: drawings()[name] for slot in ("ground", "hero")
           for name in _CONTRACT["slots"][slot]["material"]["artwork"] if name != "none"}
FRIEZES = {name for name in _CONTRACT["slots"]["header"]["material"]["finish"] if name in drawings()}
STRENGTH = {"whisper": 2, "subtle": 4, "rich": 6}
FRIEZE_ALPHA = 70  # a frieze is a painted border: the pigments, softened a little so the title leads
FRIEZE_STRENGTH = {"garland": 100}  # a garland is an object hung on the header, not a border painted on it
# Colours of real things that no palette names, one set per side (class="p-pine"): drawings only, never a part.
NATURAL = {"light": {"pine": "#3F6A57", "pine-light": "#6F9483", "candle": "#C9973A"},
           "dark": {"pine": "#4F8A70", "pine-light": "#8DB9A5", "candle": "#E9C46A"}}
ARTWORK_ALPHA = 12  # artwork is a watermark: fine accent lines at 12%, like the guilloché behind a banknote's text
# Drawings that sit clear of every reading may show more: the night star ceiling is masked away from the page title
# (PC) and kept to the foot (phone), and at 12% its small stars vanished (audit 2026-11-02).
ARTWORK_STRENGTH = {"star-ceiling": 22, "ribbon-bow": 100}
# Drawings placed clear of every reading (the bow over the lead card's top edge, in the gap between its halves), so the
# contrast check does not mix them into the surface under the text: they are a sticker on the edge, not a watermark.
CLEAR_OF_TEXT = {"ribbon-bow"}

def artwork_alpha(name):
    return ARTWORK_STRENGTH.get(name, ARTWORK_ALPHA)

def rose(colour):
    """A colour that reads as rose or red: the hue of money going badly (A03). Never the fill of Add (IV-10G)."""
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    high, low = max(r, g, b), min(r, g, b)
    if high == low or (high - low) / high < .35:
        return False
    if high == r:
        hue = (60 * (g - b) / (high - low)) % 360
    elif high == g:
        hue = 60 * (b - r) / (high - low) + 120
    else:
        hue = 60 * (r - g) / (high - low) + 240
    return hue >= 330 or hue <= 25

def material_values(parts, contract, scheme):
    p, limits = parts["palette"], contract["limits"]
    def alpha(colour, a):
        return f"rgb({int(colour[1:3], 16)} {int(colour[3:5], 16)} {int(colour[5:7], 16)} / {a})"
    # light falls from above: on a dark theme it is the text colour, on a light one white paper catching it
    light, (hi, edge, strong) = (p["text"], (.06, .09, .16)) if scheme == "dark" else ("#FFFFFF", (.6, .85, 1))
    values = {"m-shadow": "#000000" if scheme == "dark" else p["text"],
              "m-hi": alpha(light, hi), "m-hi-edge": alpha(light, edge), "m-hi-strong": alpha(light, strong),
              # the palette's own pigments for recipes drawn in them (the header threads); no other part names them
              "m-pigment-hero": p["hero"], "m-pigment-warning": p["warning"]}
    if parts["header"]["thread"] == "slow-twinkle":  # the glows behind the garland's red baubles
        values["m-pigment-ornament"] = p["ornament"]
    for kind in sorted({parts[s]["grain"] for s in ("hero", "cards", "overlays")} - {"none"}):
        values[f"m-grain-{kind}"] = ", ".join(TEXTURES[kind](p["text"], limits["grain"][kind]))
    ground = parts["ground"]
    if ground["texture"] != "none":
        values["m-ground-texture"] = ", ".join(TEXTURES[ground["texture"]](p["text"], STRENGTH[ground["textureStrength"]]))
    if ground["artwork"] != "none":
        values["m-ground-artwork"] = drawing(ground["artwork"], p, artwork_alpha(ground["artwork"]) / 100)
    if parts["hero"]["artwork"] != "none":
        values["m-hero-artwork"] = drawing(parts["hero"]["artwork"], p, artwork_alpha(parts["hero"]["artwork"]) / 100)
    if parts["header"]["finish"] in FRIEZES:  # a frieze in the header's bottom padding, under no text
        finish = parts["header"]["finish"]
        values["m-header-frieze"] = drawing(finish, {**p, **NATURAL[scheme]}, FRIEZE_STRENGTH.get(finish, FRIEZE_ALPHA) / 100)
        if finish == "garland":  # its lights run on into the Nile scene, under a sun or moon in the card's colour or candlelight
            values["m-season-candle"] = NATURAL[scheme]["candle"]
            values["m-season-orb"] = p["surface"] if scheme == "light" else mix(p["accent"], p["text"], 38)
    return values

def compile_theme(manifest, parts, contract):
    if manifest["id"] == "lightning-default":
        return ""  # Preserve the exact approved default paint.
    p = parts["palette"]
    values = {}
    for key,names in ALIASES.items():
        values.update((name,p[key]) for name in names.split())
    for slot,fields in PARTS.items():
        for field,names in fields.items():
            values.update((name,p[parts[slot][field]]) for name in names.split())
    values["c-well"] = p["raised"]
    values["theme-on-accent"] = p[parts["controls"]["label"]]
    fill = p[parts["controls"]["fill"]]  # Add: the action colour, or Ink when that reads as rose (A03, IV-10G)
    values["theme-add"], values["theme-on-add"] = ((p["text"], p["background"]) if rose(fill)
                                                   else (fill, p[parts["controls"]["label"]]))
    # The manifest's own money colours, for tints on its dark surfaces (theme-surfaces.css); the default keeps its paint.
    values.update({"theme-income": p["income"], "theme-expense": p["expense"]})
    card = worst(p, parts, "cards", p[parts["cards"]["surface"]], contract["limits"])
    values["theme-held"] = held(card)
    values["theme-positive"] = readable(POSITIVE, card)  # the app's green, lightened until it reads on dark cards
    values["theme-logo"] = "url(/static/lightning-mark-on-dark.svg)" if parts["brand"]["logoVariant"] == "on-dark" else "url(/static/lightning-mark.svg)"
    scheme = "dark" if contrast(p["background"], "#FFFFFF") > contrast(p["background"], "#000000") else "light"
    values.update(material_values(parts, contract, scheme))
    return ':root[data-theme="'+manifest["id"]+'"] {\n  '+"\n  ".join('--'+k+': '+v+';' for k,v in values.items())+'\n  color-scheme: '+scheme+';\n}\n'

def build(check=False):
    registry = []
    seen = set()
    css = "/* Generated by tools/build_themes.py. Do not edit. */\n"
    contract = json.loads((SOURCE / "slots.json").read_text())
    for path in sorted(SOURCE.glob("*.json")):
        if path.name == "slots.json":
            continue
        manifest,parts = load(path)
        if manifest['id'] in seen:
            raise ValueError(f"Duplicate theme ID: {manifest['id']}")
        seen.add(manifest['id'])
        if manifest.get('priceCoins') is not None:
            raise ValueError("Preview themes must not have a price")
        if manifest.get('status') == 'built-in-default' and manifest['id'] != 'lightning-default':
            raise ValueError("Only lightning-default is the built-in default")
        if manifest.get("status") not in ("built-in-default", "test-preview", "paid"):
            raise ValueError("A theme is the built-in default, a test preview or paid")
        # A paid theme shares its id with the store's catalogue item (one purchase on every surface) and is worn only
        # with a verified licence for this exact version (lightning/ui/entitlements.py); anyone may try it for a session.
        entry = {"id": manifest["id"], "name": manifest["name"], "preview": manifest["status"] == "test-preview"}
        if manifest["status"] == "paid":
            entry.update(paid=True, version=manifest["version"], tier=manifest["tier"])
        if "item" in manifest:  # a theme's other mode: worn with its item's licence (Dendera's night rides on Dendera)
            entry["item"] = manifest["item"]
        if manifest["id"] != "lightning-default":  # the default keeps its exact approved paint
            entry["materials"] = materials(parts, contract)
        registry.append(entry)
        css += compile_theme(manifest,parts,contract)
    paid = {e["id"]: e for e in registry if e.get("paid") and "item" not in e}
    for entry in registry:
        if "item" in entry and (entry["item"] not in paid or paid[entry["item"]]["version"] != entry.get("version")
                                or not entry.get("paid") or paid[entry["item"]]["tier"] != entry.get("tier")):
            raise ValueError(f"{entry['id']}: its item {entry['item']} must be a bundled paid theme at the same version and tier")
    outputs = {STATIC / "themes.generated.css": css,
               STATIC / "themes.generated.json": json.dumps(registry, indent=2) + "\n",
               STATIC / "themes.generated.js": "/* Generated. */\nwindow.LIGHTNING_THEMES = "+json.dumps(registry)+";\n"}
    for path,content in outputs.items():
        if check:
            if not path.exists() or path.read_text() != content:
                raise ValueError(f"Stale generated file: {path.name}")
        else:
            path.write_text(content)
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--validate", type=Path)
    args = parser.parse_args()
    if args.validate:
        load(args.validate)
        print("Theme contract and contrast checks passed")
    else:
        build(args.check)
