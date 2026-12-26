import importlib.util
import json
import re
import unittest
from datetime import UTC, date, datetime, time
from pathlib import Path
from unittest.mock import patch

from destiny_calculator import (
    BirthData,
    BirthPlace,
    calculate_bazi,
    calculate_birthday_card,
    calculate_heluo,
    calculate_ziwei,
    export_chart_json,
    export_report_json,
    get_city,
)

from destiny_calculator.ai_brief import TOPICS

HAS_UI = importlib.util.find_spec("streamlit") is not None
if HAS_UI:
    from streamlit.testing.v1 import AppTest

    from app_ui import load_report

QUERY_BOX = "也用報告當時的查詢時間"
FORM_KEYS = ("city", "birth_date", "birth_time", "gender", "birth_fold", "use_now", "query_fold", "ai_topic")


def demo_birth():
    return BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")


def demo_report():
    birth, query = demo_birth(), datetime(2026, 10, 28, 12, 34, 56)
    return export_report_json((calculate_bazi(birth, query), calculate_ziwei(birth, query))).encode()


def manual_birth(name="New York", latitude=40):
    place = BirthPlace(name, latitude, -74.006, "America/New_York")
    return BirthData(datetime(2000, 10, 29, 1, 30), place, "male", fold=1)


def manual_report(birth):
    query = birth.resolve_query_time(datetime(2020, 11, 1, 1, 15, 7, 123), fold=1)
    return export_report_json((calculate_birthday_card(birth),), query_datetime=query).encode()


