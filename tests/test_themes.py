"""Webbläsarprov för valbara teman och ⚡ Effekter. Enbart fiktiva uppgifter."""
import unittest

from tests import test_ui

BASIC = ("system", "light", "dark")
EFFECTS = ("y2k", "synth", "aurora")
PLAIN = ("midnatt", "skog", "nordic", "papper")
OWN = EFFECTS + PLAIN
LIGHT = ("nordic", "papper")
TOKENS = ("bg", "surface", "surface-2", "border", "border-strong", "text", "text-2", "text-3", "accent", "accent-soft",
          "accent-text", "good", "good-soft", "bad", "bad-soft", "warn", "warn-soft", "series-1", "series-2", "series-3",
          "shadow", "focus")
# Standardtemats färger före de nya temana. Ett medvetet byte av standard ska ändras även här.
STANDARD = {"light": ("#f5f6f8", "#ffffff", "#191919", "#1b64be"), "dark": ("#111315", "#191b1e", "#efefef", "#4b9bf0")}


def luminance(color):
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in parts)
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    low, high = sorted((luminance(a), luminance(b)))
    return (high + .05) / (low + .05)


@unittest.skipIf(test_ui.sync_playwright is None, "Playwright saknas")
class ThemeTest(unittest.TestCase):
    def setUp(self):
        self.ui = test_ui.UiTest()
        self.ui.setUp()
        self.addCleanup(self.ui.tearDown)
        self.ui.c.setup()

    def open(self, width=1440, init=None, **kw):
        p = self.ui.page(width, 900, **kw)
        if init:
            p.add_init_script(init)
        p.goto(self.ui.base + "/")
        p.get_by_label("Användarnamn").fill("testare")
        p.get_by_label("Lösenord").fill(test_ui.PASSWORD)
        p.get_by_role("button", name="Logga in").click()
        p.wait_for_selector("text=Ingen budget för")
        self.go(p, "installningar")
        return p

    def go(self, p, view):
        p.goto(self.ui.base + "/#/" + view)
        if view == "installningar":
            test_ui.expect(p.locator("#set-theme")).to_be_visible()

    def tokens(self, p):
        return p.evaluate("""names => { const s = getComputedStyle(document.documentElement);
          return Object.fromEntries(names.map(n => [n, s.getPropertyValue("--" + n).trim()])); }""", TOKENS)

    def scan(self, p):
        return p.evaluate("""() => { const s = getComputedStyle(document.body, "::after");
          return [s.content, s.animationName]; }""")

    def test_choices_keep_standard_and_saved_values(self):
        p = self.open()
        theme = p.get_by_role("combobox", name="Tema", exact=True)
        test_ui.expect(theme).to_have_value("system")
        self.assertEqual(theme.locator("option").evaluate_all("els => els.map(e => e.value)"), list(BASIC + OWN))
        self.assertFalse(p.evaluate("document.documentElement.hasAttribute('data-theme')"))
        for scheme in ("light", "dark"):
            for saved in ("system", scheme):
                p.evaluate("t => localStorage.setItem('kronsynq-theme', t)", saved)
                p.emulate_media(color_scheme=scheme)
                p.reload()
                test_ui.expect(theme).to_have_value(saved)
                t = self.tokens(p)
                self.assertEqual((t["bg"], t["surface"], t["text"], t["accent"]), STANDARD[scheme], (scheme, saved))
        # Ett okänt sparat värde ska ge standard och inte ett tomt val.
        p.evaluate("localStorage.setItem('kronsynq-theme', 'constructor')")
        p.reload()
        test_ui.expect(theme).to_have_value("system")
        self.assertEqual(self.ui.errors, [])

    def test_themes_are_complete_and_readable(self):
        p = self.open()
        for theme in OWN:
            seen = []
            for scheme in ("light", "dark"):
                p.emulate_media(color_scheme=scheme)
                p.evaluate("t => chooseTheme(t)", theme)
                seen.append(self.tokens(p))
            t = seen[0]
            self.assertEqual(t, seen[1], (theme, "påverkas av systemets läge"))
            self.assertEqual(p.evaluate("getComputedStyle(document.documentElement).colorScheme"),
                             "light" if theme in LIGHT else "dark")
            text = [(f, b) for f in ("text", "text-2", "text-3", "accent", "good", "bad") for b in ("bg", "surface", "surface-2")]
            text += [(f, "accent-soft") for f in ("text", "text-2", "accent")]
            text += [(f, b) for f in ("text", "text-2") for b in ("good-soft", "bad-soft", "warn-soft")]
            text += [("good", "good-soft"), ("bad", "bad-soft"), ("warn", "warn-soft"), ("accent-text", "accent"), ("bg", "bad")]
            shapes = [("border-strong", "bg"), ("border-strong", "surface"), ("accent", "bg"), ("accent", "surface")]
            shapes += [(f"series-{n}", "surface") for n in (1, 2, 3)]
            for pairs, least in ((text, 4.5), (shapes, 3)):
                for front, back in pairs:
                    self.assertGreaterEqual(contrast(t[front], t[back]), least, (theme, front, back))
            if theme in EFFECTS:
                stops = p.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--fx-grad').match(/#[0-9a-f]{6}/g)")
                self.assertEqual(len(stops), 3)
                for stop in stops:
                    for other in ("bg", "surface", "accent-text"):
                        self.assertGreaterEqual(contrast(stop, t[other]), 4.5, (theme, stop, other))

    def test_effects_are_optional_and_respect_reduced_motion(self):
        p = self.open()
        root = p.locator("html")
        theme = p.get_by_role("combobox", name="Tema", exact=True)
        effects = p.get_by_role("checkbox", name="⚡ Effekter")
        test_ui.expect(effects).to_be_disabled()
        theme.select_option("y2k")
        test_ui.expect(root).to_have_attribute("data-theme", "y2k")
        test_ui.expect(effects).to_be_enabled()
        test_ui.expect(effects).not_to_be_checked()
        self.assertEqual(self.scan(p), ["none", "none"])
        effects.focus()
        p.keyboard.press("Space")
        test_ui.expect(p.locator("#set-status")).to_have_text("Effekter: sparat.")
        self.assertEqual(self.scan(p), ['""', "fx-scan"])
        p.reload()
        test_ui.expect(effects).to_be_checked()
        self.assertEqual(self.scan(p), ['""', "fx-scan"])
        # Lagret får varken fånga klick eller göra sidan längre.
        self.assertTrue(p.evaluate("""() => { const e = document.querySelector("#set-effects"), r = e.getBoundingClientRect();
          return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === e; }"""))
        self.assertTrue(p.evaluate("""() => { const r = document.documentElement, on = r.scrollHeight;
          r.removeAttribute("data-effects"); const off = r.scrollHeight; r.setAttribute("data-effects", ""); return on === off; }"""))
        p.emulate_media(reduced_motion="reduce")
        self.assertEqual(self.scan(p), ['""', "none"])
        p.emulate_media(reduced_motion="no-preference", forced_colors="active")
        self.assertEqual(self.scan(p), ["none", "none"])
        p.emulate_media(forced_colors="none", media="print")
        self.assertEqual(self.scan(p), ["none", "none"])
        p.emulate_media(media="screen")
        for other in PLAIN + BASIC:
            theme.select_option(other)
            test_ui.expect(effects).to_be_disabled()
            self.assertEqual(self.scan(p), ["none", "none"], other)
        theme.select_option("aurora")
        test_ui.expect(root).to_have_attribute("data-effects", "")
        effects.uncheck()
        test_ui.expect(root).not_to_have_attribute("data-effects", "")
        self.assertEqual(self.ui.errors, [])

    def test_focus_ring_is_visible_with_effects(self):
        p = self.open()
        p.evaluate("chooseEffects(true)")
        for theme in EFFECTS:
            p.evaluate("t => chooseTheme(t)", theme)
            p.evaluate("""() => { document.querySelector("#prov")?.remove();
              const b = h("button", {id:"prov", class:"btn primary"}, "Prov"); document.querySelector("#main").prepend(b); }""")
            p.locator("#main").focus()
            p.keyboard.press("Tab")
            test_ui.expect(p.locator("#prov")).to_be_focused()
            ring = p.locator("#prov").evaluate("e => getComputedStyle(e).boxShadow")
            self.assertRegex(ring, r"0px 0px 0px 2px.*0px 0px 0px 4px", theme)

    def test_header_button_keeps_the_own_theme_in_reach(self):
        p = self.open()
        button = p.get_by_role("button", name="Byt tema")
        theme = p.locator("#set-theme")
        for expected in ("light", "dark", "system"):  # oförändrad ordning utan eget färgtema
            button.click()
            test_ui.expect(theme).to_have_value(expected)
        theme.select_option("y2k")
        for expected in ("system", "light", "dark", "y2k"):
            button.click()
            test_ui.expect(theme).to_have_value(expected)
        test_ui.expect(p.locator(".toast").last).to_have_text("Tema: Y2K Cyber")

    def test_blocked_storage_still_changes_theme(self):
        p = self.open(init="""for (const k of ["getItem", "setItem"])
          Storage.prototype[k] = () => { throw new DOMException("nekad"); };""")
        p.locator("#set-theme").select_option("synth")
        test_ui.expect(p.locator("#set-status")).to_have_text("Tema gäller tills sidan laddas om.")
        p.locator("#set-effects").check()
        test_ui.expect(p.locator("html")).to_have_attribute("data-effects", "")
        self.assertEqual(self.ui.errors, [])

    def test_all_widths_fit(self):
        s, d, _ = self.ui.c.req("POST", "/api/items", {"year": 2025, "month": 1, "kind": "bill", "label": "Fiktiv hyra",
                                                       "budget": 870000, "recurring": True})
        self.assertEqual(s, 200, d)
        p = self.open()
        p.evaluate("chooseEffects(true)")
        for view, ready in (("installningar", "#set-theme"), ("manad/2025/1", ".hero .tile"), ("ar/2025", ".year-table")):
            self.go(p, view)
            test_ui.expect(p.locator(ready).first).to_be_visible()
            for width in (320, 390, 768, 1440):
                p.set_viewport_size({"width": width, "height": 844})
                for theme in OWN:
                    p.evaluate("t => chooseTheme(t)", theme)
                    self.assertTrue(p.evaluate("document.documentElement.scrollWidth <= innerWidth"), (view, width, theme))
                    test_ui.shot(p, f"tema-{view.split('/')[0]}-{width}-{theme}.png")
        self.assertEqual(self.ui.errors, [])


if __name__ == "__main__":
    unittest.main()
