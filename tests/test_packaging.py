from fnmatch import fnmatch
from pathlib import Path
import tomllib
import unittest

ROOT = Path(__file__).resolve().parent.parent


def _dir_prefix(directory: str) -> str:
    cleaned = directory.strip("/")
    return "" if cleaned in ("", ".") else f"{cleaned}/"


def _manifest_includes(rel_path: str, lines) -> bool:
    included = False
    path = rel_path.strip("/")
    basename = path.rsplit("/", 1)[-1]
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        directive, *args = line.split()
        if directive == "include":
            if any(fnmatch(path, pat) for pat in args):
                included = True
        elif directive == "exclude":
            if any(fnmatch(path, pat) for pat in args):
                included = False
        elif directive in ("recursive-include", "recursive-exclude"):
            prefix = _dir_prefix(args[0])
            if path.startswith(prefix) and any(fnmatch(basename, pat) for pat in args[1:]):
                included = directive == "recursive-include"
        elif directive in ("graft", "prune"):
            if path.startswith(_dir_prefix(args[0])):
                included = directive == "graft"
        elif directive in ("global-include", "global-exclude"):
            if any(fnmatch(basename, pat) for pat in args):
                included = directive == "global-include"
        else:
            raise ValueError(f"Unknown MANIFEST.in directive: {directive!r}")
    return included


class PackagingManifestTest(unittest.TestCase):
    def _manifest_lines(self) -> list[str]:
        return (ROOT / "MANIFEST.in").read_text(encoding="utf-8").splitlines()

    def test_manifest_in_exists(self):
        self.assertTrue((ROOT / "MANIFEST.in").is_file())

    def test_every_test_fixture_is_included_in_sdist(self):
        fixtures = [p for p in sorted((ROOT / "tests" / "fixtures").iterdir()) if p.is_file()]
        self.assertTrue(fixtures, "Expected at least one fixture under tests/fixtures/")
        lines = self._manifest_lines()
        for fixture in fixtures:
            rel_path = f"tests/fixtures/{fixture.name}"
            with self.subTest(fixture=rel_path):
                self.assertTrue(
                    _manifest_includes(rel_path, lines),
                    f"MANIFEST.in does not include {rel_path}",
                )

    def test_private_and_large_files_are_not_included(self):
        lines = self._manifest_lines()
        excluded_paths = (
            "PLAN.md",
            "data/ephemeris/sepl_18.se1",
            "data/ephemeris/ephemeris_manifest.json",
        )
        for rel_path in excluded_paths:
            with self.subTest(path=rel_path):
                self.assertFalse(
                    _manifest_includes(rel_path, lines),
                    f"MANIFEST.in must not include {rel_path}",
                )

    def test_wheel_package_data_still_declared(self):
        with (ROOT / "pyproject.toml").open("rb") as handle:
            config = tomllib.load(handle)
        self.assertEqual(
            config["tool"]["setuptools"]["package-data"]["destiny_calculator"],
            ["data/*.json"],
        )
        data_files = sorted((ROOT / "src" / "destiny_calculator" / "data").glob("*.json"))
        self.assertTrue(data_files, "Expected JSON data files in src/destiny_calculator/data/")
        for data_file in data_files:
            self.assertTrue(data_file.is_file(), f"Missing package data file: {data_file}")


if __name__ == "__main__":
    unittest.main()
