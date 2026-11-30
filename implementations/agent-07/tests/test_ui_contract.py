"""The browser app is part of the deliverable, so its contract is tested.

No browser automation is available in this environment, so these checks are
static: every element the script touches must exist, every endpoint it calls
must be routed, and no button may be a placeholder.
"""
import re
import unittest
from pathlib import Path
from jewelforge.api.server import app

WEB = Path(__file__).resolve().parents[1] / "web"
HTML = (WEB / "index.html").read_text()
JS = (WEB / "app.js").read_text()


def html_ids():
    return set(re.findall(r'id="([A-Za-z0-9_\-]+)"', HTML))


class UiContract(unittest.TestCase):
    def test_every_element_the_script_touches_exists(self):
        used = set(re.findall(r"\$\('([A-Za-z0-9_\-]+)'\)", JS))
        missing = sorted(used - html_ids())
        self.assertEqual(missing, [], f"app.js references missing elements: {missing}")

    def test_every_api_path_used_by_the_ui_is_routed(self):
        routes = {r.path for r in app.routes}
        normalised = {re.sub(r"\{[^}]+\}", "X", p) for p in routes}
        used = set()
        for m in re.finditer(r"`(/api/[^`]*)`", JS):
            used.add(m.group(1))
        for m in re.finditer(r"'(/api/[^']*)'", JS):
            used.add(m.group(1))
        self.assertTrue(used, "no API paths found in app.js")
        for p in sorted(used):
            p_norm = re.sub(r"\$\{[^}]+\}", "X", p)
            p_norm = re.sub(r"/\d+", "/X", p_norm)
            p_norm = re.compile(r"/[0-9a-f]{8,}").sub("/X", p_norm)
            self.assertIn(p_norm, normalised, f"UI calls unrouted endpoint {p} -> {p_norm}")

    def test_no_placeholder_buttons(self):
        for bad in ("TODO", "not implemented", "coming soon", "placeholder"):
            self.assertNotIn(bad.lower(), JS.lower(), f"app.js contains '{bad}'")
        for btn in re.findall(r"<button[^>]*id=\"([^\"]+)\"", HTML):
            # every button must have a click handler in app.js
            self.assertIn(f"$('{btn}')", JS, f"button #{btn} has no handler")

    def test_vendored_libraries_are_present_with_licence(self):
        for rel in ("vendor/three.module.js",
                    "vendor/addons/controls/OrbitControls.js",
                    "vendor/addons/environments/RoomEnvironment.js",
                    "vendor/addons/loaders/GLTFLoader.js",
                    "vendor/addons/loaders/OBJLoader.js",
                    "vendor/addons/loaders/STLLoader.js"):
            p = WEB / rel
            self.assertTrue(p.exists(), rel)
            self.assertGreater(p.stat().st_size, 1000, rel)
        licences = list((WEB / "vendor").glob("*LICENSE*"))
        self.assertTrue(licences, "vendored three.js must ship its MIT licence text")
        text = licences[0].read_text(errors="ignore").lower()
        self.assertTrue("mit" in text or "permission is hereby granted" in text)

    def test_pages_reference_only_local_assets(self):
        # the browser runs on the user's machine: no CDN, no localhost, no keys
        for text, name in ((HTML, "index.html"), (JS, "app.js")):
            self.assertIsNone(re.search(r"https?://(?!127\.0\.0\.1)[a-z0-9.-]+", text),
                              f"{name} loads a remote asset")
            self.assertNotIn("localhost", text, name)
            self.assertNotIn("api_key", text.lower(), name)

if __name__ == "__main__":
    unittest.main()
