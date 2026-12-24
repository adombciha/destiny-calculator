import dataclasses
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

from destiny_calculator import (
    BirthData,
    BirthPlace,
    calculate_bazi,
    calculate_ziwei,
    get_city,
)
from destiny_calculator.bazi import BaziRelation, flow_forecast
from destiny_calculator.export import export_report_json
from destiny_calculator.systems import SYSTEM_CATALOG, TIMING_LEVELS

# Birthday systems need no ephemeris, so they stay available when western data is missing.
BIRTHDAY = {"ninestar": "九星氣學", "xiuyao": "宿曜", "tzolkin": "瑪雅曆", "birthday_card": "生日小卡", "chenggu": "稱骨（需時辰）"}
HAS_UI = importlib.util.find_spec("streamlit") is not None
HAS_WESTERN = (
    importlib.util.find_spec("swisseph") is not None
    and (Path(__file__).resolve().parents[1] / "data/ephemeris/semo_18.se1").is_file()
)
if HAS_UI:
    from streamlit.testing.v1 import AppTest

    import app
    from app_ui import ai_ask
    from app_ui.ai_engines import Result
    from app_ui.classic import bazi_relation_sections, format_bazi_relation
    from app_ui.report import Report, adjacent_month_query, day_query
    from app_ui.theme import TIMELINE_PALETTE


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class AppTests(unittest.TestCase):
    def setUp(self):
        # Keep every app test away from the real sign-in files and any Ollama server.
        for name, value in (("login_status", {"claude": False, "codex": False, "agy": False}), ("ollama_models", [])):
            patcher = patch(f"app_ui.ai_ask.{name}", return_value=value)
            setattr(self, "ai_status" if name == "login_status" else "ai_models", patcher.start())
            self.addCleanup(patcher.stop)

    def new_app(self):
        return AppTest.from_file(
            str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30
        ).run()

    def submit(self, app):
        return app.button(key="submit_birth").click().run()

    def test_report_has_named_fields_and_survives_a_rerun(self):
        app = self.submit(self.new_app())
        report = app.session_state["report"]
        self.assertIsInstance(report, Report)
        self.assertEqual(report.birth.place.name, "臺北")
        self.assertEqual(report.charts["ziwei"].query_datetime, report.query)
        self.assertNotIn("bazi", report.errors)
        self.assertNotIn("ziwei", report.errors)
        app.run()
        self.assertEqual(app.session_state["report"], report)
        self.assertIsInstance(app.session_state["report"], Report)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            report.query = None

    def test_month_navigation_stores_a_new_report_and_reuses_natal_charts(self):
        app = self.submit(self.new_app())
        before = app.session_state["report"]
        query, natal = before.query, before.charts["western"]
        with patch("destiny_calculator.calculate_western", side_effect=AssertionError("natal recalculated")):
            app.button(key="bazi_next").click().run()
        self.assertFalse(app.exception)
        after = app.session_state["report"]
        self.assertIsInstance(after, Report)
        self.assertNotEqual(after.query, query)
        self.assertEqual(before.query, query)
        self.assertEqual(after.birth, before.birth)
        self.assertEqual(after.charts["western"], natal)
        self.assertNotIn("western", after.errors)

    def test_every_catalog_system_has_a_panel(self):
        self.assertEqual({s.name for s in app.SYSTEM_SPECS}, set(SYSTEM_CATALOG))
        self.assertIs(app.TIMING_LEVELS, TIMING_LEVELS)
        for spec in app.SYSTEM_SPECS:
            self.assertFalse(hasattr(spec, "natal_only"))
            self.assertFalse(hasattr(spec, "timeline"))

    def test_calculate_results_reuses_natal_charts_and_recalculates_query_systems(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        first_query = birth.resolve_query_time(datetime(2026, 10, 28, 12))
        second_query = birth.resolve_query_time(datetime(2027, 5, 1, 12))
        first_charts, _ = app.calculate_results(birth, first_query)
        second_charts, _ = app.calculate_results(birth, second_query, natal_charts=first_charts)
        for name, chart in first_charts.items():
            with self.subTest(name=name):
                if SYSTEM_CATALOG[name].uses_query:
                    self.assertIsNot(second_charts[name], chart)
                    self.assertEqual(second_charts[name].query_datetime, second_query)
                else:
                    self.assertIs(second_charts[name], chart)

    def test_conditional_fields_keep_the_draft_until_submission(self):
        app = self.new_app()
        app.date_input(key="birth_date").set_value(date(2001, 7, 2))
        app.selectbox(key="city").set_value("手動地點").run()
        app.text_input(key="place_name").set_value("Demo place")
        app.selectbox(key="city").set_value("臺北").run()
        app.selectbox(key="city").set_value("手動地點").run()
        self.assertEqual(app.text_input(key="place_name").value, "Demo place")
        self.assertEqual(app.date_input(key="birth_date").value, date(2001, 7, 2))

        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2023, 3, 25))
        app.time_input(key="query_time").set_value(time(12, 34, 56))
        app.checkbox(key="use_now").check().run()
        app.checkbox(key="use_now").uncheck().run()
        self.assertNotIn("report", app.session_state)
        self.assertEqual(app.date_input(key="query_date").value, date(2023, 3, 25))
        self.assertEqual(app.time_input(key="query_time").value, time(12, 34, 56))

    def test_svg_failure_keeps_its_details_and_json(self):
        with patch("destiny_calculator.render_bazi_svg", side_effect=ValueError("draw failed")):
            app = self.submit(self.new_app())
        self.assertFalse(app.exception)
        self.assertTrue(any("draw failed" in warning.value for warning in app.warning))
        bazi_tab = next(tab for tab in app.tabs if tab.label == "八字")
        self.assertEqual(len(bazi_tab.get("dataframe")), 2)
        self.assertEqual(
            [button.proto.label for button in bazi_tab.get("download_button")],
            ["下載此盤完整 JSON"],
        )

    def test_rules_expander_shows_leap_month_rule_only_for_lunar_month_systems(self):
        app = self.submit(self.new_app())
        self.assertEqual(len(app.exception), 0)
        text = "\n".join(m.value for m in app.sidebar.markdown)
        for name, info in SYSTEM_CATALOG.items():
            if info.leap_month is None:
                continue
            with self.subTest(name=name):
                self.assertIn(f"閏月 {info.leap_month.rule}（{info.leap_month.source}）", text)
        self.assertIn("（未查證）", text)
        self.assertEqual(text.count("｜閏月 "), sum(i.leap_month is not None for i in SYSTEM_CATALOG.values()))

    def test_public_example_layers_navigation_and_clear(self):
        app = self.submit(self.new_app())
        self.assertEqual(len(app.exception), 0)
        self.assertTrue({"bazi", "ziwei"}.issubset(app.session_state["report"].charts))
        app.radio(key="ziwei_mode").set_value("本命").run()
        app.checkbox(key="show_decadal").check().run()
        self.assertEqual(len(app.exception), 0)
        chart = app.session_state["report"].charts["bazi"]
        expected = chart.flow_month.ends_at
        app.button(key="bazi_next").click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.session_state["report"].query.astimezone(UTC), expected.astimezone(UTC))
        self.assertEqual(app.session_state["query_time"].second, expected.second)
        next(b for b in app.button if b.label == "清除資料與結果").click().run()
        self.assertNotIn("report", app.session_state)
        self.assertEqual(len(app.exception), 0)

    def ai_app(self, status, models=()):
        self.ai_status.return_value = status
        self.ai_models.return_value = list(models)
        return self.new_app()

    @staticmethod
    def send(app):
        return next(b for b in app.button if b.label == "送出").click().run()

    def open_ai_tab(self, app):
        app.session_state["chart_tabs"] = "AI 問答"
        return app.run()

    def test_ai_checks_wait_until_the_ai_tab_is_opened(self):
        app = self.submit(self.ai_app({"claude": True, "codex": False}))
        self.assertEqual(self.ai_status.call_count, 0)
        self.assertEqual(self.ai_models.call_count, 0)
        self.open_ai_tab(app)
        self.assertEqual(self.ai_status.call_count, 1)

    def test_ai_tab_sends_the_brief_and_question_and_labels_the_answer(self):
        app = self.ai_app({"claude": True, "codex": False})
        self.assertEqual(app.selectbox(key="ai_topic").value, "不指定")
        app.selectbox(key="ai_topic").set_value("事業")
        app = self.open_ai_tab(self.submit(app))
        self.assertEqual(app.selectbox(key="ai_topic_choice").value, "事業")
        self.assertEqual(app.selectbox(key="ai_engine").options, ["Claude（快速）", "Claude（深入，較慢）"])
        question = app.radio(key="ai_prompt_choice").value
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "這是回答", session="s-1")) as run:
            self.send(app)
        self.assertEqual(len(app.exception), 0)
        key, prompt = run.call_args.args
        self.assertEqual(key, "claude-sonnet")
        self.assertIn(question, prompt)
        self.assertIn("官祿", prompt)
        self.assertNotIn("121.52", prompt)
        self.assertIn("這是回答", " ".join(m.value for m in app.markdown))
        self.assertTrue(any("AI 的意見" in i.value for i in app.info))

        # Moving the timeline keeps the conversation; the next question carries the new brief.
        app.button(key="bazi_next").click().run()
        self.assertIn("這是回答", " ".join(m.value for m in app.markdown))
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "第二個回答", session="s-1")) as run:
            self.send(app)
        self.assertEqual(len(app.exception), 0)
        self.assertIn("補充", run.call_args.args[1], "the new query time's brief goes with the follow-up")
        shown = " ".join(m.value for m in app.markdown)
        self.assertLess(shown.index("這是回答"), shown.index("第二個回答"), "turns are shown in order")
        self.assertEqual(len(app.session_state["ai_chat"].turns), 2)

    def test_follow_up_continues_the_conversation_and_restart_drops_it(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": False})))
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "第一個回答", session="s-1")):
            self.send(app)
        app.text_area(key="ai_own_prompt").input("剛才說的那一年要注意什麼？")
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "第二個回答", session="s-1")) as run:
            self.send(app)
        self.assertEqual(run.call_args.args[1], "追問：剛才說的那一年要注意什麼？", "only the new question is sent")
        self.assertEqual(run.call_args.kwargs["session"], "s-1")
        self.assertIn("剛才說的那一年要注意什麼？", " ".join(m.value for m in app.markdown))
        next(b for b in app.button if b.label == "重新開始").click().run()
        self.assertNotIn("第一個回答", " ".join(m.value for m in app.markdown))
        self.assertEqual(app.session_state["ai_chat"].turns, [])

    def test_another_person_or_another_ai_starts_a_new_conversation(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": True})))
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "Claude 的回答", session="s-1")):
            self.send(app)
        app.selectbox(key="ai_engine").set_value("codex").run()
        self.assertNotIn("Claude 的回答", " ".join(m.value for m in app.markdown))
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "ChatGPT 的回答", session="t-1")) as run:
            self.send(app)
        self.assertEqual(run.call_args.kwargs["session"], "", "a new AI starts with no session")
        self.assertIn("命盤摘要", run.call_args.args[1], "and gets the brief again")

    def test_new_birth_data_starts_a_new_conversation(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": False})))
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "第一個人的回答", session="s-1")):
            self.send(app)
        app.date_input(key="birth_date").set_value(date(1990, 1, 1))
        app = self.submit(app)
        self.assertNotIn("第一個人的回答", " ".join(m.value for m in app.markdown))
        self.assertEqual(app.session_state["ai_chat"].turns, [])
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "答", session="s-2")) as run:
            self.send(app)
        self.assertEqual(run.call_args.kwargs["session"], "", "the other person's conversation is not continued")
        self.assertIn("命盤摘要", run.call_args.args[1])

    def test_another_local_model_starts_a_new_conversation(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": False, "codex": False}, ["qwen3.5:4b", "gemma4:e4b"])))
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "第一個模型的回答")):
            self.send(app)
        app.selectbox(key="ai_ollama_model").set_value("gemma4:e4b").run()
        self.assertNotIn("第一個模型的回答", " ".join(m.value for m in app.markdown))
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "答")) as run:
            self.send(app)
        self.assertEqual(run.call_args.kwargs["history"], (), "the new model starts with no earlier turns")
        self.assertIn("命盤摘要", run.call_args.args[1])

    def test_gemini_is_offered_and_its_privacy_line_names_google_and_its_own_setup(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": False, "codex": False, "agy": True})))
        self.assertEqual(app.selectbox(key="ai_engine").options, ["Gemini（快速）", "Gemini（深入，較慢）"])
        privacy = next(c.value for c in app.caption if "按下送出後" in c.value)
        self.assertIn("Google", privacy)
        self.assertIn("外掛", privacy, "agy runs with the user's own setup, and the screen says so")
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "Gemini 的回答", session="c-1")) as run:
            self.send(app)
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(run.call_args.args[0], "gemini-helium")
        self.assertIn("Gemini 的回答", " ".join(m.value for m in app.markdown))

    def test_failed_answer_keeps_raw_output_in_technical_details(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": False, "codex": True})))
        failure = Result(False, "「ChatGPT」這次沒有回答，請稍後再試，或換一個模型。", "代碼 1\nboom")
        with patch("app_ui.ai_ask.run_engine", return_value=failure):
            self.send(app)
        self.assertEqual(app.error[0].value, failure.text)
        details = next(e for e in app.expander if e.label == "技術細節")
        self.assertIn("boom", details.code[0].value)

    def test_local_model_is_offered_and_its_privacy_line_says_it_stays_here(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": False, "codex": False}, ["qwen3.5:4b"])))
        self.assertEqual(app.selectbox(key="ai_engine").options, ["這台電腦上的模型"])
        self.assertEqual(app.selectbox(key="ai_ollama_model").value, "qwen3.5:4b")
        self.assertTrue(any("不經過網路上的 AI 服務" in c.value for c in app.caption))
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "答")) as run:
            self.send(app)
        self.assertEqual(run.call_args.kwargs["model"], "qwen3.5:4b")

    def test_ai_tab_without_any_signed_in_tool_offers_sign_in_buttons(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": False, "codex": False})))
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any("還沒有可以用的 AI" in i.value for i in app.info))
        self.assertFalse([b for b in app.button if b.label == "送出"])
        labels = {b.label for b in app.button}
        self.assertTrue({"登入 Claude 帳號", "登入 ChatGPT 帳號"} <= labels)
        self.assertNotIn("OLLAMA_HOST", " ".join(m.value for m in app.markdown))

    def test_choices_survive_switching_tabs_and_a_typed_question_wins(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": True})))
        app.selectbox(key="ai_engine").set_value("codex")
        app.selectbox(key="ai_topic_choice").set_value("感情").run()
        app.session_state["chart_tabs"] = "運限時間軸"
        app.run()
        app = self.open_ai_tab(app)
        self.assertEqual(app.selectbox(key="ai_engine").value, "codex")
        self.assertEqual(app.selectbox(key="ai_topic_choice").value, "感情")
        # The typed text travels with the 送出 click because both are in one form.
        app.text_area(key="ai_own_prompt").input("我今年適合換工作嗎？")
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "答")) as run:
            self.send(app)
        self.assertEqual(run.call_args.args[0], "codex")
        self.assertIn("我今年適合換工作嗎？", run.call_args.args[1])

    def fake_sign_in(self, tool, script, which="/usr/bin/x"):
        for patcher in (patch.dict(ai_ask.LOGIN_COMMANDS, {tool: (sys.executable, "-c", script)}),
                        patch.object(ai_ask.shutil, "which", return_value=which)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return self.open_ai_tab(self.submit(self.ai_app({"claude": False, "codex": False})))

    def test_sign_in_button_shows_the_address_takes_a_code_and_clear_cleans_up(self):
        app = self.fake_sign_in("claude", "print('visit https://example.test/a', flush=True); print('got ' + input(), flush=True);"
                                          "import time; time.sleep(30)")
        next(b for b in app.button if b.label == "登入 Claude 帳號").click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertIn("https://example.test/a", " ".join(c.value for c in app.code))
        self.assertFalse([b for b in app.button if b.label == "登入 Claude 帳號"], "one sign-in at a time")
        login = app.session_state["ai_logins"]["claude"]
        app.text_input(key="ai_code_claude").input("abc")
        next(b for b in app.button if b.label == "送出代碼").click().run()
        self.assertIn("got abc", ai_ask.login_output(login))
        app.session_state["ai_chat"] = "a conversation"
        next(b for b in app.button if b.label == "清除資料與結果").click().run()
        self.assertIsNotNone(login.process.poll(), "clear stops the sign-in")
        self.assertFalse(login.log.exists())
        self.assertNotIn("ai_chat", app.session_state)

    def test_sign_in_that_cannot_start_explains_plainly_and_leaves_no_file(self):
        before = set(Path(tempfile.gettempdir()).glob("destiny-login-codex-*"))
        app = self.fake_sign_in("codex", "")
        with patch.dict(ai_ask.LOGIN_COMMANDS, {"codex": ("/nonexistent/codex-cli",)}):
            next(b for b in app.button if b.label == "登入 ChatGPT 帳號").click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any("登入沒辦法開始" in e.value for e in app.error))
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("destiny-login-codex-*")), before)

    def test_missing_program_shows_no_sign_in_button(self):
        app = self.fake_sign_in("codex", "", which=None)
        self.assertFalse([b for b in app.button if b.label.startswith("登入 ")])
        self.assertTrue(any("還沒有安裝需要的程式" in m.value for m in app.markdown))

    def test_sign_in_finished_in_the_browser_is_checked_again_not_called_failed(self):
        app = self.fake_sign_in("claude", "print('visit https://example.test/a', flush=True); import time; time.sleep(1)")
        next(b for b in app.button if b.label == "登入 Claude 帳號").click().run()
        login = app.session_state["ai_logins"]["claude"]
        login.process.wait(timeout=10)
        self.ai_status.return_value = {"claude": True, "codex": False}
        app.run()
        self.assertEqual(len(app.exception), 0)
        self.assertNotIn("沒有完成", " ".join(c.value for c in app.caption))
        self.assertTrue(any("Claude 帳號：已登入" in m.value for m in app.markdown))
        self.assertFalse(login.log.exists(), "the finished sign-in is cleaned up")

    def test_sign_in_that_fails_says_so_and_offers_the_button_again(self):
        app = self.fake_sign_in("claude", "import sys; print('error', flush=True); sys.exit(1)")
        next(b for b in app.button if b.label == "登入 Claude 帳號").click().run()
        app.session_state["ai_logins"]["claude"].process.wait(timeout=10)
        app.run()
        self.assertTrue(any("沒有完成" in c.value for c in app.caption))
        self.assertTrue([b for b in app.button if b.label == "登入 Claude 帳號"])

    REJECTED = Result(False, "「Claude（快速）」還沒登入，或登入已經失效。", "代碼 1", signed_out=True)

    def rejected_app(self):
        """Claude looks signed in, but the CLI turns the first question down."""
        patcher = patch.object(ai_ask.shutil, "which", return_value="/usr/bin/x")
        patcher.start()
        self.addCleanup(patcher.stop)
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": False})))
        app.text_area(key="ai_own_prompt").input("我自己的問題")
        with patch("app_ui.ai_ask.run_engine", return_value=self.REJECTED):
            self.send(app)
        self.assertEqual(len(app.exception), 0)
        return app

    def assert_offers_sign_in_again(self, app):
        self.assertTrue([b for b in app.button if b.label == "登入 Claude 帳號"])
        shown = " ".join(m.value for m in app.markdown)
        self.assertIn("Claude 帳號：登入已失效", shown)
        self.assertNotIn("Claude 帳號：已登入", shown)

    def test_rejected_sign_in_offers_the_sign_in_button_again(self):
        app = self.rejected_app()
        self.assert_offers_sign_in_again(app)
        self.assertEqual(app.error[0].value, self.REJECTED.text)
        self.assertIn("Claude（快速）", app.selectbox(key="ai_engine").options)
        self.assertEqual(app.text_area(key="ai_own_prompt").value, "我自己的問題")
        app.button(key="ai_recheck").click().run()
        self.assert_offers_sign_in_again(app)

    def test_signing_in_again_after_a_rejection_shows_signed_in(self):
        app = self.rejected_app()
        # Waits on stdin, so it is certainly still running during the rerun below.
        script = "print('visit https://example.test/a', flush=True); input()"
        with patch.dict(ai_ask.LOGIN_COMMANDS, {"claude": (sys.executable, "-c", script)}):
            next(b for b in app.button if b.label == "登入 Claude 帳號").click().run()
        login = app.session_state["ai_logins"]["claude"]
        app.run()
        self.assertIsNone(login.process.poll(), "a sign-in under way is not stopped")
        ai_ask.send_code(login, "abc")
        self.assertEqual(login.process.wait(timeout=10), 0)
        app.run()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any("Claude 帳號：已登入" in m.value for m in app.markdown))
        self.assertFalse([b for b in app.button if b.label == "登入 Claude 帳號"])
        self.assertFalse(login.log.exists())

    def test_an_answer_after_a_rejection_clears_it(self):
        app = self.rejected_app()
        with patch("app_ui.ai_ask.run_engine", return_value=Result(False, "這次沒有回答，請稍後再試。")):
            self.send(app)
        self.assert_offers_sign_in_again(app)
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "答", session="s-1")):
            self.send(app)
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any("Claude 帳號：已登入" in m.value for m in app.markdown))
        self.assertFalse([b for b in app.button if b.label == "登入 Claude 帳號"])

    @staticmethod
    def login_expander(app):
        return next(e for e in app.expander if e.label == "AI 帳號登入")

    def test_rejection_is_isolated_to_one_account_and_expands_login_section(self):
        patcher = patch.object(ai_ask.shutil, "which", return_value="/usr/bin/x")
        patcher.start()
        self.addCleanup(patcher.stop)
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": True, "agy": True})))
        self.assertFalse(self.login_expander(app).proto.expanded)

        with patch("app_ui.ai_ask.run_engine", return_value=self.REJECTED):
            self.send(app)
        self.assertTrue(self.login_expander(app).proto.expanded)
        self.assert_offers_sign_in_again(app)
        shown = " ".join(m.value for m in app.markdown)
        self.assertIn("ChatGPT 帳號：已登入", shown)
        self.assertIn("Gemini 帳號：已登入", shown)
        self.assertFalse([b for b in app.button if b.label in ("登入 ChatGPT 帳號", "登入 Gemini 帳號")])

        # An answer from another account does not clear Claude's rejection.
        app.selectbox(key="ai_engine").set_value("codex").run()
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "ChatGPT 的回答", session="t-1")):
            self.send(app)
        self.assert_offers_sign_in_again(app)
        self.assertTrue(self.login_expander(app).proto.expanded)

        # An answer from another Claude model clears the rejection for the Claude account.
        app.selectbox(key="ai_engine").set_value("claude-opus").run()
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "Opus 的回答", session="s-2")):
            self.send(app)
        self.assertFalse(self.login_expander(app).proto.expanded)
        self.assertTrue(any("Claude 帳號：已登入" in m.value for m in app.markdown))
        self.assertFalse([b for b in app.button if b.label == "登入 Claude 帳號"])

    def test_recheck_after_cli_clears_credentials_falls_back_to_not_signed_in(self):
        patcher = patch.object(ai_ask.shutil, "which", return_value="/usr/bin/x")
        patcher.start()
        self.addCleanup(patcher.stop)
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": True})))
        with patch("app_ui.ai_ask.run_engine", return_value=self.REJECTED):
            self.send(app)
        self.assert_offers_sign_in_again(app)

        self.ai_status.return_value = {"claude": False, "codex": True}
        app.button(key="ai_recheck").click().run()
        self.assertEqual(len(app.exception), 0)
        shown = " ".join(m.value for m in app.markdown)
        self.assertIn("Claude 帳號：還沒登入", shown)
        self.assertNotIn("Claude 帳號：登入已失效", shown)
        self.assertIn("ChatGPT 帳號：已登入", shown)
        self.assertTrue([b for b in app.button if b.label == "登入 Claude 帳號"])
        self.assertFalse(self.login_expander(app).proto.expanded)

    def test_failed_re_sign_in_keeps_rejection_and_clear_resets_it(self):
        app = self.rejected_app()
        script = "import sys; print('error', flush=True); sys.exit(1)"
        with patch.dict(ai_ask.LOGIN_COMMANDS, {"claude": (sys.executable, "-c", script)}):
            next(b for b in app.button if b.label == "登入 Claude 帳號").click().run()
        app.session_state["ai_logins"]["claude"].process.wait(timeout=10)
        app.run()
        self.assertEqual(len(app.exception), 0)
        self.assert_offers_sign_in_again(app)
        self.assertTrue(any("沒有完成" in c.value for c in app.caption))

        next(b for b in app.button if b.label == "清除資料與結果").click().run()
        self.assertNotIn("ai_rejected", app.session_state)
        app = self.open_ai_tab(self.submit(app))
        self.assertTrue(any("Claude 帳號：已登入" in m.value for m in app.markdown))
        self.assertFalse([b for b in app.button if b.label == "登入 Claude 帳號"])

    def test_sending_again_after_a_failure_sends_the_same_typed_question(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": False})))
        app.text_area(key="ai_own_prompt").input("我自己的問題")
        with patch("app_ui.ai_ask.run_engine", return_value=Result(False, "這次沒有回答，請稍後再試。")):
            self.send(app)
        self.assertEqual(app.text_area(key="ai_own_prompt").value, "我自己的問題", "kept for sending again")
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "答", session="s-1")) as run:
            self.send(app)
        self.assertIn("我自己的問題", run.call_args.args[1])
        self.assertEqual(app.text_area(key="ai_own_prompt").value, "", "cleared once it was answered")
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, "答 2", session="s-1")) as run:
            self.send(app)
        self.assertNotIn("我自己的問題", run.call_args.args[1], "an empty box sends the picked suggestion")

    def test_ranges_and_prices_in_the_conversation_are_not_read_as_markdown(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": True, "codex": False})))
        question = "30~40歲和50~60歲哪段好？"
        answer = "大限 32~41歲，42~51歲。預算 NT$30,000 到 NT$50,000。"
        app.text_area(key="ai_own_prompt").input(question)
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, answer, session="s-1")) as run:
            self.send(app)
        self.assertFalse(app.exception)
        shown = " ".join(m.value for m in app.markdown)
        self.assertIn(r"32\~41歲，42\~51歲", shown)
        self.assertIn(r"NT\$30,000 到 NT\$50,000", shown)
        self.assertIn(r"30\~40歲和50\~60歲哪段好？", shown)
        self.assertIn(question, run.call_args.args[1])
        self.assertEqual(app.session_state["ai_chat"].turns[0].result.text, answer)

    def test_literal_marks_leaves_other_markdown_alone(self):
        cases = (
            ("~~刪~~ 1~2", r"~~刪~~ 1\~2"),
            (r"\~ \$", r"\~ \$"),
            ("`a~b $c`", "`a~b $c`"),
            ("```\na~b $c\n```\n3~4", "```\na~b $c\n```\n3\\~4"),
            ("https://a.b/~u/x 3~4", "https://a.b/~u/x 3\\~4"),
            ("**粗** - x", "**粗** - x"),
            ("", ""),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(ai_ask._literal_marks(text), expected)

    def test_follow_ups_and_failed_turns_escape_only_what_is_shown(self):
        app = self.open_ai_tab(self.submit(self.ai_app({"claude": False, "codex": False}, models=("m",))))
        question, answer = "30~40歲和50~60歲哪段好？", "$$32~41$$"
        app.text_area(key="ai_own_prompt").input(question)
        with patch("app_ui.ai_ask.run_engine", return_value=Result(True, answer)):
            self.send(app)
        self.assertIn(r"\$\$32\~41\$\$", [m.value for m in app.markdown])
        app.text_area(key="ai_own_prompt").input("花 $1 還是 $2？")
        with patch("app_ui.ai_ask.run_engine", return_value=Result(False, "沒有回答 1~2")) as run:
            self.send(app)
        (sent_question, sent_answer), = run.call_args.kwargs["history"]
        self.assertIn(question, sent_question)
        self.assertEqual(sent_answer, answer)
        self.assertIn(r"花 \$1 還是 \$2？", [m.value for m in app.markdown])
        self.assertIn("沒有回答 1~2", [e.value for e in app.error])

    def test_unmatched_backtick_does_not_stop_later_marks_from_being_escaped(self):
        # A code span cannot cross a blank line, so a stray backtick must not pair with a later one.
        cases = (
            ("少一個 ` 符號，32~41歲，$5", "少一個 ` 符號，32\\~41歲，\\$5"),
            ("少一個 ` 符號\n\n32~41歲，42~51歲\n\n用 `x` 表示",
             "少一個 ` 符號\n\n32\\~41歲，42\\~51歲\n\n用 `x` 表示"),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(ai_ask._literal_marks(text), expected)

    def test_invalid_submission_removes_stale_report(self):
        app = self.submit(self.new_app())
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(1999, 1, 1))
        self.submit(app)
        self.assertNotIn("report", app.session_state)
        self.assertTrue(app.error)
        self.assertFalse(app.exception)

    def test_partial_failure_still_shows_bazi(self):
        app = self.new_app()
        app.date_input(key="birth_date").set_value(date(1900, 1, 1))
        self.submit(app)
        self.assertIn("bazi", app.session_state["report"].charts)
        self.assertNotIn("ziwei", app.session_state["report"].charts)
        self.assertIn("ziwei", app.session_state["report"].errors)
        self.assertTrue(app.warning)
        self.assertFalse(app.exception)
        self.assertEqual(app.number_input(key="ziwei_years_before").value, 0)
        self.assertEqual(app.number_input(key="ziwei_years_after").value, 5)

    def test_ziwei_browse_keeps_its_anchor_when_switching_leap_month_segments(self):
        app = self.new_app()
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2023, 3, 25))
        app.time_input(key="query_time").set_value(time(12, 34, 56))
        self.submit(app)
        original = app.session_state["report"].query
        app.session_state["ziwei_browse_open"] = True
        app.run()
        self.assertEqual(app.number_input(key="ziwei_browse_year").value, 2023)

        app.radio(key="ziwei_browse_period").set_value("閏二月（後半）").run()
        self.assertEqual(app.session_state["report"].query, original)
        app.button(key="ziwei_browse_view").click().run()
        report = app.session_state["report"]
        self.assertEqual(report.query.isoformat(), "2023-04-06T00:00:00+08:00")
        self.assertEqual(report.charts["ziwei"].query_datetime, report.charts["bazi"].query_datetime)
        self.assertEqual(app.radio(key="ziwei_mode").value, "流月")
        self.assertEqual(app.session_state["ziwei_browse_anchor"].query_datetime, original)

        app.radio(key="ziwei_browse_period").set_value("閏二月（前半）")
        app.button(key="ziwei_browse_view").click().run()
        self.assertEqual(app.session_state["report"].query, original)
        app.number_input(key="ziwei_browse_year").set_value(2024).run()
        self.assertEqual(app.radio(key="ziwei_browse_period").value, "流年")
        self.assertFalse(app.exception)

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_timing_failure_is_listed_at_top_and_in_panel(self):
        with patch("destiny_calculator.western_timing.calculate_western_timing", side_effect=ValueError("no sun")):
            app = self.submit(self.new_app())
        self.assertIn("部分命盤無法計算：西洋占星（時間主星）", [w.value for w in app.warning])
        western_tab = next(t for t in app.tabs if t.label == "西洋占星")
        self.assertTrue(western_tab.dataframe)
        self.assertTrue(any("時間主星無法計算。原因：no sun" in w.value for w in western_tab.warning))
        self.assertFalse(app.exception)

    def test_whole_system_failure_reads_the_same_everywhere(self):
        with patch("destiny_calculator.calculate_ziwei", side_effect=ValueError("Ziwei unavailable")):
            app = self.submit(self.new_app())
        self.assertTrue(any(w.value.startswith("部分命盤無法計算：") and "紫微斗數" in w.value for w in app.warning))
        ziwei_tab = next(t for t in app.tabs if t.label == "紫微斗數")
        self.assertTrue(any("Ziwei unavailable" in w.value for w in ziwei_tab.warning))
        state_report = app.session_state["report"]
        report = json.loads(export_report_json(
            tuple(state_report.charts.values()), errors=state_report.errors,
            query_datetime=state_report.query, timing_years=(0, 5),
        ))
        self.assertEqual(report["results"]["ziwei"]["status"], "error")

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_all_ok_shows_no_failure_banner(self):
        app = self.submit(self.new_app())
        self.assertFalse(any(w.value.startswith("部分命盤無法計算") for w in app.warning))

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_sidebar_badge_and_download_label_follow_unified_status(self):
        ok_app = self.submit(self.new_app())
        ok_sidebar = "".join(block.value for block in ok_app.sidebar.html)
        self.assertIn("已定盤", ok_sidebar)
        self.assertNotIn("部分可用", ok_sidebar)
        ok_download = next(b for b in ok_app.sidebar.get("download_button") if b.key == "report_json")
        self.assertEqual(ok_download.proto.label, "下載合併 JSON 報告")

        with patch("destiny_calculator.western_timing.calculate_western_timing", side_effect=ValueError("no sun")):
            partial_app = self.submit(self.new_app())
        self.assertEqual(partial_app.session_state["report"].errors, {})
        partial_sidebar = "".join(block.value for block in partial_app.sidebar.html)
        self.assertIn("部分可用", partial_sidebar)
        self.assertNotIn("已定盤", partial_sidebar)
        partial_download = next(
            b for b in partial_app.sidebar.get("download_button") if b.key == "report_json"
        )
        self.assertEqual(partial_download.proto.label, "下載合併 JSON 報告（部分結果）")
        self.assertFalse(partial_app.exception)

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_polar_birth_and_combined_western_problems_in_banner_and_panel(self):
        def submit_polar():
            app = self.new_app()
            app.selectbox(key="city").set_value("手動地點").run()
            app.text_input(key="place_name").set_value("Polar test")
            app.text_input(key="timezone").set_value("UTC")
            app.number_input(key="latitude").set_value(89.0)
            app.number_input(key="longitude").set_value(0.0)
            return self.submit(app)

        polar_app = submit_polar()
        self.assertIn("部分命盤無法計算：西洋占星（宮位）", [w.value for w in polar_app.warning])
        self.assertIn("部分可用", "".join(block.value for block in polar_app.sidebar.html))
        polar_download = next(
            b for b in polar_app.sidebar.get("download_button") if b.key == "report_json"
        )
        self.assertEqual(polar_download.proto.label, "下載合併 JSON 報告（部分結果）")
        western_tab = next(t for t in polar_app.tabs if t.label == "西洋占星")
        self.assertTrue(western_tab.dataframe)
        self.assertTrue(any("Placidus 宮位不可用" in w.value for w in western_tab.warning))
        self.assertFalse(polar_app.exception)

        with patch("destiny_calculator.western_timing.calculate_western_timing", side_effect=ValueError("no sun")):
            both_app = submit_polar()
        self.assertIn("部分命盤無法計算：西洋占星（宮位、時間主星）", [w.value for w in both_app.warning])
        both_tab = next(t for t in both_app.tabs if t.label == "西洋占星")
        self.assertTrue(any("Placidus 宮位不可用" in w.value for w in both_tab.warning))
        self.assertTrue(any("時間主星無法計算。原因：no sun" in w.value for w in both_tab.warning))
        self.assertFalse(both_app.exception)

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_mixed_error_and_partial_follow_system_order(self):
        with (
            patch("destiny_calculator.calculate_ziwei", side_effect=ValueError("Ziwei down")),
            patch("destiny_calculator.western_timing.calculate_western_timing", side_effect=ValueError("no sun")),
        ):
            app = self.submit(self.new_app())
        self.assertIn(
            "部分命盤無法計算：紫微斗數、西洋占星（時間主星）",
            [w.value for w in app.warning],
        )
        self.assertFalse(app.exception)

    def test_missing_western_chart_does_not_run_western_timing(self):
        with (
            patch("destiny_calculator.western._verified_files", side_effect=ValueError("missing ephemeris")),
            patch("destiny_calculator.western_timing.calculate_western_timing") as calc_timing,
        ):
            app = self.submit(self.new_app())
        calc_timing.assert_not_called()
        banner = next(w.value for w in app.warning if w.value.startswith("部分命盤無法計算："))
        self.assertIn("西洋占星", banner)
        self.assertNotIn("西洋占星（", banner)
        self.assertIn("部分可用", "".join(block.value for block in app.sidebar.html))
        self.assertFalse(app.exception)

    def test_empty_charts_report_shows_error_banner_and_fallback_tab_reason(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        query = birth.resolve_query_time(datetime(2026, 10, 28, 12))
        app = self.new_app()
        app.session_state["report"] = Report(birth, query, {}, {"ziwei": "Ziwei down", "bazi": ""})
        app.run()
        self.assertTrue(any("目前沒有可用的命盤" in e.value for e in app.error))
        self.assertFalse(any(w.value.startswith("部分命盤無法計算") for w in app.warning))
        self.assertIn("部分可用", "".join(block.value for block in app.sidebar.html))
        self.assertFalse([b for b in app.sidebar.get("download_button") if b.key == "report_json"])
        ziwei_tab = next(t for t in app.tabs if t.label == "紫微斗數")
        bazi_tab = next(t for t in app.tabs if t.label == "八字")
        self.assertTrue(any("紫微斗數無法計算。原因：Ziwei down" in w.value for w in ziwei_tab.warning))
        self.assertTrue(any("八字無法計算。原因：請重新排盤。" in w.value for w in bazi_tab.warning))
        self.assertFalse(app.exception)

    def test_ziwei_browse_failure_keeps_the_previous_report(self):
        app = self.submit(self.new_app())
        report = app.session_state["report"]
        app.session_state["ziwei_browse_open"] = True
        app.run()
        later_year = app.number_input(key="ziwei_browse_year").value + 1
        app.number_input(key="ziwei_browse_year").set_value(later_year).run()
        with patch("destiny_calculator.calculate_ziwei", side_effect=ValueError("Ziwei unavailable")):
            app.button(key="ziwei_browse_view").click().run()
        self.assertEqual(app.session_state["report"], report)
        self.assertTrue(any("Ziwei unavailable" in warning.value for warning in app.warning))
        self.assertFalse(app.exception)

    def open_bazi_browse(self, query=datetime(2026, 12, 20, 12), new_york=False):
        app = self.new_app()
        if new_york:
            app.selectbox(key="city").set_value("手動地點").run()
            app.text_input(key="place_name").set_value("New York")
            app.text_input(key="timezone").set_value("America/New_York")
            app.number_input(key="latitude").set_value(40.7)
            app.number_input(key="longitude").set_value(-74.0)
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(query.date())
        app.time_input(key="query_time").set_value(query.time())
        self.submit(app)
        app.session_state["bazi_browse_open"] = True
        app.run()
        return app

    def view_bazi_year(self, app, year):
        app.selectbox(key="bazi_browse_year").set_value(year).run()
        app.button(key="bazi_browse_view").click().run()

    def test_bazi_browse_jumps_to_a_flow_year(self):
        app = self.open_bazi_browse()
        original = app.session_state["report"].query
        years = app.selectbox(key="bazi_browse_year")
        self.assertEqual(
            list(years.options),
            ["2026 丙午", "2027 丁未", "2028 戊申", "2029 己酉", "2030 庚戌", "2031 辛亥"],
        )
        self.assertEqual(years.value, "2026 丙午")
        self.view_bazi_year(app, "2027 丁未")
        report = app.session_state["report"]
        flow_year = report.charts["bazi"].flow_year
        self.assertEqual(flow_year.pillar.gan_zhi, "丁未")
        self.assertEqual(report.query, flow_year.starts_at)
        self.assertEqual(report.query.isoformat(), "2027-02-04T09:46:18+08:00")
        self.assertEqual(report.charts["ziwei"].query_datetime, report.query)
        self.assertEqual(app.session_state["bazi_browse_anchor"].query_datetime, original)
        self.assertFalse(app.exception)

    def test_bazi_browse_jumps_to_a_solar_term_month(self):
        app = self.open_bazi_browse()
        anchor = app.session_state["bazi_browse_anchor"]
        app.selectbox(key="bazi_browse_year").set_value("2027 丁未").run()
        # No run in between: the click has to use the selection made just before it.
        app.radio(key="bazi_browse_period").set_value("丙午（2027-06-06 起）")
        app.button(key="bazi_browse_view").click().run()
        report = app.session_state["report"]
        flow_month = report.charts["bazi"].flow_month
        self.assertEqual(flow_month.pillar.gan_zhi, "丙午")
        self.assertEqual(report.query, flow_month.starts_at)
        self.assertEqual(report.query.isoformat(), "2027-06-06T05:25:48+08:00")
        expected = next(
            month for month in flow_forecast(anchor, (0, 5))["months"]
            if month.starts_at == flow_month.starts_at
        )
        self.assertEqual((flow_month.starts_at, flow_month.ends_at), (expected.starts_at, expected.ends_at))
        self.assertFalse(app.exception)

    def test_bazi_browse_keeps_the_query_when_the_period_contains_it(self):
        app = self.open_bazi_browse()
        original = app.session_state["report"].query
        app.button(key="bazi_browse_view").click().run()
        self.assertEqual(app.session_state["report"].query, original)
        app.radio(key="bazi_browse_period").set_value("庚子（2026-12-07 起）")
        app.button(key="bazi_browse_view").click().run()
        self.assertEqual(app.session_state["report"].query, original)
        self.assertFalse(app.exception)

    def test_bazi_browse_clamps_the_birth_year_to_the_birth_time(self):
        app = self.open_bazi_browse()
        app.number_input(key="ziwei_years_before").set_value(200).run()
        self.view_bazi_year(app, "2000 庚辰")
        report = app.session_state["report"]
        self.assertEqual(report.query, report.birth.resolved_datetime)
        self.assertFalse(app.exception)

    def test_bazi_browse_zero_range_offers_only_the_current_periods(self):
        app = self.open_bazi_browse()
        app.number_input(key="ziwei_years_before").set_value(0)
        app.number_input(key="ziwei_years_after").set_value(0).run()
        self.assertEqual(list(app.selectbox(key="bazi_browse_year").options), ["2026 丙午"])
        self.assertEqual(
            list(app.radio(key="bazi_browse_period").options), ["流年", "庚子（2026-12-07 起）"]
        )
        self.assertFalse(app.exception)

    def test_bazi_browse_stops_at_the_last_supported_year(self):
        app = self.open_bazi_browse(datetime(2099, 12, 31, 12))
        self.assertEqual(list(app.selectbox(key="bazi_browse_year").options), ["2099 己未"])
        self.assertFalse(any("2100-" in o for o in app.radio(key="bazi_browse_period").options))
        self.assertFalse(app.exception)

    def test_bazi_browse_failure_keeps_the_previous_report(self):
        app = self.open_bazi_browse()
        report = app.session_state["report"]
        app.selectbox(key="bazi_browse_year").set_value("2027 丁未").run()
        with patch("destiny_calculator.calculate_bazi", side_effect=ValueError("BaZi unavailable")):
            app.button(key="bazi_browse_view").click().run()
        self.assertEqual(app.session_state["report"], report)
        self.assertTrue(
            any("查詢時間未更新" in w.value and "BaZi unavailable" in w.value for w in app.warning)
        )
        self.assertFalse(app.exception)

    def test_bazi_browse_works_for_a_new_york_birth(self):
        app = self.open_bazi_browse(new_york=True)
        app.selectbox(key="bazi_browse_year").set_value("2027 丁未").run()
        options = app.radio(key="bazi_browse_period").options
        app.radio(key="bazi_browse_period").set_value(next(o for o in options if "2027-07-" in o))
        app.button(key="bazi_browse_view").click().run()
        report = app.session_state["report"]
        self.assertEqual(report.query, report.charts["bazi"].flow_month.starts_at)
        self.assertEqual(report.query.utcoffset(), timedelta(hours=-4))
        self.assertFalse(app.exception)

    def test_collapsed_bazi_browse_does_not_calculate(self):
        with patch("destiny_calculator.bazi.flow_forecast", side_effect=AssertionError) as forecast:
            app = self.submit(self.new_app())
            app.run()
        forecast.assert_not_called()
        self.assertFalse(app.exception)

    def test_back_to_now_resets_bazi_browse(self):
        app = self.open_bazi_browse()
        self.view_bazi_year(app, "2027 丁未")
        app.button(key="bazi_now").click().run()
        self.assertEqual(
            app.session_state["bazi_browse_anchor"], app.session_state["report"].charts["bazi"]
        )
        self.assertFalse(app.exception)

    def test_bazi_browse_changing_year_resets_period_and_updates_range_caption(self):
        app = self.open_bazi_browse()
        app.selectbox(key="bazi_browse_year").set_value("2027 丁未").run()
        app.radio(key="bazi_browse_period").set_value("丙午（2027-06-06 起）").run()
        bazi_tab = next(tab for tab in app.tabs if tab.label == "八字")
        captions = [c.value for c in bazi_tab.caption]
        self.assertTrue(any("瀏覽基準" in c and "立春" in c for c in captions))
        self.assertTrue(any(c.startswith("有效期間 2027-06-06 05:25:48") and c.endswith("（不含）") for c in captions))

        app.selectbox(key="bazi_browse_year").set_value("2028 戊申").run()
        self.assertEqual(app.radio(key="bazi_browse_period").value, "流年")
        self.assertFalse(app.exception)

    def test_bazi_browse_range_changes_keep_valid_selection_and_recover_when_shrunk(self):
        app = self.open_bazi_browse()
        self.assertNotIn("庚寅（2026-02-04 起）", app.radio(key="bazi_browse_period").options)
        app.number_input(key="ziwei_years_before").set_value(1).run()
        self.assertIn("庚寅（2026-02-04 起）", app.radio(key="bazi_browse_period").options)

        app.selectbox(key="bazi_browse_year").set_value("2028 戊申").run()
        month_2028 = next(o for o in app.radio(key="bazi_browse_period").options if "2028-06-" in o)
        app.radio(key="bazi_browse_period").set_value(month_2028).run()
        app.number_input(key="ziwei_years_after").set_value(8).run()
        self.assertEqual(app.selectbox(key="bazi_browse_year").value, "2028 戊申")
        self.assertEqual(app.radio(key="bazi_browse_period").value, month_2028)

        # Jump to 2028, then shrink the range so neither the selected year nor the current query is in range.
        app.button(key="bazi_browse_view").click().run()
        app.number_input(key="ziwei_years_before").set_value(0)
        app.number_input(key="ziwei_years_after").set_value(0).run()
        self.assertEqual(app.selectbox(key="bazi_browse_year").value, "2026 丙午")
        self.assertEqual(app.radio(key="bazi_browse_period").value, "流年")
        self.assertFalse(app.exception)

    def test_bazi_browse_1900_birth_clamps_to_birth_even_without_ziwei(self):
        app = self.new_app()
        app.date_input(key="birth_date").set_value(date(1900, 1, 1))
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2026, 12, 20))
        app.time_input(key="query_time").set_value(time(12, 0))
        self.submit(app)
        self.assertNotIn("ziwei", app.session_state["report"].charts)
        app.session_state["bazi_browse_open"] = True
        app.run()
        app.number_input(key="ziwei_years_before").set_value(200).run()
        self.assertEqual(app.selectbox(key="bazi_browse_year").options[0], "1899 己亥")
        self.view_bazi_year(app, "1899 己亥")
        report = app.session_state["report"]
        self.assertEqual(report.query, report.birth.resolved_datetime)
        self.assertEqual(report.charts["bazi"].flow_year.pillar.gan_zhi, "己亥")
        self.assertIn("ziwei", report.errors)
        self.assertFalse(app.exception)

    def test_bazi_browse_clamps_birth_month_to_birth_time(self):
        app = self.open_bazi_browse()
        app.number_input(key="ziwei_years_before").set_value(200).run()
        app.selectbox(key="bazi_browse_year").set_value("2000 庚辰").run()
        birth_month = next(o for o in app.radio(key="bazi_browse_period").options if "2000-08-" in o)
        app.radio(key="bazi_browse_period").set_value(birth_month)
        app.button(key="bazi_browse_view").click().run()
        report = app.session_state["report"]
        self.assertEqual(report.query, report.birth.resolved_datetime)
        self.assertEqual(report.charts["bazi"].flow_month.pillar.gan_zhi, "甲申")
        self.assertFalse(app.exception)

    def test_bazi_browse_preserves_ziwei_mode_and_failure_keeps_query_widgets(self):
        app = self.open_bazi_browse()
        app.radio(key="ziwei_mode").set_value("本命").run()
        self.view_bazi_year(app, "2027 丁未")
        report = app.session_state["report"]
        self.assertEqual(app.radio(key="ziwei_mode").value, "本命")
        self.assertEqual(app.session_state["query_date"], date(2027, 2, 4))
        self.assertEqual(app.session_state["query_time"], time(9, 46, 18))
        self.assertFalse(app.session_state["use_now"])

        app.selectbox(key="bazi_browse_year").set_value("2028 戊申").run()
        with patch("destiny_calculator.calculate_bazi", side_effect=ValueError("BaZi down")):
            app.button(key="bazi_browse_view").click().run()
        self.assertEqual(app.session_state["report"], report)
        self.assertEqual(app.radio(key="ziwei_mode").value, "本命")
        self.assertEqual(app.session_state["query_date"], date(2027, 2, 4))
        self.assertEqual(app.session_state["query_time"], time(9, 46, 18))
        self.assertFalse(app.session_state["use_now"])
        self.assertTrue(any("查詢時間未更新" in w.value and "BaZi down" in w.value for w in app.warning))
        self.assertFalse(app.exception)

    def test_bazi_browse_anchor_survives_next_and_resets_on_ziwei_now_and_invalid_submit(self):
        app = self.open_bazi_browse()
        original_anchor = app.session_state["bazi_browse_anchor"]
        app.selectbox(key="bazi_browse_year").set_value("2027 丁未").run()
        app.radio(key="bazi_browse_period").set_value("丙午（2027-06-06 起）")
        app.button(key="bazi_browse_view").click().run()

        app.button(key="bazi_next").click().run()
        self.assertEqual(app.session_state["bazi_browse_anchor"], original_anchor)

        app.button(key="ziwei_now").click().run()
        self.assertEqual(
            app.session_state["bazi_browse_anchor"], app.session_state["report"].charts["bazi"]
        )
        self.assertNotEqual(app.session_state["bazi_browse_anchor"], original_anchor)
        self.assertEqual(app.radio(key="bazi_browse_period").value, "流年")

        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(1999, 1, 1))
        self.submit(app)
        self.assertNotIn("report", app.session_state)
        self.assertIsNone(app.session_state["bazi_browse_anchor"])
        self.assertNotIn("bazi_browse_year", app.session_state)
        self.assertNotIn("bazi_browse_period", app.session_state)
        self.assertFalse(app.exception)

    def test_manual_place_requires_explicit_dst_fold(self):
        app = self.new_app()
        app.selectbox(key="city").set_value("手動地點").run()
        app.text_input(key="place_name").set_value("New York")
        app.text_input(key="timezone").set_value("America/New_York")
        app.number_input(key="latitude").set_value(40.7)
        app.number_input(key="longitude").set_value(-74.0)
        app.date_input(key="birth_date").set_value(date(2024, 11, 3))
        app.time_input(key="birth_time").set_value(time(1, 30))
        self.submit(app)
        self.assertTrue(app.error)
        self.assertIn("05:30", app.error[0].value)
        self.assertIn("06:30", app.error[0].value)
        app.selectbox(key="birth_fold").set_value("第二次")
        self.submit(app)
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual(
            app.session_state["report"].birth.utc_datetime, datetime(2024, 11, 3, 6, 30, tzinfo=UTC)
        )

    def test_month_navigation_respects_solar_seconds_leap_segments_and_birth(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        bazi = calculate_bazi(birth, datetime(2026, 10, 28, 12))
        self.assertEqual(adjacent_month_query(bazi, 1), bazi.flow_month.ends_at)
        ziwei = calculate_ziwei(birth, datetime(2023, 3, 25, 12))
        following = adjacent_month_query(ziwei, 1)
        self.assertEqual(following.isoformat(), "2023-04-06T00:00:00+08:00")
        second = calculate_ziwei(birth, following.replace(tzinfo=None))
        self.assertEqual(adjacent_month_query(second, -1).isoformat(), "2023-03-22T00:00:00+08:00")
        for calculator in (calculate_bazi, calculate_ziwei):
            self.assertIsNone(adjacent_month_query(calculator(birth, birth.local_datetime), -1))
            end = calculator(birth, datetime(2099, 12, 31, 12))
            self.assertIsNone(adjacent_month_query(end, 1))

    def test_sessions_do_not_share_birth_or_results(self):
        first = self.submit(self.new_app())
        second = self.new_app()
        self.assertNotIn("report", second.session_state)
        self.assertIn("report", first.session_state)

    def test_timeline_birth_day_clamps_to_birth_and_keeps_a_current_fold(self):
        birth = BirthData(
            datetime(2024, 11, 3, 1, 30), BirthPlace("New York", 40.7, -74, "America/New_York"),
            "female", fold=0,
        )
        for query, expected in (
            (birth.resolve_query_time(datetime(2025, 1, 1)), birth.resolved_datetime),
            (birth.resolve_query_time(birth.local_datetime, fold=1), birth.resolve_query_time(birth.local_datetime, fold=1)),
        ):
            with self.subTest(expected=expected.isoformat()):
                actual = day_query(Report(birth, query, {}, {}), birth.local_datetime.date())
                self.assertEqual(actual.astimezone(UTC), expected.astimezone(UTC))

    def test_failed_timeline_day_jump_keeps_the_previous_report(self):
        app = self.new_app()
        app.selectbox(key="city").set_value("手動地點").run()
        app.text_input(key="place_name").set_value("New York")
        app.text_input(key="timezone").set_value("America/New_York")
        app.number_input(key="latitude").set_value(40.7)
        app.number_input(key="longitude").set_value(-74.0)
        app.date_input(key="birth_date").set_value(date(2000, 8, 16))
        app.time_input(key="birth_time").set_value(time(4))
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2025, 1, 1))
        app.time_input(key="query_time").set_value(time(2, 30))
        self.submit(app)
        report = app.session_state["report"]
        app.date_input(key="timing_day_2025-01-01").set_value(date(2026, 3, 8))
        next(b for b in app.button if b.label == "查看當日運限").click().run()
        self.assertEqual(app.session_state["report"], report)
        self.assertTrue(any("不存在" in warning.value for warning in app.warning))
        self.assertFalse(app.exception)

    def test_ambiguous_timeline_jump_preserves_widgets_and_recovery_clears_warning(self):
        app = self.new_app()
        app.selectbox(key="city").set_value("手動地點").run()
        app.text_input(key="place_name").set_value("New York")
        app.text_input(key="timezone").set_value("America/New_York")
        app.number_input(key="latitude").set_value(40.7)
        app.number_input(key="longitude").set_value(-74.0)
        app.date_input(key="birth_date").set_value(date(2000, 8, 16))
        app.time_input(key="birth_time").set_value(time(4))
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2025, 1, 1))
        app.time_input(key="query_time").set_value(time(1, 30))
        self.submit(app)
        report = app.session_state["report"]

        app.date_input(key="timing_day_2025-01-01").set_value(date(2025, 11, 2))
        next(b for b in app.button if b.label == "查看當日運限").click().run()
        self.assertEqual(app.session_state["report"], report)
        self.assertEqual(app.session_state["query_date"], date(2025, 1, 1))
        self.assertEqual(app.session_state["query_time"], time(1, 30))
        self.assertFalse(app.session_state["use_now"])
        self.assertTrue(any("第一次" in w.value and "第二次" in w.value for w in app.warning))
        self.assertFalse(app.exception)

        app.date_input(key="timing_day_2025-01-01").set_value(date(2025, 11, 3))
        next(b for b in app.button if b.label == "查看當日運限").click().run()
        self.assertEqual(app.session_state["report"].query.date(), date(2025, 11, 3))
        self.assertEqual(app.session_state["query_date"], date(2025, 11, 3))
        self.assertNotIn("navigation_error", app.session_state)
        self.assertFalse(any("第一次" in w.value and "第二次" in w.value for w in app.warning))
        self.assertFalse(app.exception)

    def test_back_to_now_resets_ziwei_browse_and_updates_query_state(self):
        app = self.new_app()
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2023, 3, 25))
        app.time_input(key="query_time").set_value(time(12, 34, 56))
        self.submit(app)
        app.session_state["ziwei_browse_open"] = True
        app.run()
        old_anchor = app.session_state["ziwei_browse_anchor"]
        app.button(key="bazi_next").click().run()
        self.assertFalse(app.session_state["use_now"])
        self.assertEqual(app.session_state["ziwei_browse_anchor"], old_anchor)

        app.button(key="bazi_now").click().run()
        report = app.session_state["report"]
        self.assertTrue(app.session_state["use_now"])
        self.assertEqual(app.session_state["query_date"], report.query.date())
        self.assertEqual(app.session_state["query_time"], report.query.time())
        self.assertEqual(app.session_state["ziwei_browse_anchor"], report.charts["ziwei"])
        self.assertNotEqual(app.session_state["ziwei_browse_anchor"], old_anchor)
        self.assertFalse(app.exception)

    def test_failed_ziwei_browse_keeps_ziwei_mode_and_query_widgets(self):
        app = self.new_app()
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2023, 3, 25))
        app.time_input(key="query_time").set_value(time(12, 34, 56))
        self.submit(app)
        app.radio(key="ziwei_mode").set_value("本命").run()
        report = app.session_state["report"]
        app.session_state["ziwei_browse_open"] = True
        app.run()
        later_year = app.number_input(key="ziwei_browse_year").value + 1
        app.number_input(key="ziwei_browse_year").set_value(later_year).run()
        with patch("destiny_calculator.calculate_ziwei", side_effect=ValueError("Ziwei down")):
            app.button(key="ziwei_browse_view").click().run()
        self.assertEqual(app.session_state["report"], report)
        self.assertEqual(app.radio(key="ziwei_mode").value, "本命")
        self.assertEqual(app.session_state["query_date"], date(2023, 3, 25))
        self.assertEqual(app.session_state["query_time"], time(12, 34, 56))
        self.assertFalse(app.session_state["use_now"])
        self.assertTrue(any("Ziwei down" in w.value for w in app.warning))
        self.assertFalse(app.exception)

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_inner_tab_selection_survives_month_navigation(self):
        app = self.submit(self.new_app())
        app.session_state["hour_tabs"] = "八字"
        app.run()
        app.button(key="bazi_next").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["hour_tabs"], "八字")

    def test_six_charts_and_western_natal_stays_fixed_on_month_navigation(self):
        app = self.submit(self.new_app())
        self.assertEqual(
            set(app.session_state["report"].charts),
            {"bazi", "ziwei", "western", "jyotish", "qizheng", "heluo", *BIRTHDAY},
        )
        natal = app.session_state["report"].charts["western"]
        self.assertTrue(next(t for t in app.tabs if t.label == "運限時間軸").get("vega_lite_chart"))
        for label in ("西洋占星", "印度占星", "七政四餘", "河洛理數", *BIRTHDAY.values()):
            self.assertTrue(next(tab for tab in app.tabs if tab.label == label).get("download_button"))
        app.button(key="bazi_next").click().run()
        self.assertEqual(app.session_state["report"].charts["western"], natal)
        self.assertFalse(app.exception)
        query = app.session_state["report"].query
        picked = date(query.year - 1, 4, 15)
        app.date_input(key=f"timing_day_{query.date().isoformat()}").set_value(picked)
        next(b for b in app.button if b.label == "查看當日運限").click().run()
        self.assertEqual(app.session_state["report"].query.date(), picked)
        self.assertEqual(app.session_state["report"].charts["western"], natal)
        self.assertFalse(app.exception)

    def test_missing_western_data_preserves_chinese_results(self):
        with patch(
            "destiny_calculator.western._verified_files",
            side_effect=ValueError("missing ephemeris"),
        ):
            app = self.submit(self.new_app())
        self.assertEqual(set(app.session_state["report"].charts), {"bazi", "ziwei", "heluo", *BIRTHDAY})
        self.assertEqual(set(app.session_state["report"].errors), {"western", "jyotish", "qizheng"})
        self.assertTrue(app.warning)
        self.assertFalse(app.exception)

    def test_bazi_relation_formatting_and_sections(self):
        self.assertEqual(
            format_bazi_relation(BaziRelation("六沖", ("年支", "日支"), ("子", "午"))),
            "年支子 — 日支午：六沖",
        )
        self.assertEqual(
            format_bazi_relation(BaziRelation("三合局", ("年支", "月支", "日支"), ("申", "子", "辰"))),
            "年支申 — 月支子 — 日支辰：三合局",
        )

        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        chart = calculate_bazi(birth, datetime(2026, 10, 28, 12))
        sections = dict(bazi_relation_sections(chart))
        self.assertEqual(
            list(sections),
            ["本命四柱", "大運（辛巳）", "流年（丙午）", "流月（戊戌）"],
        )
        self.assertIn("月支申 — 時支寅：六沖", sections["本命四柱"])
        self.assertIn("時支寅 — 大運支巳：相刑", sections["大運（辛巳）"])
        self.assertIn("時支寅 — 大運支巳：六害", sections["大運（辛巳）"])
        self.assertIn("日支午 — 流年支午：相刑", sections["流年（丙午）"])
        self.assertIn("日支午 — 時支寅 — 流月支戌：三合局", sections["流月（戊戌）"])

        # Queries before luck starts have current_luck=None and must skip the luck section.
        pre_luck = calculate_bazi(birth, datetime(2001, 1, 1, 12))
        self.assertIsNone(pre_luck.current_luck)
        pre_titles = [title for title, _ in bazi_relation_sections(pre_luck)]
        self.assertIn("本命四柱", pre_titles)
        self.assertFalse(any(title.startswith("大運") for title in pre_titles))

    def test_bazi_tab_renders_relations_one_per_line(self):
        app = self.new_app()
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2026, 10, 28))
        app.time_input(key="query_time").set_value(time(12, 0, 0))
        self.submit(app)
        self.assertFalse(app.exception)

        chart = app.session_state["report"].charts["bazi"]
        bazi_tab = next(tab for tab in app.tabs if tab.label == "八字")
        self.assertIn("合沖刑害", [item.value for item in bazi_tab.subheader])
        rendered = [item.value for item in bazi_tab.markdown]
        for title, lines in bazi_relation_sections(chart):
            self.assertIn(f"**{title}**", rendered)
            for line in lines:
                self.assertIn(line, rendered)
        self.assertIn("月支申 — 時支寅：六沖", rendered)
        self.assertIn("日支午 — 流年支午：相刑", rendered)
        self.assertIn("日支午 — 時支寅 — 流月支戌：三合局", rendered)

    def test_bazi_tab_skips_luck_relations_before_luck_starts(self):
        app = self.new_app()
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2001, 1, 1))
        app.time_input(key="query_time").set_value(time(12, 0, 0))
        self.submit(app)
        self.assertFalse(app.exception)

        chart = app.session_state["report"].charts["bazi"]
        self.assertIsNone(chart.current_luck)
        bazi_tab = next(tab for tab in app.tabs if tab.label == "八字")
        rendered = [item.value for item in bazi_tab.markdown]
        self.assertIn("合沖刑害", [item.value for item in bazi_tab.subheader])
        self.assertIn("**本命四柱**", rendered)
        self.assertFalse(any(line.startswith("**大運") for line in rendered))

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_jyotish_division_radio_and_escaped_place_name(self):
        app = self.new_app()
        app.selectbox(key="city").set_value("手動地點").run()
        app.text_input(key="place_name").set_value('A&B <測試> "地點"')
        app.text_input(key="timezone").set_value("Asia/Taipei")
        app.number_input(key="latitude").set_value(25.05306)
        app.number_input(key="longitude").set_value(121.52639)
        self.submit(app)
        self.assertFalse(app.exception)
        app.radio(key="jyotish_division").set_value("D9 九分盤").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.radio(key="jyotish_division").value, "D9 九分盤")
        app.radio(key="jyotish_division").set_value("D10 十分盤").run()
        self.assertFalse(app.exception)
        self.assertTrue(any("&lt;測試&gt;" in block.value for block in app.html))

    def _submit_at_fixed_query(self, *, birth_date=None, query_date=date(2026, 12, 24), query_time=time(12, 0)):
        app = self.new_app()
        if birth_date is not None:
            app.date_input(key="birth_date").set_value(birth_date)
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(query_date)
        app.time_input(key="query_time").set_value(query_time)
        return self.submit(app)

    def test_timeline_lists_bazi_luck_and_ziwei_limit(self):
        app = self._submit_at_fixed_query()
        self.assertFalse(app.exception)
        timeline_tab = next(tab for tab in app.tabs if tab.label == "運限時間軸")
        df = timeline_tab.dataframe[0].value
        rows = set(zip(df["運限"], df["區段"]))
        self.assertIn(("八字大運", "辛巳"), rows)
        self.assertIn(("紫微大限", "庚辰 · 夫妻"), rows)

    def test_timeline_omits_both_rows_before_the_first_period(self):
        app = self._submit_at_fixed_query(birth_date=date(2026, 12, 1))
        self.assertFalse(app.exception)
        timeline_tab = next(tab for tab in app.tabs if tab.label == "運限時間軸")
        df = timeline_tab.dataframe[0].value
        lanes = set(df["運限"])
        self.assertNotIn("八字大運", lanes)
        self.assertNotIn("紫微大限", lanes)

    def test_timeline_keeps_other_rows_when_ziwei_fails(self):
        with patch("destiny_calculator.calculate_ziwei", side_effect=ValueError("ziwei down")):
            app = self._submit_at_fixed_query()
        self.assertFalse(app.exception)
        timeline_tab = next(tab for tab in app.tabs if tab.label == "運限時間軸")
        df = timeline_tab.dataframe[0].value
        lanes = set(df["運限"])
        self.assertIn("八字大運", lanes)
        self.assertNotIn("紫微大限", lanes)

    def test_timeline_day_jump_moves_the_ziwei_limit_on_lunar_new_year(self):
        app = self._submit_at_fixed_query()
        self.assertTrue(any("紫微大限" in block.value for block in app.html))
        for day, expected in ((date(2032, 2, 10), "庚辰 · 夫妻"), (date(2032, 2, 11), "己卯 · 子女")):
            with self.subTest(day=day):
                query = app.session_state["report"].query
                app.date_input(key=f"timing_day_{query.date().isoformat()}").set_value(day)
                next(b for b in app.button if b.label == "查看當日運限").click().run()
                self.assertFalse(app.exception)
                timeline_tab = next(tab for tab in app.tabs if tab.label == "運限時間軸")
                df = timeline_tab.dataframe[0].value
                self.assertEqual(list(df[df["運限"] == "紫微大限"]["區段"]), [expected])

    def test_timeline_full_range_lists_the_first_limit_before_it_starts(self):
        app = self._submit_at_fixed_query(birth_date=date(2026, 12, 1))
        timeline_tab = next(tab for tab in app.tabs if tab.label == "運限時間軸")
        current, full_range = (frame.value for frame in timeline_tab.dataframe[:2])
        self.assertNotIn("紫微大限", set(current["運限"]))
        self.assertIn("紫微大限", set(full_range["運限"]))

    def test_timeline_keeps_the_ziwei_row_when_bazi_fails(self):
        with patch("destiny_calculator.calculate_bazi", side_effect=ValueError("bazi down")):
            app = self._submit_at_fixed_query()
        self.assertFalse(app.exception)
        timeline_tab = next(tab for tab in app.tabs if tab.label == "運限時間軸")
        lanes = set(timeline_tab.dataframe[0].value["運限"])
        self.assertIn("紫微大限", lanes)
        self.assertNotIn("八字大運", lanes)

    def test_timeline_palette_has_one_colour_per_row(self):
        self.assertEqual(len(TIMELINE_PALETTE), len(set(TIMELINE_PALETTE)))
        self.assertGreaterEqual(len(TIMELINE_PALETTE), len(TIMING_LEVELS))