def edited(data, *path, **changes):
    """The report with the object at path updated; a value of ... removes its key."""
    payload = json.loads(data)
    target = payload
    for key in path:
        target = target[key]
    for key, value in changes.items():
        if value is ...:
            del target[key]
        else:
            target[key] = value
    return json.dumps(payload).encode()


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class ReadReportTests(unittest.TestCase):
    def test_reads_demo_report_with_automatic_fold(self):
        loaded = load_report.read_report(demo_report())
        self.assertEqual(loaded.birth, demo_birth())
        self.assertIsNone(loaded.birth_fold)
        self.assertEqual(loaded.query, demo_birth().resolve_query_time(datetime(2026, 10, 28, 12, 34, 56)))
        self.assertIsNone(loaded.query_fold)

    def test_reads_manual_place_and_second_occurrence(self):
        birth = manual_birth()
        loaded = load_report.read_report(manual_report(birth))
        self.assertEqual(loaded.birth, birth)
        self.assertIs(type(loaded.birth.place.latitude), float)
        self.assertEqual(loaded.birth.utc_datetime, birth.utc_datetime)
        self.assertEqual(loaded.query.astimezone(UTC), datetime(2020, 11, 1, 6, 15, 7, tzinfo=UTC))
        self.assertEqual((loaded.birth_fold, loaded.query_fold), (1, 1))

    def test_reads_every_kind_of_single_chart_file(self):
        birth, query = demo_birth(), datetime(2026, 10, 28, 12)
        charts = {
            "bazi": calculate_bazi(birth, query),
            "ziwei": calculate_ziwei(birth, query),
            "heluo": calculate_heluo(birth),
            "birthday_card": calculate_birthday_card(birth),
        }
        for name, chart in charts.items():
            with self.subTest(name=name):
                loaded = load_report.read_report(export_chart_json(chart).encode())
                self.assertEqual(loaded.birth, birth)
                if name == "birthday_card":
                    self.assertIsNone(loaded.query)

    def test_accepts_v1_schema(self):
        data = edited(demo_report(), schema_version="destiny-report-v1")
        self.assertEqual(load_report.read_report(data).birth, demo_birth())

    def test_rejects_bad_files(self):
        good = demo_report()

        def birth(**changes):
            return edited(good, "birth", **changes)

        def place(**changes):
            return edited(good, "birth", "place", **changes)

        cases = {
            "not JSON": b"not json",
            "not UTF-8": b"\xff\xfe\x00",
            "deeply nested": b"[" * 100_000,
            "list": b"[]",
            "no schema": b'{"birth": {}}',
            "missing birth": edited(good, birth=...),
            "birth not an object": edited(good, birth=[]),
            "missing place": birth(place=...),
            "year 1899": birth(local_datetime="1899-12-31T04:00:00"),
            "year 2100": birth(local_datetime="2100-01-01T04:00:00"),
            "date only": birth(local_datetime="2000-08-16"),
            "seconds": birth(local_datetime="2000-08-16T04:00:30"),
            "offset": birth(local_datetime="2000-08-16T04:00:00+08:00"),
            "time not a string": birth(local_datetime=2000),
            "unknown zone": place(timezone="Mars/Olympus"),
            "overlong zone": place(timezone="x" * 10_000),
            "multibyte 100-char zone": place(timezone="中" * 90),
            "latitude 91": place(latitude=91),
            "latitude NaN": place(latitude=float("nan")),
            "latitude bool": place(latitude=True),
            "latitude string": place(latitude="25"),
            "surrogate name": place(name="\ud800"),
            "101-character name": place(name="x" * 101),
            "bad gender": birth(gender="other"),
            "ambiguous without fold": edited(
                manual_report(manual_birth()), "birth", fold=...
            ),
            "query before birth": edited(good, query_datetime="1999-01-01T00:00:00+08:00"),
            "query without offset": edited(good, query_datetime="2026-10-28T12:00:00"),
            "query near year 1": edited(good, query_datetime="0001-01-01T00:00:00+14:00"),
            "too large": b" " * (load_report.MAX_REPORT_BYTES + 1),
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError) as caught:
                    load_report.read_report(data)
                self.assertIs(type(caught.exception), ValueError)
                self.assertRegex(str(caught.exception), re.compile("[一-鿿]"))

    def test_reads_first_occurrence_and_converts_other_utc_offset(self):
        place = BirthPlace("x" * 100, 40, -74, "America/New_York")
        birth = BirthData(datetime(2000, 10, 29, 1, 30), place, "female", fold=0)
        # 2020-11-01T01:15:07-04:00 is the first occurrence (EDT), expressed in UTC here.
        query_utc = datetime(2020, 11, 1, 5, 15, 7, tzinfo=UTC)
        data = edited(manual_report(birth), query_datetime=query_utc.isoformat())
        loaded = load_report.read_report(data)
        self.assertEqual(loaded.birth, birth)
        self.assertIs(type(loaded.birth.place.longitude), float)
        self.assertEqual((loaded.birth_fold, loaded.query_fold), (0, 0))
        self.assertEqual(loaded.query.astimezone(UTC), query_utc)
        self.assertEqual(loaded.query.tzinfo, birth.resolved_datetime.tzinfo)

    def test_accepts_boundary_cases(self):
        good = demo_report()
        # Non-ambiguous time ignores an explicit fold=1 in the file.
        loaded = load_report.read_report(edited(good, "birth", fold=1))
        self.assertIsNone(loaded.birth_fold)
        # Missing query_datetime key (not only null) yields None.
        loaded = load_report.read_report(edited(good, query_datetime=...))
        self.assertIsNone(loaded.query)
        self.assertIsNone(loaded.query_fold)
        # Query instant equal to birth instant is allowed.
        same_as_birth = demo_birth().resolved_datetime.isoformat()
        loaded = load_report.read_report(edited(good, query_datetime=same_as_birth))
        self.assertEqual(loaded.query, demo_birth().resolved_datetime)
        # File at the exact byte limit is accepted.
        with patch("app_ui.load_report.MAX_REPORT_BYTES", len(good)):
            self.assertEqual(load_report.read_report(good).birth, demo_birth())

    def test_rejects_additional_edge_cases_without_echoing_contents(self):
        good = demo_report()
        ambiguous = manual_report(manual_birth())
        sentinel = "SENTINEL_SECRET_98765"

        def birth(**changes):
            return edited(good, "birth", **changes)

        def place(**changes):
            return edited(good, "birth", "place", **changes)

        cases = {
            "not JSON with sentinel": sentinel.encode(),
            "null JSON": b"null",
            "unknown schema": edited(good, schema_version=sentinel),
            "empty place name": place(name="   "),
            "missing place key": place(longitude=...),
            "longitude 181": place(longitude=181),
            "longitude inf": place(longitude=float("inf")),
            "longitude bool": place(longitude=False),
            "sentinel timezone": place(timezone=sentinel),
            "multibyte overlong zone": place(timezone="中" * 90),
            "missing gender": birth(gender=...),
            "sentinel gender": birth(gender=sentinel),
            "birth microseconds": birth(local_datetime="2000-08-16T04:00:00.123456"),
            "birth space separator": birth(local_datetime="2000-08-16 04:00:00"),
            "nonexistent DST birth": edited(
                ambiguous, "birth", local_datetime="2000-04-02T02:30:00", fold=0
            ),
            "ambiguous fold bool True": edited(ambiguous, "birth", fold=True),
            "ambiguous fold bool False": edited(ambiguous, "birth", fold=False),
            "ambiguous fold out of range": edited(ambiguous, "birth", fold=2),
            "ambiguous fold string": edited(ambiguous, "birth", fold="1"),
            "query overflows year 2099 in birth zone": edited(
                good, query_datetime="2099-12-31T23:59:59+00:00"
            ),
            "query overflows year 9999": edited(
                good, query_datetime="9999-12-31T23:59:59-14:00"
            ),
            "query date only": edited(good, query_datetime="2026-10-28"),
            "query non-string": edited(good, query_datetime=20261028),
            "query sentinel": edited(good, query_datetime=sentinel),
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(ValueError) as caught:
                    load_report.read_report(data)
                self.assertIs(type(caught.exception), ValueError)
                self.assertRegex(str(caught.exception), re.compile("[一-鿿]"))
                self.assertNotIn(sentinel, str(caught.exception))


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class LoadReportAppTests(unittest.TestCase):
    def setUp(self):
        # Keep every app test away from the real sign-in files and any Ollama server.
        for name, value in (("login_status", {"claude": False, "codex": False, "agy": False}), ("ollama_models", [])):
            patcher = patch(f"app_ui.ai_ask.{name}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def new_app(self):
        return AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30
        ).run()

    def load(self, app, data):
        app = app.file_uploader[0].upload("report.json", data, "application/json").run()
        self.assertFalse(app.exception)
        return app

    def submit(self, app):
        app = app.button(key="submit_birth").click().run()
        self.assertFalse(app.exception)
        return app

    @staticmethod
    def form(app):
        return {key: app.session_state[key] for key in FORM_KEYS}

    @staticmethod
    def query_box(app):
        return next(c for c in app.checkbox if c.label == QUERY_BOX)

    def test_loading_demo_report_restores_form_and_charts(self):
        app = self.new_app()
        defaults = self.form(app)
        original = self.submit(self.new_app()).session_state["report"]
        app.selectbox(key="city").set_value("高雄")
        app.date_input(key="birth_date").set_value(date(1990, 1, 2))
        app.time_input(key="birth_time").set_value(time(23, 30))
        app.selectbox(key="gender").set_value("男")
        app.selectbox(key="birth_fold").set_value("第二次")
        app.checkbox(key="use_now").uncheck().run()
        app = self.load(app, demo_report())
        self.assertEqual(self.form(app), defaults)
        report = self.submit(app).session_state["report"]
        self.assertEqual(report.birth, original.birth)
        for pillar in ("year", "month", "day", "hour"):
            self.assertEqual(
                getattr(report.charts["bazi"], pillar).gan_zhi, getattr(original.charts["bazi"], pillar).gan_zhi
            )
        soul_palace = lambda chart: next(p for p in chart.palaces if p.name == "命宮")
        self.assertEqual(soul_palace(report.charts["ziwei"]), soul_palace(original.charts["ziwei"]))

    def test_loading_manual_place_with_second_occurrence_restores_birth(self):
        birth = manual_birth()
        data = edited(manual_report(birth), "birth", "place", latitude=40)
        app = self.load(self.new_app(), data)
        self.assertEqual(app.selectbox(key="city").value, "手動地點")
        self.assertEqual(app.number_input(key="latitude").value, 40.0)
        self.assertEqual(app.selectbox(key="birth_fold").value, "第二次")
        self.assertTrue(any("第二次" in t.value for t in app.text))
        self.assertEqual(self.submit(app).session_state["report"].birth, birth)

    def test_built_in_name_with_other_coordinates_is_manual(self):
        data = edited(demo_report(), "birth", "place", latitude=24.0)
        app = self.load(self.new_app(), data)
        self.assertEqual(app.selectbox(key="city").value, "手動地點")
        self.assertEqual(app.text_input(key="place_name").value, "臺北")

    def test_report_query_time_is_optional(self):
        birth = manual_birth()
        app = self.load(self.new_app(), manual_report(birth))
        self.assertTrue(app.session_state["use_now"])
        self.assertFalse(self.query_box(app).value)
        app = self.query_box(app).check().run()
        self.assertFalse(app.session_state["use_now"])
        self.assertEqual(app.date_input(key="query_date").value, date(2020, 11, 1))
        self.assertEqual(app.time_input(key="query_time").value, time(1, 15, 7))
        self.assertEqual(app.selectbox(key="query_fold").value, "第二次")
        app = self.query_box(app).uncheck().run()
        self.assertTrue(app.session_state["use_now"])
        app = self.query_box(app).check().run()
        app = app.checkbox(key="use_now").check().run()
        self.assertFalse(self.query_box(app).value)
        app = self.query_box(app).check().run()
        query = self.submit(app).session_state["report"].query
        self.assertEqual(query.astimezone(UTC), datetime(2020, 11, 1, 6, 15, 7, tzinfo=UTC))

    def test_bad_file_shows_reason_and_keeps_the_form(self):
        good = demo_report()
        app = self.new_app()
        app.selectbox(key="city").set_value("手動地點").run()
        app.text_input(key="place_name").set_value("Demo place")
        app.date_input(key="birth_date").set_value(date(2001, 7, 2)).run()
        keys = FORM_KEYS + ("place_name", "timezone", "latitude", "longitude")
        before = {key: app.session_state[key] for key in keys}
        cases = {
            "not JSON": b"not json",
            "missing birth data": edited(good, birth=...),
            "date out of range": edited(good, "birth", local_datetime="1899-12-31T04:00:00"),
            "wrong time zone": edited(good, "birth", "place", timezone="Mars/Olympus"),
            "multibyte overlong zone": edited(good, "birth", "place", timezone="中" * 90),
            "too large": good,
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                limit = 10 if name == "too large" else load_report.MAX_REPORT_BYTES
                with patch("app_ui.load_report.MAX_REPORT_BYTES", limit):
                    app = self.load(app, data)
                self.assertEqual(len(app.error), 1)
                self.assertIn("表單內容沒有變更", app.error[0].value)
                self.assertFalse(app.success)
                self.assertEqual({key: app.session_state[key] for key in keys}, before)

    def test_loading_does_not_calculate_until_submitted(self):
        app = self.load(self.new_app(), demo_report())
        self.assertTrue(app.success)
        self.assertNotIn("report", app.session_state)

    def test_loading_from_the_sidebar_keeps_current_results_until_submitted(self):
        app = self.submit(self.new_app())
        before = app.session_state["report"]
        birth = manual_birth()
        app = self.load(app, manual_report(birth))
        self.assertTrue(app.sidebar.success)
        self.assertEqual(app.session_state["report"], before)
        app = self.submit(app)
        self.assertEqual(app.session_state["report"].birth, birth)
        self.assertFalse(app.success, "the load message is gone after calculating")

    def test_clear_removes_loaded_data(self):
        app = self.new_app()
        defaults = self.form(app)
        app = self.load(app, manual_report(manual_birth()))
        key = app.file_uploader[0].key
        app = next(b for b in app.button if b.label == "清除資料與結果").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.success)
        self.assertEqual(self.form(app), defaults)
        self.assertNotEqual(app.file_uploader[0].key, key)
        self.assertIsNone(app.session_state[app.file_uploader[0].key])
        self.assertNotIn("load_report_result", app.session_state)

    def test_place_name_is_not_rendered_as_markdown(self):
        name = "![x](http://example.test/a)"
        app = self.load(self.new_app(), manual_report(manual_birth(name)))
        self.assertTrue(any(name in t.value for t in app.text))
        for element in (*app.markdown, *app.success, *app.caption):
            self.assertNotIn("example.test", element.value)

    def test_loading_preserves_ai_topic_and_clears_stale_input_error(self):
        app = self.new_app()
        topic = next(iter(TOPICS))
        app.selectbox(key="ai_topic").set_value(topic)
        app.selectbox(key="city").set_value("手動地點").run()
        app.text_input(key="timezone").set_value("Mars/Olympus").run()
        app = self.submit(app)
        self.assertIn("input_error", app.session_state)
        self.assertTrue(app.error)

        app = self.load(app, demo_report())
        self.assertEqual(app.session_state["ai_topic"], topic)
        self.assertNotIn("input_error", app.session_state)
        self.assertFalse(app.error)

    def test_first_occurrence_fold_and_query_time_fold_zero(self):
        place = BirthPlace("New York", 40.7128, -74.006, "America/New_York")
        birth = BirthData(datetime(2000, 10, 29, 1, 30), place, "female", fold=0)
        query = birth.resolve_query_time(datetime(2020, 11, 1, 1, 15, 7), fold=0)
        data = export_report_json((calculate_birthday_card(birth),), query_datetime=query).encode()

        app = self.load(self.new_app(), data)
        self.assertEqual(app.selectbox(key="birth_fold").value, "第一次")
        self.assertTrue(any("第一次" in t.value for t in app.text))
        app = self.query_box(app).check().run()
        self.assertEqual(app.selectbox(key="query_fold").value, "第一次")
        self.assertEqual(app.time_input(key="query_time").value.fold, 0)
        report = self.submit(app).session_state["report"]
        self.assertEqual(report.birth.utc_datetime, birth.utc_datetime)
        self.assertEqual(report.query.astimezone(UTC), query.astimezone(UTC))

    def test_reloading_same_file_and_switching_between_reports(self):
        birth_a = manual_birth()
        report_a = manual_report(birth_a)
        no_query = export_chart_json(calculate_birthday_card(demo_birth())).encode()

        app = self.load(self.new_app(), report_a)
        app = self.query_box(app).check().run()
        self.assertFalse(app.session_state["use_now"])

        # Loading a report without a query time resets use_now and hides the checkbox.
        app = self.load(app, no_query)
        self.assertTrue(app.session_state["use_now"])
        self.assertFalse(any(c.label == QUERY_BOX for c in app.checkbox))

        # Editing the form and uploading the exact same file restores it again.
        app.date_input(key="birth_date").set_value(date(1995, 5, 5)).run()
        app = self.load(app, no_query)
        self.assertEqual(app.date_input(key="birth_date").value, date(2000, 8, 16))

        # Loading a second report with a query time starts with the checkbox unchecked.
        app = self.load(app, report_a)
        app = self.query_box(app).check().run()
        app = self.load(app, demo_report())
        self.assertTrue(app.session_state["use_now"])
        self.assertFalse(self.query_box(app).value)
        app = self.query_box(app).check().run()
        self.assertEqual(app.date_input(key="query_date").value, date(2026, 10, 28))

    def test_tampered_results_in_report_are_ignored_and_recalculated(self):
        original = self.submit(self.new_app()).session_state["report"]
        tampered = edited(demo_report(), results={"bazi": {"status": "ok", "data": {"tampered": True}}})
        app = self.load(self.new_app(), tampered)
        report = self.submit(app).session_state["report"]
        self.assertEqual(report.charts["bazi"].year.gan_zhi, original.charts["bazi"].year.gan_zhi)
        self.assertEqual(report.charts["bazi"].hour.gan_zhi, original.charts["bazi"].hour.gan_zhi)

    def test_multibyte_overlong_zone_after_valid_load_replaces_success(self):
        bad_zone = "中" * 90
        app = self.load(self.new_app(), demo_report())
        self.assertTrue(app.success)
        bad = edited(demo_report(), "birth", "place", timezone=bad_zone)
        app = self.load(app, bad)
        self.assertFalse(app.exception)
        self.assertFalse(app.success)
        self.assertEqual(len(app.error), 1)
        self.assertIn("表單內容沒有變更", app.error[0].value)
        self.assertNotIn(bad_zone, app.error[0].value)
        self.assertNotIn("File name too long", app.error[0].value)

    def test_query_box_unchecks_when_query_time_changes(self):
        app = self.submit(self.new_app())
        app = self.load(app, manual_report(manual_birth()))
        app = self.query_box(app).check().run()
        self.assertTrue(self.query_box(app).value)

        next_month = next(b for b in app.button if "下一農曆月" in b.label)
        app = next_month.click().run()
        self.assertFalse(app.exception)
        self.assertFalse(self.query_box(app).value)

        app = self.query_box(app).check().run()
        self.assertTrue(self.query_box(app).value)
        app.date_input(key="query_date").set_value(date(2020, 11, 2)).run()
        self.assertFalse(app.exception)
        self.assertFalse(self.query_box(app).value)


if __name__ == "__main__":
    unittest.main()
