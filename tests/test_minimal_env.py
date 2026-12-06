"""Core Chinese systems must work without swisseph, streamlit or network."""

import json
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

CHILD = textwrap.dedent('''
    import importlib.abc, json, socket, sys
    from datetime import datetime
    from pathlib import Path
    from xml.etree import ElementTree

    ROOT = Path(sys.argv[1])
    BLOCKED = {"swisseph", "streamlit"}

    class Blocker(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name.partition(".")[0] in BLOCKED:
                raise ModuleNotFoundError(f"No module named {name!r}", name=name)
            return None

    sys.meta_path.insert(0, Blocker())

    def no_network(*args, **kwargs):
        raise OSError("network disabled in minimal-env test")

    socket.socket.connect = no_network
    socket.socket.connect_ex = no_network

    import destiny_calculator as dc

    birth = dc.BirthData(datetime(2000, 8, 16, 4), dc.get_city("臺北"), "female")
    query = datetime(2026, 10, 28, 12)
    bazi = dc.calculate_bazi(birth, query)
    ziwei = dc.calculate_ziwei(birth, query)
    heluo = dc.calculate_heluo(birth)

    ElementTree.fromstring(dc.render_bazi_svg(bazi))
    ElementTree.fromstring(dc.render_ziwei_svg(ziwei))
    report = json.loads(dc.export_report_json((bazi, ziwei)))
    heluo_json = json.loads(dc.export_chart_json(heluo))

    errors = {}
    for name in ("calculate_western", "calculate_jyotish", "calculate_qizheng"):
        try:
            getattr(dc, name)(birth, ephemeris_path=ROOT / "data" / "ephemeris")
            errors[name] = None
        except Exception as e:
            errors[name] = [type(e).__name__, str(e)]

    print(json.dumps({
        "module_file": dc.__file__,
        "report_keys": sorted(report),
        "heluo_keys": sorted(heluo_json),
        "errors": errors,
        "blocked_loaded": sorted(
            m for m in sys.modules if m.partition(".")[0] in BLOCKED
        ),
    }))
''')


class MinimalEnvironmentTest(unittest.TestCase):
    def test_core_systems_work_without_optional_deps_or_network(self):
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(
                [str(SRC), os.environ.get("PYTHONPATH", "")]
            ).rstrip(os.pathsep),
            "PYTHONIOENCODING": "utf-8",
        }
        proc = subprocess.run(
            [sys.executable, "-c", CHILD, str(ROOT)],
            cwd=ROOT, env=env, capture_output=True, text=True,
            timeout=180, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip().splitlines()[-1])

        # Guards against a venv .pth pointing at another checkout.
        self.assertTrue(
            Path(out["module_file"]).resolve().is_relative_to(SRC.resolve()),
            out["module_file"],
        )
        self.assertLessEqual({"birth", "results", "schema_version"}, set(out["report_keys"]))
        self.assertTrue(out["heluo_keys"])
        for name, err in out["errors"].items():
            with self.subTest(name):
                self.assertIsNotNone(err, f"{name} unexpectedly succeeded")
                self.assertEqual(err[0], "ValueError", err)
                self.assertIn("western", err[1])
        self.assertEqual(out["blocked_loaded"], [])


if __name__ == "__main__":
    unittest.main()
