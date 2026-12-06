import contextlib
import importlib.util
import io
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
EPHEMERIS = ROOT / "data" / "ephemeris"
HAS_WESTERN = importlib.util.find_spec("swisseph") is not None and all(
    (EPHEMERIS / name).is_file() for name in ("sepl_18.se1", "semo_18.se1")
)


def _python_blocks(text: str) -> list[str]:
    return re.findall(r"```python\n(.*?)```", text, re.S)


def _expected_output(block: str) -> list[str]:
    lines = block.splitlines()
    expected: list[str] = []
    for current_line, next_line in zip(lines, lines[1:]):
        if current_line.strip().startswith("print(") and next_line.startswith("# "):
            expected.append(next_line[2:])
    return expected


class ReadmeExamplesTest(unittest.TestCase):
    def test_readme_has_python_examples(self):
        blocks = _python_blocks(README.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(blocks), 4)

    def test_readme_python_examples_match_documented_output(self):
        blocks = _python_blocks(README.read_text(encoding="utf-8"))
        for index, block in enumerate(blocks):
            with self.subTest(block=index):
                if "calculate_western" in block and not HAS_WESTERN:
                    self.skipTest(
                        "Install the western extra and pinned ephemeris data to run the README western example."
                    )

                expected = _expected_output(block)
                if "print(" in block:
                    self.assertTrue(
                        expected,
                        f"README.md python block {index} has print() without expected output comments.",
                    )

                buf = io.StringIO()
                with contextlib.chdir(ROOT), contextlib.redirect_stdout(buf):
                    exec(
                        compile(block, f"README.md python block {index}", "exec"),
                        {"__name__": "__readme__"},
                    )

                self.assertEqual(buf.getvalue().splitlines(), expected)


if __name__ == "__main__":
    unittest.main()
