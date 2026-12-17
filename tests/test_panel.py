import json
from pathlib import Path
import shutil
import subprocess
import unittest

from tests._loader import load

_util = load("util")
unique_id_suffix = _util.unique_id_suffix

ROOT = Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "os_manager"


class PanelTest(unittest.TestCase):
    def test_unique_id_suffix(self) -> None:
        self.assertEqual(unique_id_suffix("abc_123", "abc_123_cpu_temperature"), "cpu_temperature")
        self.assertEqual(unique_id_suffix("abc_123", "abc_123_disk_/export/hdd"), "disk_/export/hdd")
        self.assertEqual(unique_id_suffix("abc_123", "other_key"), "other_key")
        self.assertEqual(unique_id_suffix("abc_123", None), "")

    def test_manifest_declares_panel_dependencies(self) -> None:
        manifest = json.loads((COMPONENT / "manifest.json").read_text())
        for dep in ("http", "frontend", "panel_custom", "websocket_api"):
            self.assertIn(dep, manifest["dependencies"])
        self.assertEqual(manifest["version"], "0.3.0")

    def test_panel_assets_exist_and_define_webcomponent(self) -> None:
        panel_py = (COMPONENT / "panel.py").read_text()
        self.assertIn('PANEL_URL = "os-manager"', panel_py)
        self.assertIn('PANEL_COMPONENT = "os-manager-panel"', panel_py)
        self.assertIn('f"{DOMAIN}/panel_data"', panel_py)
        js_path = COMPONENT / "frontend" / "os-manager-panel.js"
        js = js_path.read_text()
        self.assertIn("class OSManagerPanel extends HTMLElement", js)
        self.assertIn('customElements.define("os-manager-panel"', js)
        self.assertIn('type: `${DOMAIN}/panel_data`', js)
        self.assertIn("os-manager", panel_py)
        self.assertIn("_renderPowerCard(entry)", js)
        self.assertIn("_renderNetworkCard(entry)", js)
        self.assertIn('data-act="power-shutdown"', js)
        self.assertIn('data-act="wifi-connect"', js)
        self.assertIn('data-act="bt-connect"', js)

    def test_panel_js_syntax(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        result = subprocess.run(
            [node, "--check", str(COMPONENT / "frontend" / "os-manager-panel.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()