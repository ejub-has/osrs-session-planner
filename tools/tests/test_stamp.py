import re
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.stamp_assets import stamp_html, stamp_js, stamp_site

ROOT = Path(__file__).resolve().parents[2]


class StampTests(unittest.TestCase):
    def test_js_imports(self):
        src = 'import { a } from "./levels.js";\nimport {b} from \'./x/y.js\';\nconst u = "./not-an-import.js";'
        out = stamp_js(src, "abc123")
        self.assertIn('from "./levels.js?v=abc123"', out)
        self.assertIn("from './x/y.js?v=abc123'", out)
        self.assertIn('"./not-an-import.js"', out)

    def test_html_assets(self):
        html = '<link rel="stylesheet" href="css/app.css"><script type="module" src="js/app.js"></script><a href="https://x/">'
        out = stamp_html(html, "v1")
        self.assertIn('href="css/app.css?v=v1"', out)
        self.assertIn('src="js/app.js?v=v1"', out)
        self.assertIn('href="https://x/"', out)

    def test_real_site_every_relative_import_is_stamped_once(self):
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)
            shutil.copy(ROOT / "index.html", site / "index.html")
            shutil.copytree(ROOT / "js", site / "js")
            self.assertGreater(stamp_site(site, "deadbeef"), 3)
            for path in (site / "js").glob("*.js"):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(re.findall(r'from\s*"\./[\w-]+\.js"', text), [], path.name)
                self.assertNotIn("?v=deadbeef?v=", text)
            self.assertIn('src="js/app.js?v=deadbeef"', (site / "index.html").read_text(encoding="utf-8"))

    def test_rejects_unsafe_versions(self):
        with self.assertRaises(ValueError):
            stamp_site(Path("."), 'x"; alert(1)')
