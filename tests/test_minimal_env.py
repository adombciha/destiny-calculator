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

SUBMODULE_AND_REPORT_CHILD = textwrap.dedent('''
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
    socket.socket.sendto = no_network
    socket.getaddrinfo = no_network

    import destiny_calculator as dc
    from destiny_calculator.bazi import calculate_bazi
    from destiny_calculator.charts import render_bazi_svg, render_ziwei_svg
    from destiny_calculator.cities import list_cities
    from destiny_calculator.export import export_chart_json, export_report_json
    from destiny_calculator.heluo import calculate_heluo
    from destiny_calculator.models import BirthData, BirthPlace
    from destiny_calculator.calendar_rules import resolve_local_time
    from destiny_calculator.timing import timing_window
    from destiny_calculator.ziwei import calculate_ziwei

    cities = list_cities()
    local = datetime(2024, 11, 3, 1, 30)
    resolved = resolve_local_time(local, "America/New_York", fold=1)
    birth = BirthData(local, BirthPlace("New York", 40.7, -74.0, "America/New_York"), "male", fold=0)
    bazi = calculate_bazi(birth, local, fold=1)
    ziwei = calculate_ziwei(birth, local, fold=1)
    heluo = calculate_heluo(birth)
    window = timing_window(heluo.periods, resolved, (1, 1))

    svg_tags = [
        ElementTree.fromstring(render_bazi_svg(bazi)).tag,
        ElementTree.fromstring(render_ziwei_svg(ziwei)).tag,
    ]

    missing_ephem = str(ROOT / "nonexistent-ephemeris")
    errors = {}
    for name in ("calculate_western", "calculate_jyotish", "calculate_qizheng"):
        try:
            getattr(dc, name)(birth, ephemeris_path=missing_ephem)
            errors[name] = None
        except Exception as e:
            errors[name] = [type(e).__name__, str(e)]

    bazi_single = json.loads(export_chart_json(bazi))
    ziwei_single = json.loads(export_chart_json(ziwei))
    report = json.loads(
        export_report_json(
            (bazi, ziwei, heluo),
            errors={
                name.removeprefix("calculate_"): val[1]
                for name, val in errors.items()
                if val is not None
            },
            timing_years=(1, 1),
        )
    )

    print(json.dumps({
        "module_file": dc.__file__,
        "city_count": len(cities),
        "window_period_count": len(window.periods),
        "svg_tags": svg_tags,
        "bazi_status": bazi_single["results"]["bazi"]["status"],
        "ziwei_status": ziwei_single["results"]["ziwei"]["status"],
        "report_statuses": {k: v["status"] for k, v in report["results"].items()},
        "report_errors": report["errors"],
        "heluo_has_timing": "timing" in report["results"]["heluo"]["data"],
        "errors": errors,
        "blocked_loaded": sorted(
            m for m in sys.modules if m.partition(".")[0] in BLOCKED
        ),
    }))
''')


class MinimalEnvironmentTest(unittest.TestCase):
    def _run_child(self, script: str) -> dict:
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(
                [str(SRC), os.environ.get("PYTHONPATH", "")]
            ).rstrip(os.pathsep),
            "PYTHONIOENCODING": "utf-8",
        }
        proc = subprocess.run(
            [sys.executable, "-c", script, str(ROOT)],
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
        self.assertEqual(out["blocked_loaded"], [])
        return out

    def test_core_systems_work_without_optional_deps_or_network(self):
        out = self._run_child(CHILD)
        self.assertLessEqual({"birth", "results", "schema_version"}, set(out["report_keys"]))
        self.assertTrue(out["heluo_keys"])
        for name, err in out["errors"].items():
            with self.subTest(name):
                self.assertIsNotNone(err, f"{name} unexpectedly succeeded")
                self.assertEqual(err[0], "ValueError", err)
                self.assertIn("western", err[1])

    def test_submodules_missing_ephemeris_and_combined_error_report_in_minimal_env(self):
        out = self._run_child(SUBMODULE_AND_REPORT_CHILD)
        self.assertGreater(out["city_count"], 0)
        self.assertGreater(out["window_period_count"], 0)
        for tag in out["svg_tags"]:
            self.assertTrue(tag.endswith("svg"), tag)
        self.assertEqual(out["bazi_status"], "ok")
        self.assertEqual(out["ziwei_status"], "ok")
        self.assertTrue(out["heluo_has_timing"])
        self.assertEqual(
            out["report_statuses"],
            {
                "bazi": "ok",
                "ziwei": "ok",
                "heluo": "ok",
                "western": "error",
                "jyotish": "error",
                "qizheng": "error",
            },
        )
        self.assertEqual(
            {item["system"] for item in out["report_errors"]},
            {"western", "jyotish", "qizheng"},
        )
        for item in out["report_errors"]:
            self.assertEqual(item["code"], "calculation_failed")
            self.assertIn("western", item["message"])
        for name, err in out["errors"].items():
            with self.subTest(name):
                self.assertIsNotNone(err, f"{name} unexpectedly succeeded")
                self.assertEqual(err[0], "ValueError", err)
                self.assertIn("western", err[1])


if __name__ == "__main__":
    unittest.main()
