"""Build contract checks, also runnable through unittest."""
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_themes', ROOT / 'tools/build_themes.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class ThemeBuildTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((builder.SOURCE / 'nile.json').read_text())
        # the contract tests change Nile's layers freely; its palette tier is checked on its own below
        self.manifest.update(status='test-preview', tier=None)
        del self.manifest['tier']

    def validate(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'theme.json'
            path.write_text(json.dumps(self.manifest))
            return builder.load(path)

    @unittest.skipUnless(shutil.which('node'), 'Node is needed for the runtime contract checks')
    def test_runtime_contract(self):
        result = subprocess.run(['node', '--test', str(ROOT / 'tests/theme-runtime.test.cjs'),
                                 str(ROOT / 'tests/theme-runtime-profile.test.cjs')],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_generated_files_and_creator_template(self):
        builder.build(check=True)
        builder.load(ROOT / 'theme-kit/theme.template.json')

    def test_rejects_script_colour_layout_and_unapproved_recipe(self):
        for part, key, value in [('palette', 'text', 'url(https://example.com)'),
                                 ('cards', 'width', '100px'),
                                 ('ground', 'texture', 'remote-svg'),
                                 ('cards', 'finish', 'url(x)'),
                                 ('hero', 'sheen', 'spin'),
                                 ('controls', 'finish', 'accent')]:
            with self.subTest(part=part, key=key):
                self.setUp()
                self.manifest['parts'][part][key] = value
                with self.assertRaises(ValueError):
                    self.validate()

    def test_a_delivered_theme_states_every_layer_of_every_element(self):
        contract = json.loads((builder.SOURCE / 'slots.json').read_text())
        for slot, key in [('cards', 'grain'), ('ground', 'equip'), ('tabs', 'chosen')]:
            with self.subTest(slot=slot, key=key):
                self.setUp()
                del self.manifest['parts'][slot][key]
                with self.assertRaisesRegex(ValueError, f'{slot} needs {key}'):
                    self.validate()
        self.setUp()
        del self.manifest['parts']['progress']
        with self.assertRaises(ValueError):
            self.validate()
        # the creator template is complete: every element, every layer
        template = json.loads((ROOT / 'theme-kit/theme.template.json').read_text())
        for slot, spec in contract['slots'].items():
            self.assertEqual(set(template['parts'][slot]), set(builder.slot_keys(spec)), slot)

    def test_one_continuous_motion_at_most(self):
        self.manifest['parts']['header']['thread'] = 'security-thread'
        self.validate()
        self.manifest['parts']['hero']['sheen'] = 'edge-glint'
        with self.assertRaisesRegex(ValueError, 'One continuous motion'):
            self.validate()
        # hover, press, enter and equip answer the user, so they ride along freely
        self.setUp()
        self.manifest['parts']['hero']['sheen'] = 'edge-glint'
        self.manifest['parts']['cards']['hover'] = 'light'
        self.manifest['parts']['controls']['press'] = 'sheen'
        self.manifest['parts']['overlays']['enter'] = 'rise'
        self.manifest['parts']['ground']['equip'] = 'unveil'
        self.validate()

    def test_contrast_is_checked_at_the_material_worst_point(self):
        # the dimmest quiet text that passes on every flat surface ...
        for level in range(0x60, 0x100):
            self.manifest['parts']['palette']['muted'] = f'#{level:02X}{level:02X}{level:02X}'
            try:
                self.validate()
                break
            except ValueError:
                continue
        # ... fails once the cards wear lacquer and fibre grain
        self.manifest['parts']['cards'].update(finish='lacquer', grain='fibre')
        with self.assertRaisesRegex(ValueError, '4.5:1'):
            self.validate()

    def test_registry_carries_materials_and_every_recipe_is_drawn(self):
        registry = json.loads((builder.STATIC / 'themes.generated.json').read_text())
        css = (builder.STATIC / 'theme-materials.css').read_text()
        contract = json.loads((builder.SOURCE / 'slots.json').read_text())
        nile = next(t for t in registry if t['id'] == 'papyrus')
        self.assertNotEqual(nile['materials']['ground-texture'], 'none')
        self.assertNotIn('materials', next(t for t in registry if t['id'] == 'lightning-default'))
        neutral = {'none', 'flat', 'hairline', 'bar', 'dim', 'whisper', 'subtle', 'rich'}
        for slot, spec in contract['slots'].items():
            for key, values in builder.slot_keys(spec).items():
                if values is None or slot == 'brand':
                    continue
                attribute = 'data-m-' + slot + '-' + builder.re.sub(r'([A-Z])', r'-\1', key).lower()
                for value in set(values) - neutral:
                    if (slot, key) in {('ground', 'texture'), ('ground', 'artwork'), ('hero', 'artwork'), ('ground', 'equip')}:
                        continue  # drawn per theme by the compiler; equip by theme-runtime.js (.theme-unveil)
                    self.assertTrue(f'{attribute}="{value}"' in css, f'{slot}.{key}={value} has no recipe')
        self.assertIn("'unveil'", (builder.STATIC / 'theme-runtime.js').read_text())
        self.assertIn('.theme-unveil', css)
        self.assertLessEqual(set(contract['slots']['ground']['material']['texture']) - {'none'}, set(builder.TEXTURES))
        self.assertLessEqual(set(contract['slots']['cards']['material']['grain']) - {'none'}, set(builder.TEXTURES))
        self.assertEqual((set(contract['slots']['hero']['material']['artwork'])
                          | set(contract['slots']['ground']['material']['artwork'])) - {'none'}, set(builder.ARTWORK))
        self.assertEqual(set(contract['slots']['ground']['material']['textureStrength']), set(builder.STRENGTH))

    def test_material_layer_names_only_defined_colours(self):
        # A var() with no fallback that nothing defines makes its whole declaration invalid: Dendera's pigment thread
        # named --hero and --warning, so the seam and its moving light never painted (audit 2026-11-02).
        sheets = {p.name: p.read_text() for p in builder.STATIC.glob('*.css') if not p.name.endswith('.rtl.css')}
        declared = {name for text in sheets.values() for name in builder.re.findall(r'(--[\w-]+)\s*:', text)}
        for name in ('theme-materials.css', 'theme-surfaces.css'):
            used = set(builder.re.findall(r'var\((--[\w-]+)\)', sheets[name]))
            self.assertEqual(used - declared, set(), name)
        generated = (builder.STATIC / 'themes.generated.css').read_text()
        self.assertEqual(generated.count('--m-pigment-hero:'), generated.count('--m-shadow:'))

    def test_material_layer_keeps_the_motion_rules(self):
        css = (builder.STATIC / 'theme-materials.css').read_text()
        # continuous motions are slow; each animation stops under reduced motion; no requests; nothing per number
        for name, seconds in builder.re.findall(r'animation: (m-[a-z]+) ([0-9.]+)s', css):
            if name in ('m-thread', 'm-glint', 'm-drift', 'm-pigment'):
                self.assertGreaterEqual(float(seconds), 8, name)
        reduced = css[css.index('@media (prefers-reduced-motion: reduce)'):]
        for selector in ('ground-ambient', 'header-thread', 'hero-sheen', 'overlays-enter', 'cards-hover', 'controls-press', 'theme-unveil'):
            self.assertIn(selector, reduced)
        self.assertNotRegex(css, r'url\((?!"data:)')
        # geometry is never a material: no padding, margins, fonts, radii, border widths, gaps or line heights
        self.assertNotRegex(css, r'[;{\s](padding|margin|font|border-radius|border-width|gap|line-height|min-height)[a-z-]*\s*:(?!\s*inherit)')
        source = (ROOT / 'lightning/ui/templates/base.html').read_text()
        self.assertLess(source.index("static_url('theme-surfaces.css')"), source.index("static_url('theme-materials.css')"))
        from lightning.ui.web import PHONE_CSS  # the phone shell loads one bundle, built in this order
        self.assertLess(PHONE_CSS.index('theme-surfaces.css'), PHONE_CSS.index('theme-materials.css'))

    def test_each_drawing_lives_in_its_theme_asset_folder(self):
        """cosmetics/assets/<theme>/<recipe>.svg: every drawing a recipe names, nothing unused, shapes only."""
        contract = json.loads((builder.SOURCE / 'slots.json').read_text())
        found = builder.drawings()
        named = set(builder.ARTWORK) | builder.FRIEZES
        self.assertEqual(set(found), named, 'every drawing is a recipe and every drawing recipe has its file')
        themes = {p.stem for p in builder.SOURCE.glob('*.json')} - {'slots'}
        palette = json.loads((builder.SOURCE / 'dendera.json').read_text())['parts']['palette']
        for name, path in found.items():
            with self.subTest(drawing=name):
                self.assertIn(path.parent.name, themes, 'a drawing sits in the folder of the theme that introduced it')
                url = builder.drawing(name, palette, .12)
                self.assertTrue(url.startswith('url("data:image/svg+xml,'))
                self.assertNotIn('title', url)  # the file's notes and preview style are dropped
        self.assertIn(palette['focus'][1:], builder.drawing('lotus-frieze', palette))  # pigments come from the palette
        self.assertIn('lotus-frieze', contract['limits']['lift'])
        for bad in ['<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
                    '<svg xmlns="http://www.w3.org/2000/svg"><image href="https://example.com/x.png"/></svg>',
                    '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0" fill="url(#g)"/></svg>',
                    '<svg xmlns="http://www.w3.org/2000/svg"><path class="evil" d="M0 0"/></svg>',
                    '<svg xmlns="http://www.w3.org/2000/svg"><path onload="x()" d="M0 0"/></svg>']:
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp) / 'assets' / 'x'
                folder.mkdir(parents=True)
                (folder / 'bad.svg').write_text(bad)
                original = builder.ASSETS
                builder.ASSETS = Path(temp) / 'assets'
                try:
                    with self.assertRaises(ValueError):
                        builder.drawing('bad', palette)
                finally:
                    builder.ASSETS = original

    def test_star_ceiling_draws_dendera_night_in_gold_and_lapis(self):
        """NF-8V: a ground-only recipe, the temple ceiling's gold stars on the night's lapis lines, still, checked for
        contrast in the colour that tints the ground most."""
        contract = json.loads((builder.SOURCE / 'slots.json').read_text())
        self.assertIn('star-ceiling', contract['slots']['ground']['material']['artwork'])
        self.assertNotIn('star-ceiling', contract['slots']['hero']['material']['artwork'])  # a field, not a corner mark
        self.assertEqual(builder.drawings()['star-ceiling'].parent.name, 'dendera')
        self.assertEqual(builder.drawing_keys('star-ceiling'), ['hero'])
        manifest, parts = builder.load(builder.SOURCE / 'dendera-night.json')
        self.assertEqual(parts['ground']['artwork'], 'star-ceiling')
        p = parts['palette']
        css = builder.compile_theme(manifest, parts, contract)
        self.assertIn('--m-ground-artwork: url("data:image/svg+xml,', css)
        self.assertIn(p['hero'][1:], css.split('--m-ground-artwork: ')[1].split(';\n')[0])  # gold stars
        self.assertEqual(builder.under_artwork(p['background'], p, 'star-ceiling'),
                         min((builder.mix(p['background'], p[k], builder.artwork_alpha('star-ceiling')) for k in ('accent', 'hero')),
                             key=lambda c: builder.contrast(p['text'], c)))
        self.assertGreater(builder.artwork_alpha('star-ceiling'), builder.ARTWORK_ALPHA)  # visible, audit 2026-11-02
        materials = (builder.STATIC / 'theme-materials.css').read_text()
        rule = materials[materials.index('html[data-m-ground-artwork="star-ceiling"]'):]
        rule = rule[:rule.index('}')]
        self.assertIn('repeat', rule)
        self.assertNotIn('animation', rule)  # no new continuous motion
        self.assertNotIn('star-ceiling', json.dumps(contract['limits']['continuous']))

    def test_christmas_dresses_the_season_and_leaves_the_money_alone(self):
        """Christmas (Google Play product christmas; owner, 2026-12-04/05): a garland that twinkles as its one motion, a red bow
        over the lead card's edge, its lights and snow in the Nile scene and nothing behind the reading (owner, 2026-12-22).
        Its accent is candle gold at night and Nile by day,
        never green (green means money in, A03), and its festive red lives only in drawings."""
        contract = json.loads((builder.SOURCE / 'slots.json').read_text())
        day, day_parts = builder.load(builder.SOURCE / 'christmas.json')
        night, night_parts = builder.load(builder.SOURCE / 'christmas-night.json')
        self.assertEqual((day['tier'], night['tier'], night['item']), ('motion', 'motion', 'christmas'))
        for name in ('garland', 'ribbon-bow', 'cookie-tree'):
            self.assertEqual(builder.drawings()[name].parent.name, 'christmas')
            self.assertIn('ornament', builder.drawing_keys(name))
        for parts in (day_parts, night_parts):
            p = parts['palette']
            self.assertEqual((parts['header']['finish'], parts['header']['thread'], parts['hero']['artwork']),
                             ('garland', 'slow-twinkle', 'ribbon-bow'))
            self.assertFalse(builder.rose(p[parts['controls']['fill']]))  # Add wears the accent
            for key, colour in p.items():  # the ornament red is used by drawings only, never by a part
                if colour == p['ornament'] and key != 'ornament':
                    self.fail(f'{key} wears the ornament red')
            self.assertNotIn('ornament', {v for slot, spec in contract['slots'].items() if slot != 'palette'
                                          for k, v in parts[slot].items() if k in spec.get('paint', [])})
        self.assertEqual((night_parts['palette']['accent'], day_parts['palette']['accent']), ('#E9C46A', '#0A2442'))
        for parts in (day_parts, night_parts):  # the tree and the snow ran behind the page's words
            self.assertEqual((parts['ground']['texture'], parts['ground']['artwork']), ('none', 'none'))
        # the bow is a sticker on the card's edge, clear of every reading: shown whole, and not mixed into the text's ground
        self.assertEqual(builder.artwork_alpha('ribbon-bow'), 100)
        p = night_parts['palette']
        self.assertEqual(builder.under_artwork(p['raised'], p, 'ribbon-bow'), p['raised'])
        css = builder.compile_theme(night, night_parts, contract)
        self.assertIn('--m-pigment-ornament: #E5484D;', css)
        self.assertIn('--m-header-frieze: url("data:image/svg+xml,', css)
        self.assertNotIn('--m-pigment-ornament', builder.compile_theme(*builder.load(builder.SOURCE / 'dendera.json'), contract))
        materials = (builder.STATIC / 'theme-materials.css').read_text()
        self.assertIn('html[data-m-hero-artwork="ribbon-bow"]', materials)
        self.assertIn('@keyframes m-twinkle { from { opacity: .15; } to { opacity: .7; } }', materials)
        # the garland hangs in front of the PC header band's landscape; as the bar's own background it never showed
        self.assertIn('html[data-m-header-finish="garland"] .main > .topbar > .topbar-main::before {', materials)
        self.assertNotIn('html[data-m-header-finish="garland"] .main > .topbar {', materials)
        # pine and candlelight are the drawing's own colours, one set per side, and never a part's
        self.assertIn(builder.NATURAL['dark']['pine'][1:], css.split('--m-header-frieze: ')[1].split(';\n')[0])
        self.assertFalse({c for side in builder.NATURAL.values() for k, c in side.items() if k.startswith('pine')}
                         & (set(day_parts['palette'].values()) | set(night_parts['palette'].values())))

    def test_the_season_in_the_nile_scene_is_hidden_until_a_theme_shows_it(self):
        """Owner, 2026-12-22: Christmas dresses the scene (a star on the pyramid, lights on the palms). The drawing ships in
        the page, so every other theme must keep it hidden, and it keeps clear of the PC's controls and the phone's date."""
        scene = (ROOT / 'lightning/ui/templates/partials/welcome_scene.html').read_text()
        self.assertEqual(scene.count('display="none"'), 2)  # the sky's dressing and the boat's lantern
        materials = (builder.STATIC / 'theme-materials.css').read_text()
        self.assertEqual(materials.count('.season { display: inline; }'), 1)
        self.assertIn('html[data-m-header-finish="garland"] :is(.pc-welcome-scene, .phone-welcome-scene) .season { display: inline; }', materials)
        self.assertIn('.phone-welcome-scene .season-wide { display: none; }', materials)
        self.assertNotIn('.season', materials[materials.index('@media (prefers-reduced-motion: reduce)'):])  # it never moves

    def test_christmas_gives_every_section_of_the_phone_its_own_scene(self):
        """Owner, 2026-12-29: Christmas looked too much like the normal app. Its pictures are fetched only while it is worn,
        every one exists, the words on each sky read at 4.5:1 or better, and Add is the snowflake that carries its plus."""
        css = (builder.STATIC / 'christmas.css').read_text()
        pictures = set(re.findall(r'url\("([^"]+)"\)', css))
        self.assertTrue(all((builder.STATIC / name).is_file() for name in pictures), pictures)
        made = {f'cosmetics/assets/christmas/scenes/{f.name}' for f in (builder.STATIC / 'cosmetics/assets/christmas/scenes').iterdir()}
        self.assertEqual(pictures, made)
        for sky in ('home', 'spend', 'plan', 'money', 'inv'):
            rule = re.search(rf'& \.rv-sky-{sky} {{([^}}]+)}}', css).group(1)
            self.assertIn(f'--x-scene:url("cosmetics/assets/christmas/scenes/{sky}.webp")', rule)
            for tone in re.findall(r'--t[01]:(#\w{6})', rule):
                self.assertGreaterEqual(builder.contrast('#FFFFFF', tone), 7)
        self.assertRegex(css, r'\.phone-add-disc[^{]*\{ background:#1D6FAE url\("cosmetics/assets/christmas/scenes/add\.webp"\)')
        self.assertIn('animation:none !important', css[css.index('prefers-reduced-motion'):])
        scenes = (ROOT / 'lightning/ui/templates/partials/river_scenes.html').read_text()
        self.assertEqual(scenes.count('class="z-boat"'), 5)  # the phone's five drawings keep their boat

    def test_opened_rows_sit_on_their_card_in_every_theme(self):
        """2026-12-22: Bills due opened white on white on every dark theme."""
        surfaces = (builder.STATIC / 'theme-surfaces.css').read_text()
        self.assertIn('.main .overview-disclosure-body { background: transparent; }', surfaces)

    def test_rejects_unreadable_card_and_button(self):
        for part, key, value in [('cards', 'surface', 'text'), ('controls', 'label', 'accent')]:
            with self.subTest(part=part):
                self.setUp()
                self.manifest['parts'][part][key] = value
                with self.assertRaises(ValueError):
                    self.validate()

    def test_each_paid_theme_fills_exactly_its_tier(self):
        """themes.md section 7: recolour, then texture, then animation. Every paid manifest names its store tier (the
        website's catalog_items row) and the build checks it fills exactly that tier (BT-8U7)."""
        paid = [path for path in sorted(builder.SOURCE.glob('*.json'))
                if json.loads(path.read_text()).get('status') == 'paid']
        self.assertGreaterEqual(len(paid), 5)
        for path in paid:
            with self.subTest(theme=path.stem):
                manifest, _ = builder.load(path)
                self.assertIn(manifest['tier'], builder.TIERS)
        registry = {t['id']: t for t in json.loads((ROOT / 'lightning/ui/static/themes.generated.json').read_text())}
        self.assertEqual(registry['dendera-night']['tier'], registry['dendera']['tier'])
        for theme, wrong in (('nile', 'motion'), ('cotton', 'palette'), ('papyrus', 'texture'), ('nile', None), ('nile', 'gold')):
            with self.subTest(theme=theme, tier=wrong), tempfile.TemporaryDirectory() as temp:
                manifest = json.loads((builder.SOURCE / f'{theme}.json').read_text())
                manifest['tier'] = wrong
                path = Path(temp) / 'theme.json'
                path.write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    builder.load(path)

    def test_held_keeps_its_hue_and_reads_on_every_theme_card(self):
        """BT-8U4: Azure held is generated per theme, same hue, at 4.5:1 on the card's darkest point and its tint."""
        import colorsys
        contract = json.loads((builder.SOURCE / 'slots.json').read_text())
        hls = lambda h: colorsys.rgb_to_hls(*(int(h[i:i+2], 16) / 255 for i in (1, 3, 5)))
        for path in sorted(builder.SOURCE.glob('*.json')):
            if path.name in ('slots.json', 'lightning-default.json'):
                continue
            manifest, parts = builder.load(path)
            p = parts['palette']
            card = builder.worst(p, parts, 'cards', p[parts['cards']['surface']], contract['limits'])
            css = builder.compile_theme(manifest, parts, contract)
            colour = css.split('--theme-held: ')[1][:7]
            with self.subTest(theme=manifest['id']):
                self.assertAlmostEqual(hls(colour)[0], hls(builder.HELD)[0], delta=0.01)
                self.assertGreaterEqual(builder.contrast(colour, card), 4.5)
                self.assertGreaterEqual(builder.contrast(colour, builder.mix(card, colour, builder.HELD_TINT)), 4.5)
        surfaces = (ROOT / 'lightning/ui/static/theme-surfaces.css').read_text()
        self.assertNotIn('#7FB2FF', surfaces.upper())
        self.assertIn('var(--theme-held)', surfaces)

    def test_positive_keeps_its_hue_and_reads_on_every_theme_card(self):
        """NF-10C3: the app's green is generated per theme, same hue, at 4.5:1 on the card's worst point, and the
        surface adapter wears it for gains and income text."""
        import colorsys
        contract = json.loads((builder.SOURCE / 'slots.json').read_text())
        hls = lambda h: colorsys.rgb_to_hls(*(int(h[i:i+2], 16) / 255 for i in (1, 3, 5)))
        for path in sorted(builder.SOURCE.glob('*.json')):
            if path.name in ('slots.json', 'lightning-default.json'):
                continue
            manifest, parts = builder.load(path)
            p = parts['palette']
            card = builder.worst(p, parts, 'cards', p[parts['cards']['surface']], contract['limits'])
            colour = builder.compile_theme(manifest, parts, contract).split('--theme-positive: ')[1][:7]
            with self.subTest(theme=manifest['id']):
                self.assertAlmostEqual(hls(colour)[0], hls(builder.POSITIVE)[0], delta=0.01)
                self.assertGreaterEqual(builder.contrast(colour, card), 4.5)
        surfaces = (ROOT / 'lightning/ui/static/theme-surfaces.css').read_text()
        for token in ('--positive', '--pos'):
            self.assertIn(f'{token}: var(--theme-positive)', surfaces)

    def test_money_is_not_recoloured(self):
        self.manifest['parts']['cards']['border'] = 'accent'
        manifest, parts = self.validate()
        css = builder.compile_theme(manifest, parts, json.loads((builder.SOURCE / 'slots.json').read_text()))
        self.assertIn('--theme-card-border: #E6B450', css)
        for token in ['--positive:', '--rose:', '--azure:', '--chart-equity:', '--pos:', '--neg:']:
            self.assertNotIn(token, css)
        # the theme's own money colours are offered as tint sources only, under their own names
        self.assertIn('--theme-income: ', css)
        self.assertIn('--theme-expense: ', css)

    def test_both_shells_boot_before_layout_styles(self):
        source = (ROOT / 'lightning/ui/templates/base.html').read_text()
        self.assertLess(source.index('partials/theme_head.html'), source.index("static_url('style.rtl.css'"))
        self.assertLess(source.index("static_url('style.rtl.css'"), source.index("static_url('themes.generated.css')"))
        # BT-8U5: every static file in both shells carries its content hash; nobody bumps ?v= by hand
        head = (ROOT / 'lightning/ui/templates/partials/theme_head.html').read_text()
        for text in (source, head, (ROOT / 'lightning/ui/templates/phone/base.html').read_text()):
            self.assertNotRegex(text, r'/static/[^"]+\?v=\d')
        from lightning.ui.web import static_url
        import hashlib
        self.assertEqual(static_url('theme-runtime.js'), '/static/theme-runtime.js?v=' + hashlib.sha256(
            (ROOT / 'lightning/ui/static/theme-runtime.js').read_bytes()).hexdigest()[:12])
        with self.assertRaises(ValueError):
            static_url('../web.py')
        phone = (ROOT / 'lightning/ui/templates/phone/base.html').read_text()
        self.assertLess(phone.index('partials/theme_head.html'), phone.index('phone_css_src'))
        from lightning.ui.web import PHONE_CSS
        self.assertLess(PHONE_CSS.index('phone-base{rtl}.css'), PHONE_CSS.index('themes.generated.css'))  # 3AY4: the phone's own base


def test_profile_preference_survives_new_app_and_rejects_unknown_theme(c):
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app
    first = TestClient(create_app(c))
    assert first.post('/settings/theme', data={'theme': 'royal-obsidian-gold'}).status_code == 204
    # A fresh client has no browser storage; the server restores before head scripts.
    second = TestClient(create_app(c))
    source = second.get('/settings').text
    assert '<meta name="lightning-theme" content="royal-obsidian-gold">' in source
    assert second.post('/settings/theme', data={'theme': 'not-bundled'}).status_code == 400
    assert c.settings.get('appearance_theme') == 'royal-obsidian-gold'
    assert second.post('/settings/theme', data={'theme': 'lightning-default'}).status_code == 204
    assert c.settings.get('appearance_theme') == 'lightning-default'



def test_follow_night_is_kept_by_the_profile_across_launches(c):
    """BT-8U3: the PC's origin changes at every launch, so the switch lives in the profile and arrives in the head."""
    from fastapi.testclient import TestClient
    from lightning.ui.web import create_app
    first = TestClient(create_app(c))
    assert '<meta name="lightning-follow-night" content="0">' in first.get('/settings').text
    assert first.post('/settings/theme/night', data={'on': '1'}).status_code == 204
    assert c.settings.get('appearance_follow_night') == '1'
    second = TestClient(create_app(c))
    assert '<meta name="lightning-follow-night" content="1">' in second.get('/settings').text
    assert second.post('/settings/theme/night', data={'on': 'anything'}).status_code == 204
    assert c.settings.get('appearance_follow_night') == '0'
    assert second.post('/settings/theme/night', data={'on': 'night'}).status_code == 204  # IV-10F7: night by choice
    assert c.settings.get('appearance_follow_night') == 'night'
    assert '<meta name="lightning-follow-night" content="night">' in second.get('/settings').text


if __name__ == '__main__':
    unittest.main()


def test_add_is_never_rose_and_each_paid_theme_has_a_phone_signature():
    """IV-10G: Add takes the action colour unless it reads as rose (A03), then Ink; paid heroes draw a phone band;
    Papyrus's one motion on the phone is the header thread."""
    assert builder.rose('#A8401C') and builder.rose('#B23A5B') and not builder.rose('#E6B450') and not builder.rose('#1F3F8C')
    css = (ROOT / 'lightning/ui/static/themes.generated.css').read_text()
    cotton = css[css.index(':root[data-theme="cotton"]'):]
    assert '--theme-add: #161616;' in cotton[:cotton.index('}')]
    papyrus = css[css.index(':root[data-theme="papyrus"]'):]
    assert '--theme-add: #E6B450;' in papyrus[:papyrus.index('}')]
    materials = (ROOT / 'lightning/ui/static/theme-materials.css').read_text()
    assert '.phone-hero::before' in materials and 'inset: -12px calc(-1 * var(--c-side, 16px)) -12px' in materials
    assert 'html.phone[data-m-hero-sheen="edge-glint"][data-m-header-thread="none"] .phone-appbar' in materials
    assert 'var(--theme-add, var(--c-nile))' in materials


def test_answering_motions_stay_quiet_and_stop_under_reduced_motion():
    """Owner, 2026-11-12: motions that answer you are polished but never flashy. The card light fades to at most 6%,
    a press is a 1px settle with no scale, a dialog leaves with a short fade, the equip sweep peaks under 20%, and
    none of them loops or runs under reduced motion. PC pages cross-fade like the phone's."""
    import re
    materials = (ROOT / 'lightning/ui/static/theme-materials.css').read_text()
    motion, reduced = materials.split('@media (prefers-reduced-motion: reduce)')
    light = [int(n) for n in re.findall(r'--lt-a: (\d+)%', motion)]
    assert light and max(light) <= 6
    press = motion[motion.index('.btn.primary:active {'):]
    assert 'translateY(1px)' in press[:press.index('}')] and 'scale' not in press[:press.index('}')]
    assert '@starting-style' in motion and 'display .14s allow-discrete' in motion
    sweep = motion[motion.index('.theme-unveil {'):]
    assert max(int(n) for n in re.findall(r'(\d+)%, transparent\)', sweep[:sweep.index('}')])) < 20
    for stopped in ('dialog::backdrop { transition: none', '.btn.primary:active { transform: none; transition: none; }',
                    'html[data-m-cards-hover="light"]', '.theme-unveil { display: none; }'):
        assert stopped in reduced
    for name in ('style.css', 'style.rtl.css'):
        pc = (ROOT / 'lightning/ui/static' / name).read_text()
        fade = pc[pc.index('@view-transition { navigation: auto; }'):]
        assert 'view-transition-name: pc-side' in fade and 'animation-duration: 140ms' in fade
        assert 'prefers-reduced-motion: reduce' in fade and 'animation: none' in fade


def test_phone_answering_motions_are_the_phones_own():
    """Owner, 2026-11-12: animation on the phone is the phone's. The PC dialog rise and button press settle never reach
    the phone; the phone's sheet travels from the bottom edge (no fade, no scale), a tapped row takes a pigment wash,
    and all of it is dropped under reduced motion."""
    materials = (ROOT / 'lightning/ui/static/theme-materials.css').read_text()
    assert 'html:not(.phone)[data-m-overlays-enter="rise"] dialog.app-popup {' in materials
    assert 'html:not(.phone)[data-m-controls-press="sheen"] .btn.primary:active' in materials
    phone = materials[materials.index('Phone: its own answering motions'):]
    phone = phone[:phone.index('/* ---------- Menus')]
    assert phone.index('@media (prefers-reduced-motion: no-preference)') < phone.index('dialog.phone-sheet')
    sheet = phone[phone.index('dialog.phone-sheet {'):phone.index('@starting-style')]
    assert 'translateY(100%)' in sheet and 'scale' not in sheet and 'opacity' not in sheet
    assert 'var(--m-pigment-hero, var(--accent)) 7%' in phone and ':active' in phone
    # An exit needs something to show: the popup keeps its content until it has left, and a swiped sheet closes in one move.
    app = (ROOT / 'lightning/ui/static/popup.js').read_text()
    assert 'if (reopening || getComputedStyle(dialog).display === "none") content.replaceChildren();' in app
    gestures = (ROOT / 'lightning/ui/static/phone-gestures.js').read_text()
    assert 'if (dialog && dialog.open) frame.style.transform = "";' in gestures


def test_the_phone_draws_no_ground_artwork():
    """Owner, 2026-11-12: on the phone a theme's drawing lives in the hero band only; the ground keeps its texture."""
    materials = (ROOT / 'lightning/ui/static/theme-materials.css').read_text()
    assert 'html.phone[data-m-ground-artwork]:not(#_) body::after { content: none; }' in materials
    assert materials.count('html.phone[data-m-ground-artwork') == 1
    assert '.phone-hero::before' in materials  # the band that carries the hero's drawing


def test_the_phone_header_moves_on_the_compositor_only():
    """Owner, 2026-11-13: the sticky phone bar repainted every frame while its thread moved a background. Each looping
    motion on the phone's bar now moves its own pseudo-element by transform or opacity; the bar itself never animates."""
    import re
    materials = (ROOT / 'lightning/ui/static/theme-materials.css').read_text()
    body = materials[:materials.index('@media (prefers-reduced-motion: reduce)')]
    keyframes = dict(re.findall(r'@keyframes ([\w-]+) \{(.*?)\}\s*\}', body, re.S))
    moving = 0
    for selectors, rule in re.findall(r'([^{}]+)\{([^{}]*)\}', re.sub(r'@keyframes [\w-]+ \{.*?\}\s*\}', '', body, flags=re.S)):
        found = re.search(r'animation:\s*([\w-]+)', rule)
        if '.phone-appbar' not in selectors or not found:
            continue
        for selector in selectors.split(','):
            if '.phone-appbar' in selector:
                assert re.search(r'\.phone-appbar(:not\(#_\))?::(before|after)\s*$', selector.strip()), selector
        frames = keyframes[found.group(1)]
        assert set(re.findall(r'([a-z-]+)\s*:', frames)) in ({'transform'}, {'opacity'}), found.group(1)  # compositor only
        moving += 1
    assert moving == 3  # security-thread (Papyrus's edge-glint carries it), pigment-thread and Christmas's slow-twinkle
    reduced = materials[materials.index('@media (prefers-reduced-motion: reduce)'):]
    assert '.phone-appbar::after { animation: none; }' in reduced
