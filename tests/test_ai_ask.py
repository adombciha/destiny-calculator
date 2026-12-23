import http.client
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

HAS_UI = importlib.util.find_spec("streamlit") is not None
if HAS_UI:
    from app_ui import ai_engines as ai_ask
    from app_ui.ai_ask import Chat, ask
    from app_ui.report import Report

ROOT = Path(__file__).resolve().parents[1]


def _done(rc=0, out="", err=""):
    return subprocess.CompletedProcess([], rc, out, err)


def _json(**fields):
    return json.dumps(fields)


def _codex_failed(message):
    """stdout of a failed `codex exec --json`, in the shape codex 0.164.0 printed."""
    return "\n".join((
        _json(type="thread.started", thread_id="t-1"),
        _json(type="turn.started"),
        _json(type="error", message=message),
        _json(type="turn.failed", error={"message": message}),
    ))


CODEX_OUT = "\n".join((
    '{"type":"thread.started","thread_id":"t-1"}',
    '{"type":"item.completed","item":{"id":"item_0","type":"error","message":"Ignoring malformed agent role"}}',
    '{"type":"item.completed","item":{"id":"item_1","type":"agent_message","text":"ChatGPT 的完整回答內容"}}',
    '{"type":"turn.completed","usage":{"cached_input_tokens":3}}',
))


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class RunEngineTests(unittest.TestCase):
    def setUp(self):
        workdir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, workdir, ignore_errors=True)
        patcher = patch.object(ai_ask, "WORKDIR", workdir / "ai")
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_with(self, key, result=None, side_effect=None, env=None, session=""):
        with (
            patch.object(ai_ask.shutil, "which", return_value="/usr/bin/x"),
            patch.object(ai_ask.subprocess, "run", return_value=result, side_effect=side_effect) as run,
            patch.dict(os.environ, env or {}, clear=False),
        ):
            outcome = ai_ask.run_engine(key, "問題", session=session)
        return outcome, run

    def test_claude_gets_prompt_on_stdin_with_no_tools_or_user_settings(self):
        out = _json(result="Claude 的完整回答內容", session_id="s-1", is_error=False)
        outcome, run = self.run_with("claude-sonnet", _done(out=out))
        self.assertEqual(outcome, ai_ask.Result(True, "Claude 的完整回答內容", session="s-1"))
        argv, kwargs = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(argv[:6], ["claude", "-p", "--model", "claude-sonnet-5-5", "--output-format", "json"])
        for flag in ("--tools", "--setting-sources", "--strict-mcp-config"):
            self.assertIn(flag, argv)
        self.assertNotIn("--no-session-persistence", argv, "the session is kept so it can be continued")
        self.assertNotIn("--resume", argv)
        self.assertEqual(kwargs["input"], "問題")
        self.assertEqual(Path(kwargs["cwd"]), ai_ask.WORKDIR, "always the same folder, so --resume finds it")

    def test_each_tool_continues_its_own_conversation(self):
        cases = {
            "claude-opus": (_json(result="Claude 的完整回答內容", session_id="s-1"), ["--resume", "s-1"], "s-1"),
            "codex": (CODEX_OUT, ["resume", "s-1", "-"], "t-1"),
            "gemini-neon": (_json(status="SUCCESS", response="Gemini 的完整回答內容", conversation_id="s-1"),
                            ["--conversation", "s-1"], "s-1"),
        }
        for key, (out, tail, session) in cases.items():
            with self.subTest(key):
                outcome, run = self.run_with(key, _done(out=out), session="s-1")
                argv = run.call_args.args[0]
                self.assertTrue(outcome.ok, outcome)
                self.assertEqual(outcome.session, session)
                joined = " ".join(argv)
                self.assertIn(" ".join(tail), joined)

    def test_codex_names_its_model_and_effort_and_turns_hooks_off(self):
        outcome, run = self.run_with("codex", _done(out=CODEX_OUT))
        argv = run.call_args.args[0]
        self.assertEqual(outcome.text, "ChatGPT 的完整回答內容", "config warnings in the stream are not the answer")
        self.assertEqual(outcome.session, "t-1")
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-6-luna")
        self.assertIn('model_reasoning_effort="medium"', argv)
        self.assertNotIn("--ephemeral", argv, "the thread is kept so it can be continued")
        self.assertEqual(argv[argv.index("--disable") + 1], "hooks")
        self.assertEqual(argv[-1], "-")

    def test_gemini_takes_the_question_on_p_in_plan_mode(self):
        out = _json(status="SUCCESS", response="Gemini 的完整回答內容", conversation_id="c-1")
        outcome, run = self.run_with("gemini-helium", _done(out=out))
        argv, kwargs = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(outcome, ai_ask.Result(True, "Gemini 的完整回答內容", session="c-1"))
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-helium-medium")
        self.assertEqual(argv[argv.index("--mode") + 1], "plan", "plan mode keeps agy from acting")
        self.assertNotIn("--disable-slash-commands", argv, "it would switch plan mode off")
        self.assertEqual(argv[-1], "-p=問題", "agy reads no stdin in print mode")
        self.assertIsNone(kwargs["input"])
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)

    def test_gemini_models_skip_carbon_and_xhigh(self):
        models = [e.model for e in ai_ask.ENGINES.values() if e.tool == "agy"]
        self.assertEqual(models, ["gemini-helium-medium", "gemini-4-neon-high"])

    # Written out here rather than read from the module, so a name dropped there fails.
    PAY_PER_USE = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                   "ANTHROPIC_PROFILE", "ANTHROPIC_FEDERATION_RULE_ID",
                   "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
                   "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_MANTLE",
                   "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
                   "OPENAI_API_KEY", "CODEX_API_KEY",
                   "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI")

    def test_pay_per_use_settings_never_reach_the_child_but_the_subscription_token_does(self):
        keys = {name: "x" for name in self.PAY_PER_USE} | {"CLAUDE_CODE_OAUTH_TOKEN": "keep"}
        for engine in ("claude-opus", "codex", "gemini-neon"):
            with self.subTest(engine):
                _, run = self.run_with(engine, _done(out="{}"), env=keys)
                env = run.call_args.kwargs["env"]
                for name in self.PAY_PER_USE:
                    self.assertNotIn(name, env)
                self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "keep")

    def test_settings_that_only_look_like_provider_switches_reach_the_child(self):
        # Shares the CLAUDE_CODE_USE_ prefix but has nothing to do with billing.
        kept = {"CLAUDE_CODE_USE_POWERSHELL_TOOL": "1"}
        switches = {"CLAUDE_CODE_USE_FOUNDRY": "1", "ANTHROPIC_FEDERATION_RULE_ID": "rule"}
        with patch.dict(os.environ, kept | switches):
            _, run = self.run_with("claude-sonnet", _done(out="{}"))
            self.assertEqual({k: os.environ[k] for k in switches}, switches, "the app's own environment is left alone")
        env = run.call_args.kwargs["env"]
        self.assertEqual(env["CLAUDE_CODE_USE_POWERSHELL_TOOL"], "1")
        for name in switches:
            self.assertNotIn(name, env)

    def test_timeout_is_explained(self):
        outcome, _ = self.run_with("codex", side_effect=subprocess.TimeoutExpired(["codex"], 1))
        self.assertFalse(outcome.ok)
        self.assertIn("5 分鐘內沒有回答", outcome.text)

    def test_broken_or_tag_only_output_is_not_shown_as_an_answer(self):
        for answer in ("Ꮯ<reasoning_effort>10</reasoning_effort>", "<x>", "好"):
            with self.subTest(answer):
                outcome, _ = self.run_with("claude-opus", _done(out=_json(result=answer, session_id="s")))
                self.assertFalse(outcome.ok)
                self.assertIn("回答不完整", outcome.text)
                self.assertIn(answer, outcome.detail)
        outcome, _ = self.run_with("claude-opus", _done(out=_json(result="2027 年要多注意健康。", session_id="s")))
        self.assertTrue(outcome.ok, "a short real sentence still counts")

    def test_failures_come_back_in_chinese(self):
        cases = {
            "exit": (_done(rc=1, err="boom"), "這次沒有回答", "代碼 1\nboom"),
            "empty": (_done(rc=0, out="  "), "這次沒有回答", "代碼 0"),
            "not json": (_done(rc=0, out="plain text"), "這次沒有回答", "代碼 0"),
            "signed out": (_done(rc=1, err="Not logged in. Run codex login"), "還沒登入", "Not logged in"),
        }
        for name, (result, expected, detail) in cases.items():
            with self.subTest(name):
                outcome, _ = self.run_with("claude-sonnet", result)
                self.assertFalse(outcome.ok)
                self.assertIn(expected, outcome.text)
                self.assertNotIn("代碼", outcome.text, "raw output stays in the details")
                self.assertIn(detail, outcome.detail)

    def test_gemini_failure_status_is_not_an_answer(self):
        outcome, _ = self.run_with("gemini-neon", _done(out=_json(status="ERROR", response="")))
        self.assertFalse(outcome.ok)
        self.assertIn("這次沒有回答", outcome.text)

    def test_a_conversation_that_cannot_be_continued_asks_for_a_restart(self):
        # Each CLI's own words for an unknown id, as printed on 2026-12-20.
        lost = {
            "claude-opus": _done(rc=1, err="No conversation found with session ID: s-9"),
            "codex": _done(rc=1, err="Error: thread/resume: thread/resume failed: no rollout found for thread id s-9"),
            "gemini-neon": _done(rc=1, out=_json(status="ERROR", response="", error='conversation "s-9" not found'),
                                 err='error: conversation "s-9" not found'),
        }
        for key, result in lost.items():
            with self.subTest(key):
                outcome, _ = self.run_with(key, result, session="s-9")
                self.assertFalse(outcome.ok)
                self.assertIn("接不上", outcome.text)
                self.assertIn("重新開始", outcome.text)

    def test_other_failures_in_a_conversation_keep_it_for_a_retry(self):
        cases = {
            "usage limit": _done(rc=1, err="You've hit your usage limit. Try again later."),
            "network": _done(rc=1, err="stream disconnected before completion"),
            "empty answer": _done(out=_json(result="", session_id="s-9")),
            "error flag with exit 0": _done(out=_json(is_error=True, result="Overloaded", session_id="s-9")),
        }
        for name, result in cases.items():
            with self.subTest(name):
                outcome, _ = self.run_with("claude-sonnet", result, session="s-9")
                self.assertFalse(outcome.ok)
                self.assertNotIn("接不上", outcome.text, "not a lost conversation: retrying it can work")
                self.assertIn("再送一次", outcome.text)

    def test_a_rejected_sign_in_is_recognised(self):
        # Claude's words are from https://code.claude.com/docs/en/errors
        claude = (
            "Failed to authenticate: OAuth session expired and could not be refreshed",
            "Failed to authenticate: OAuth token revoked. Please log in again or contact your administrator.",
            "Failed to authenticate. API Error: 401 OAuth access token has expired",
            "Please run /login · API Error: 401 Invalid authentication credentials",
        )
        codex = ("Your access token could not be refreshed because your refresh token was revoked. "
                 "Please log out and sign in again.")
        cases = [("claude-sonnet", _done(rc=1, out=_json(is_error=True, result=m)), "") for m in claude]
        cases += [("claude-sonnet", cases[0][1], "s-9"), ("codex", _done(rc=1, err=codex), "")]
        for key, result, session in cases:
            with self.subTest(key=key, session=session, output=result.stdout or result.stderr):
                outcome, _ = self.run_with(key, result, session=session)
                self.assertFalse(outcome.ok)
                self.assertTrue(outcome.signed_out)
                self.assertIn("還沒登入", outcome.text)
                self.assertNotIn("重新開始", outcome.text, "signing in again is enough")

    def test_other_failures_do_not_count_as_signed_out(self):
        for message in ("boom", "You've hit your usage limit. Try again later.",
                        "stream disconnected before completion", "Overloaded", "Credit balance is too low",
                        "No conversation found with session ID: s-9"):
            with self.subTest(message):
                outcome, _ = self.run_with("claude-sonnet", _done(rc=1, err=message), session="s-9")
                self.assertFalse(outcome.signed_out)
        outcome, _ = self.run_with("claude-sonnet", _done(out=_json(result="Claude 的完整回答內容", session_id="s")))
        self.assertFalse(outcome.signed_out)

    def test_a_blocked_sign_in_refresh_does_not_count_as_signed_out(self):
        # The saved sign-in was not turned down, and with a full disk a new one could not be saved either.
        for message in (
            "Failed to refresh OAuth token: another Claude Code process is refreshing it or exited mid-refresh. "
            "This is usually transient; retry in a minute, and if it persists close other Claude Code processes "
            "or sign in again",
            "Failed to refresh OAuth token: the disk that holds the Claude Code config directory (~/.claude by "
            "default), or your disk quota on it, is full. Delete files you no longer need on that disk and retry; "
            "signing in again won't help",
        ):
            with self.subTest(message):
                outcome, _ = self.run_with("claude-sonnet", _done(rc=1, out=_json(is_error=True, result=message)))
                self.assertFalse(outcome.signed_out)
                self.assertIn("請稍後再試", outcome.text)

    def test_bare_401_and_non_auth_outcomes_do_not_count_as_signed_out(self):
        for message in ("Error 401: temporary failure", "session 401 timed out", "401 tokens"):
            with self.subTest(message=message):
                outcome, _ = self.run_with("claude-sonnet", _done(rc=1, err=message))
                self.assertFalse(outcome.signed_out)
        # A real answer mentioning login or 401 is still a normal answer.
        ok, _ = self.run_with("claude-sonnet", _done(out=_json(result="看到 API Error: 401 請檢查 login 紀錄",
                                                               session_id="s-1")))
        self.assertTrue(ok.ok)
        self.assertFalse(ok.signed_out)
        # Broken output, timeouts, start failures, and missing CLIs are never signed_out.
        broken, _ = self.run_with("claude-sonnet", _done(out=_json(result="log", session_id="s-1")))
        self.assertFalse(broken.ok)
        self.assertFalse(broken.signed_out)
        timed_out, _ = self.run_with("codex", side_effect=subprocess.TimeoutExpired(["codex"], 1))
        self.assertFalse(timed_out.signed_out)
        cannot_start, _ = self.run_with("claude-sonnet", side_effect=PermissionError("denied"))
        self.assertFalse(cannot_start.signed_out)
        with patch.object(ai_ask.shutil, "which", return_value=None):
            self.assertFalse(ai_ask.run_engine("gemini-neon", "問題").signed_out)

    def test_zero_exit_auth_error_and_follow_up_rejections_are_recognised(self):
        cases = (
            ("claude-sonnet", _done(rc=0, out=_json(is_error=True,
                                                    result="Failed to authenticate: OAuth token revoked")), ""),
            ("gemini-helium", _done(rc=0, out=_json(status="ERROR", error="Please sign in again")), "c-9"),
            ("gemini-neon", _done(rc=1, err="Not logged in"), "c-9"),
            ("codex", _done(rc=1, err="Please log out and sign in again."), "t-1"),
        )
        for key, result, session in cases:
            with self.subTest(key=key, session=session):
                outcome, _ = self.run_with(key, result, session=session)
                self.assertFalse(outcome.ok)
                self.assertTrue(outcome.signed_out)
                self.assertIn("還沒登入", outcome.text)
                self.assertNotIn("重新開始", outcome.text)

    def test_a_rejected_sign_in_is_recognised_despite_stderr_warnings(self):
        warning = "WARNING: proceeding, even though we could not create PATH aliases"
        cases = {
            "codex used token": ("codex", _done(rc=1, err=warning, out=_codex_failed(
                "Your access token could not be refreshed because your refresh token was already used. "
                "Please log out and sign in again."))),
            "codex 401": ("codex", _done(rc=1, err=warning, out=_codex_failed(
                "unexpected status 401 Unauthorized: Your authentication token has been invalidated. "
                "Please try signing in again., url: https://example.test/v1/responses"))),
            "claude": ("claude-sonnet", _done(rc=1, err="Warning: something unrelated", out=_json(
                is_error=True, result="Failed to authenticate. API Error: 401 OAuth token has expired."))),
        }
        for name, (key, result) in cases.items():
            with self.subTest(name):
                outcome, _ = self.run_with(key, result)
                self.assertTrue(outcome.signed_out, outcome)
                self.assertIn("還沒登入", outcome.text)

    def test_a_temporary_codex_refresh_failure_does_not_count_as_signed_out(self):
        log = ("2026-12-23T16:02:52.548742Z ERROR codex_login::auth::manager: "
               "Failed to refresh token status=503 Service Unavailable")
        cases = {"reported": _codex_failed("Failed to refresh token: 503 Service Unavailable"), "stderr only": ""}
        for name, out in cases.items():
            with self.subTest(name):
                outcome, _ = self.run_with("codex", _done(rc=1, out=out, err=log))
                self.assertFalse(outcome.signed_out, outcome)
                self.assertIn("請稍後再試", outcome.text)

    def test_the_reported_reason_is_in_the_details_with_the_stderr_log(self):
        limit = "You’ve hit your usage limit. Try again later."
        log = [f"ERROR rmcp::transport::worker: line {n}" for n in range(8)]
        outcome, _ = self.run_with("codex", _done(rc=1, out=_codex_failed(limit), err="\n".join(log)))
        self.assertIn(limit, outcome.detail)
        self.assertIn(log[-1], outcome.detail)
        self.assertFalse(outcome.signed_out)

    def test_codex_reconnect_notices_before_an_answer_do_not_hide_it(self):
        notice = _json(type="error", message="Reconnecting... 1/5 (unexpected status 401 Unauthorized)")
        lines = CODEX_OUT.splitlines()
        outcome, _ = self.run_with("codex", _done(out="\n".join((lines[0], notice, *lines[1:]))))
        self.assertEqual(outcome, ai_ask.Result(True, "ChatGPT 的完整回答內容", session="t-1"))

    def test_odd_failure_shapes_fall_back_to_stderr(self):
        for key, out in (("codex", '{"type":"turn.failed","error":null}'),
                         ("codex", '{"type":"turn.failed"}'),
                         ("codex", '{"type":"error","message":null}'),
                         ("gemini-neon", _json(status="ERROR"))):
            with self.subTest(out):
                outcome, _ = self.run_with(key, _done(rc=1, out=out, err="boom"))
                self.assertIn("boom", outcome.detail)
                self.assertFalse(outcome.signed_out)
        # A bare status is not a reason: stderr is still judged.
        outcome, _ = self.run_with("gemini-neon", _done(out=_json(status="ERROR"), err="Not logged in"))
        self.assertTrue(outcome.signed_out)

    def test_stderr_auth_text_does_not_override_a_reported_non_auth_error(self):
        auth_noise = "Not logged in. Please sign in again."
        cases = {
            "codex": ("codex", _codex_failed("Overloaded")),
            "claude": ("claude-sonnet", _json(is_error=True, result="Overloaded")),
            "gemini": ("gemini-neon", _json(status="ERROR", error="Overloaded")),
        }
        for name, (key, out) in cases.items():
            with self.subTest(name):
                outcome, _ = self.run_with(key, _done(rc=1, out=out, err=auth_noise))
                self.assertFalse(outcome.ok)
                self.assertFalse(outcome.signed_out, outcome)
                self.assertIn("請稍後再試", outcome.text)
                self.assertIn("Overloaded", outcome.detail)
                self.assertIn(auth_noise, outcome.detail)
        # Conversely, a refresh-blocked message on stderr does not suppress a reported auth rejection.
        outcome, _ = self.run_with(
            "claude-sonnet",
            _done(rc=1, out=_json(is_error=True, result="Failed to authenticate: OAuth token revoked"),
                  err="Failed to refresh OAuth token: transient"),
        )
        self.assertTrue(outcome.signed_out, outcome)

    def test_session_lost_on_stderr_is_still_detected_when_json_reports_an_error(self):
        cases = {
            "codex": ("codex", _codex_failed("request failed"), "Error: no rollout found for thread id s-9"),
            "claude": ("claude-sonnet", _json(is_error=True, result="request failed"),
                       "No conversation found with session ID: s-9"),
        }
        for name, (key, out, err) in cases.items():
            with self.subTest(name):
                outcome, _ = self.run_with(key, _done(rc=1, out=out, err=err), session="s-9")
                self.assertFalse(outcome.signed_out)
                self.assertIn("接不上", outcome.text)
                self.assertIn("重新開始", outcome.text)
        # Sign-in rejection still takes precedence over a session-lost line on stderr.
        outcome, _ = self.run_with(
            "codex",
            _done(rc=1, out=_codex_failed("unexpected status 401 Unauthorized"),
                  err="Error: no rollout found for thread id s-9"),
            session="s-9",
        )
        self.assertTrue(outcome.signed_out)
        self.assertIn("還沒登入", outcome.text)

    def test_non_zero_exit_never_becomes_an_answer_or_incomplete_reply(self):
        cases = {
            "codex answer": ("codex", _done(rc=1, out=CODEX_OUT, err="process killed"), False),
            "claude broken": ("claude-sonnet", _done(rc=1, out=_json(result="好", session_id="s-1"), err="crash"), False),
            "claude auth stderr": ("claude-sonnet", _done(rc=1, out=_json(result="Claude 的完整回答內容", session_id="s-1"),
                                                          err="Not logged in"), True),
            "gemini answer": ("gemini-neon", _done(rc=1, out=_json(status="SUCCESS", response="Gemini 的完整回答內容",
                                                                   conversation_id="c-1"), err="boom"), False),
        }
        for name, (key, result, signed_out) in cases.items():
            with self.subTest(name):
                outcome, _ = self.run_with(key, result)
                self.assertFalse(outcome.ok)
                self.assertEqual(outcome.signed_out, signed_out)
                self.assertNotIn("回答不完整", outcome.text)
                self.assertIn(result.stderr, outcome.detail)

    def test_codex_turn_failed_after_an_answer_discards_the_answer(self):
        lines = CODEX_OUT.splitlines()
        failed_401 = "\n".join((*lines[:3], _json(type="turn.failed", error={"message": "unexpected status 401 Unauthorized"})))
        outcome, _ = self.run_with("codex", _done(rc=0, out=failed_401))
        self.assertFalse(outcome.ok)
        self.assertTrue(outcome.signed_out)
        self.assertIn("unexpected status 401", outcome.detail)

        failed_null = "\n".join((*lines[:3], '{"type":"turn.failed","error":null}'))
        outcome, _ = self.run_with("codex", _done(rc=0, out=failed_null))
        self.assertFalse(outcome.ok)
        self.assertFalse(outcome.signed_out)
        self.assertNotIn("ChatGPT 的完整回答內容", outcome.text)

        error_then_null = "\n".join((
            _json(type="error", message="You've hit your usage limit"),
            '{"type":"turn.failed","error":null}',
        ))
        outcome, _ = self.run_with("codex", _done(rc=1, out=error_then_null, err="stderr noise"))
        self.assertFalse(outcome.signed_out)
        self.assertIn("You've hit your usage limit", outcome.detail)
        self.assertIn("stderr noise", outcome.detail)

    def test_codex_item_error_warnings_are_ignored_on_failure(self):
        warning_item = '{"type":"item.completed","item":{"id":"item_0","type":"error","message":"Please log in for MCP"}}'
        outcome, _ = self.run_with("codex", _done(rc=1, out=warning_item, err="temporary network error"))
        self.assertFalse(outcome.ok)
        self.assertFalse(outcome.signed_out)
        self.assertIn("temporary network error", outcome.detail)

    def test_empty_reported_errors_and_plain_text_stdout_fall_back_to_stderr(self):
        for out in (_json(is_error=True, result=""), _json(is_error=True, result="   ")):
            with self.subTest(claude_empty=out):
                outcome, _ = self.run_with("claude-sonnet", _done(rc=1, out=out, err="Not logged in"))
                self.assertTrue(outcome.signed_out)
        outcome, _ = self.run_with("claude-sonnet", _done(rc=1, out=_json(is_error=True, result=""), err=""))
        self.assertFalse(outcome.ok)
        self.assertFalse(outcome.signed_out)
        self.assertIn('"is_error": true', outcome.detail)

        outcome, _ = self.run_with(
            "gemini-neon",
            _done(rc=1, out=_json(status="ERROR", error="Please sign in again"), err="WARNING: unrelated"),
        )
        self.assertTrue(outcome.signed_out)
        self.assertIn("Please sign in again", outcome.detail)
        self.assertIn("WARNING: unrelated", outcome.detail)

        for key in ("claude-sonnet", "gemini-neon"):
            with self.subTest(plain_text=key):
                outcome, _ = self.run_with(key, _done(rc=1, out="not json at all", err="Not logged in"))
                self.assertTrue(outcome.signed_out)
                self.assertNotIn("Expecting value", outcome.detail)

    def test_login_word_boundary_matches_commands_but_not_identifiers(self):
        for message in ("/login required", "Run codex login first", "Please log in", "unexpected status 401 Unauthorized"):
            with self.subTest(signed_out=message):
                outcome, _ = self.run_with("codex", _done(rc=1, err=message))
                self.assertTrue(outcome.signed_out, message)
        for message in ("codex_login::auth: timeout", "cataloging failed", "relogin_helper crashed"):
            with self.subTest(not_signed_out=message):
                outcome, _ = self.run_with("codex", _done(rc=1, err=message))
                self.assertFalse(outcome.signed_out, message)

    def test_claude_error_flag_is_not_an_answer(self):
        outcome, _ = self.run_with("claude-sonnet", _done(out=_json(is_error=True, result="Credit balance is too low")))
        self.assertFalse(outcome.ok)
        self.assertIn("這次沒有回答", outcome.text)
        self.assertIn("Credit balance is too low", outcome.detail)

    def test_odd_output_never_crashes_or_invents_an_id(self):
        cases = {
            "codex number line": ("codex", "123\n" + CODEX_OUT, True, "t-1"),
            "codex null text": ("codex", '{"type":"item.completed","item":{"type":"agent_message","text":null}}', False, ""),
            "codex null item": ("codex", '{"type":"item.completed","item":null}', False, ""),
            "claude null id": ("claude-sonnet", _json(result="Claude 的完整回答內容", session_id=None), True, ""),
            "claude null result": ("claude-sonnet", _json(result=None, session_id="s-1"), False, ""),
            "gemini null id": ("gemini-neon", _json(status="SUCCESS", response="Gemini 的完整回答內容",
                                                    conversation_id=None), True, ""),
            "json list": ("gemini-neon", "[1, 2]", False, ""),
        }
        for name, (key, out, ok, session) in cases.items():
            with self.subTest(name):
                outcome, _ = self.run_with(key, _done(out=out))
                self.assertEqual(outcome.ok, ok, outcome)
                self.assertEqual(outcome.session, session, "never the text 'None'")

    def test_cli_that_cannot_start_is_explained(self):
        outcome, _ = self.run_with("claude-sonnet", side_effect=PermissionError("denied"))
        self.assertFalse(outcome.ok)
        self.assertIn("沒辦法啟動", outcome.text)
        self.assertIn("denied", outcome.detail)

    def test_missing_cli_is_explained(self):
        with patch.object(ai_ask.shutil, "which", return_value=None):
            outcome = ai_ask.run_engine("gemini-neon", "問題")
        self.assertFalse(outcome.ok)
        self.assertIn("還沒有安裝", outcome.text)


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class ConversationTests(unittest.TestCase):
    """ask(): what each question sends, for a CLI and for the local model."""

    @classmethod
    def setUpClass(cls):
        from datetime import datetime

        from destiny_calculator import BirthData, calculate_bazi, get_city
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        cls.query = birth.resolve_query_time(datetime(2026, 12, 19, 12))
        cls.report = Report(birth, cls.query, {"bazi": calculate_bazi(birth, datetime(2026, 12, 19, 12))}, {})

    def ask(self, chat, question, topic="事業", result=None, report=None):
        result = result or ai_ask.Result(True, "完整的回答內容在這裡", session="s-1")
        with patch("app_ui.ai_ask.run_engine", return_value=result) as run:
            ask(chat, report or self.report, topic, question)
        return run

    def test_first_question_carries_the_brief_and_follow_ups_only_the_question(self):
        chat = Chat(self.report.birth, "claude-opus", None)
        first = self.ask(chat, "事業如何？")
        self.assertIn("命盤摘要", first.call_args.args[1])
        self.assertEqual(first.call_args.kwargs["session"], "")
        second = self.ask(chat, "那明年呢？")
        self.assertEqual(second.call_args.args[1], "追問：那明年呢？")
        self.assertEqual(second.call_args.kwargs["session"], "s-1")
        self.assertEqual([t.question for t in chat.turns], ["事業如何？", "那明年呢？"])

    def test_the_brief_is_built_from_the_report_fields_for_first_and_supplement(self):
        birth = self.report.birth
        later = birth.resolve_query_time(self.query.replace(year=2027, tzinfo=None))
        first_report = Report(birth, self.query, self.report.charts, {"western": "西洋算不出"})
        from destiny_calculator import calculate_bazi
        moved = Report(birth, later, {"bazi": calculate_bazi(birth, later.replace(tzinfo=None))},
                       {"western": "移動後算不出"})
        chat = Chat(birth, "codex", None)
        first = self.ask(chat, "事業如何？", report=first_report).call_args.args[1]
        self.assertIn("西洋算不出", first)
        self.assertIn("八字", first)
        second = self.ask(chat, "那時呢？", report=moved).call_args.args[1]
        self.assertIn("查詢時間 2027-12-19 12:00", second)
        self.assertIn("移動後算不出", second)

    def test_a_plain_follow_up_builds_no_brief(self):
        chat = Chat(self.report.birth, "codex", None)
        self.ask(chat, "事業如何？")
        with patch("app_ui.ai_ask.build_brief") as build:
            self.ask(chat, "那明年呢？")
        build.assert_not_called()

    def test_a_new_direction_sends_its_brief_once(self):
        chat = Chat(self.report.birth, "codex", None)
        self.ask(chat, "事業如何？")
        run = self.ask(chat, "感情呢？", topic="感情")
        self.assertIn("補充「感情」方向", run.call_args.args[1])
        run = self.ask(chat, "還有呢？", topic="感情")
        self.assertEqual(run.call_args.args[1], "追問：還有呢？")

    def test_an_answer_without_an_id_does_not_count_as_a_conversation(self):
        chat = Chat(self.report.birth, "gemini-neon", None)
        self.ask(chat, "事業如何？", result=ai_ask.Result(True, "完整的回答內容在這裡"))
        run = self.ask(chat, "那明年呢？")
        self.assertIn("命盤摘要", run.call_args.args[1], "no id: the brief is sent again, never a bare follow-up")

    def test_a_failed_first_question_sends_the_brief_again(self):
        chat = Chat(self.report.birth, "claude-opus", None)
        self.ask(chat, "事業如何？", result=ai_ask.Result(False, "這次沒有回答"))
        run = self.ask(chat, "事業如何？")
        self.assertIn("命盤摘要", run.call_args.args[1])

    def test_a_brief_sent_before_the_conversation_had_an_id_is_sent_again(self):
        from datetime import datetime

        from destiny_calculator import calculate_bazi
        birth = self.report.birth
        later = birth.resolve_query_time(datetime(2027, 6, 1, 12))
        moved = Report(birth, later, {"bazi": calculate_bazi(birth, datetime(2027, 6, 1, 12))}, {})
        chat = Chat(self.report.birth, "claude-sonnet", None)
        self.ask(chat, "事業如何？", result=ai_ask.Result(True, "完整的回答內容在這裡"))  # answered, but no id
        self.ask(chat, "那明年呢？", report=moved)  # still not started: full brief for 2027-06, gets s-1
        back = self.ask(chat, "回到今年呢？")
        self.assertIn("補充", back.call_args.args[1], "s-1 never got this query time's brief")
        self.assertEqual(back.call_args.kwargs["session"], "s-1")

    def test_a_failed_follow_up_keeps_the_conversation_and_a_new_id_is_used_next(self):
        chat = Chat(self.report.birth, "codex", None)
        self.ask(chat, "事業如何？")
        self.ask(chat, "那明年呢？", result=ai_ask.Result(False, "這次沒有回答，請稍後再送一次"))
        self.assertEqual(chat.session, "s-1", "a failure keeps the conversation for a retry")
        retry = self.ask(chat, "那明年呢？", result=ai_ask.Result(True, "完整的回答內容在這裡", session="s-2"))
        self.assertEqual(retry.call_args.kwargs["session"], "s-1")
        self.assertEqual(retry.call_args.args[1], "追問：那明年呢？", "no brief resent after a failed follow-up")
        after = self.ask(chat, "再來呢？", result=ai_ask.Result(True, "完整的回答內容在這裡", session="s-2"))
        self.assertEqual(after.call_args.kwargs["session"], "s-2", "the CLI's newest id is the one continued")
        self.assertEqual(after.call_args.args[1], "追問：再來呢？", "a new id is the same conversation: no brief resent")

    def test_local_history_is_trimmed_and_a_dropped_brief_is_sent_again(self):
        chat = Chat(self.report.birth, "ollama", "qwen3.5:4b")
        first = self.ask(chat, "事業如何？", result=ai_ask.Result(True, "一" * 40))
        second = self.ask(chat, "感情呢？", topic="感情", result=ai_ask.Result(True, "二" * 40))
        brief_turn = len(second.call_args.args[1]) + 40
        # Room for the 感情 brief turn and one short turn (7 + 40 characters) beside it.
        with patch("app_ui.ai_ask.LOCAL_HISTORY_CHARS", brief_turn + 50):
            third = self.ask(chat, "還有呢？", topic="感情", result=ai_ask.Result(True, "三" * 40))
            fourth = self.ask(chat, "再來呢？", topic="感情", result=ai_ask.Result(True, "四" * 40))
            fifth = self.ask(chat, "最後呢？", topic="感情")
        self.assertEqual(third.call_args.args[1], "追問：還有呢？")
        self.assertEqual(fourth.call_args.args[1], "追問：再來呢？", "the 感情 brief is still in the history")
        self.assertIn("補充「感情」方向", fifth.call_args.args[1], "its turn fell out, so the brief goes again")
        self.assertEqual(fifth.call_args.kwargs["history"], (
            (first.call_args.args[1], "一" * 40),  # the first question, with the chart, always stays
            ("追問：還有呢？", "三" * 40),
            ("追問：再來呢？", "四" * 40),
        ))

    def test_local_model_gets_the_earlier_turns(self):
        chat = Chat(self.report.birth, "ollama", "qwen3.5:4b")
        first = self.ask(chat, "事業如何？", result=ai_ask.Result(True, "第一個完整回答"))
        run = self.ask(chat, "那明年呢？", result=ai_ask.Result(True, "第二個完整回答"))
        history = run.call_args.kwargs["history"]
        self.assertEqual(history, ((first.call_args.args[1], "第一個完整回答"),))
        self.assertEqual(run.call_args.args[1], "追問：那明年呢？")


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class OllamaTests(unittest.TestCase):
    def test_host_without_scheme_is_accepted(self):
        with patch.dict(os.environ, {"OLLAMA_HOST": "10.0.0.5:11434"}):
            self.assertEqual(ai_ask.ollama_host(), "http://10.0.0.5:11434")
        with patch.dict(os.environ, {"OLLAMA_HOST": ""}):
            self.assertEqual(ai_ask.ollama_host(), "http://127.0.0.1:11434")

    def test_host_without_a_port_uses_the_ollama_default(self):
        cases = (
            ("0.0.0.0", "http://0.0.0.0:11434"),
            ("192.168.1.5", "http://192.168.1.5:11434"),
            ("myserver", "http://myserver:11434"),
            ("myserver/", "http://myserver:11434"),
            (":11434", "http://127.0.0.1:11434"),
            ("::1", "http://[::1]:11434"),
            ("[::1]", "http://[::1]:11434"),
        )
        for value, expected in cases:
            with self.subTest(value), patch.dict(os.environ, {"OLLAMA_HOST": value}):
                self.assertEqual(ai_ask.ollama_host(), expected)

    def test_explicit_port_or_scheme_is_kept(self):
        cases = (
            ("10.0.0.5:8080", "http://10.0.0.5:8080"),
            ("[::1]:5000", "http://[::1]:5000"),
            ("h:5/api", "http://h:5/api"),
            ("http://h", "http://h"),
            ("https://h/", "https://h"),
            ("http://h:1/", "http://h:1"),
        )
        for value, expected in cases:
            with self.subTest(value), patch.dict(os.environ, {"OLLAMA_HOST": value}):
                self.assertEqual(ai_ask.ollama_host(), expected)

    def test_model_list_asks_the_default_port(self):
        with (patch.dict(os.environ, {"OLLAMA_HOST": "192.168.1.5"}),
              patch.object(ai_ask.urllib.request, "urlopen", return_value=io.BytesIO(b'{"models": []}')) as urlopen):
            self.assertEqual(ai_ask.ollama_models(), [])
        self.assertEqual(urlopen.call_args.args[0], "http://192.168.1.5:11434/api/tags")

    def test_malformed_port_is_reported_instead_of_crashing(self):
        for value in ("192.168.1.5:abc", "http://192.168.1.5:abc"):
            with self.subTest(value), patch.dict(os.environ, {"OLLAMA_HOST": value}):
                self.assertEqual(ai_ask.ollama_models(), [])
                outcome = ai_ask.run_engine("ollama", "問題", model="m")
            self.assertFalse(outcome.ok)
            self.assertIn("連不到這台電腦上的模型", outcome.text)
            self.assertIn("OLLAMA_HOST", outcome.detail)

    def test_spaces_path_and_full_ipv6_addresses_get_the_default_port(self):
        cases = (
            ("  192.168.1.5  ", "http://192.168.1.5:11434"),
            ("myserver/proxy/", "http://myserver:11434/proxy"),
            ("fe80::1234:5678", "http://[fe80::1234:5678]:11434"),
        )
        for value, expected in cases:
            with self.subTest(value), patch.dict(os.environ, {"OLLAMA_HOST": value}):
                self.assertEqual(ai_ask.ollama_host(), expected)

    def test_question_is_sent_to_the_default_port(self):
        reply = io.BytesIO(json.dumps({"message": {"content": "這是完整的回答"}}).encode())
        with (patch.dict(os.environ, {"OLLAMA_HOST": "0.0.0.0"}),
              patch.object(ai_ask.urllib.request, "urlopen", return_value=reply) as urlopen):
            self.assertTrue(ai_ask.run_engine("ollama", "問題", model="m").ok)
        self.assertEqual(urlopen.call_args.args[0].full_url, "http://0.0.0.0:11434/api/chat")

    def test_truncated_reply_is_reported_instead_of_crashing(self):
        with patch.object(ai_ask.urllib.request, "urlopen", side_effect=http.client.IncompleteRead(b"{")):
            self.assertEqual(ai_ask.ollama_models(), [])
            outcome = ai_ask.run_engine("ollama", "問題", model="m")
        self.assertFalse(outcome.ok)
        self.assertIn("連不到這台電腦上的模型", outcome.text)

    def test_doubled_or_trailing_colon_is_reported_instead_of_crashing(self):
        # Rejected while the URL is parsed, so nothing is sent over the network.
        for value in ("192.168.1.5::11434", "myserver:11434:"):
            with self.subTest(value), patch.dict(os.environ, {"OLLAMA_HOST": value}):
                self.assertEqual(ai_ask.ollama_models(), [])
                outcome = ai_ask.run_engine("ollama", "問題", model="m")
                self.assertFalse(outcome.ok)
                self.assertIn("連不到這台電腦上的模型", outcome.text)

    def test_chat_request_sends_the_whole_conversation(self):
        reply = io.BytesIO(json.dumps({"message": {"content": "這是完整的回答"}}).encode())
        with patch.object(ai_ask.urllib.request, "urlopen", return_value=reply) as urlopen:
            outcome = ai_ask.run_engine("ollama", "追問：呢？", history=(("問題", "回答一"),), model="qwen3.5:4b")
        self.assertEqual(outcome, ai_ask.Result(True, "這是完整的回答"))
        body = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(body["model"], "qwen3.5:4b")
        self.assertFalse(body["stream"])
        self.assertEqual(body["options"]["num_ctx"], ai_ask.OLLAMA_NUM_CTX)
        self.assertEqual(body["messages"], [{"role": "user", "content": "問題"},
                                            {"role": "assistant", "content": "回答一"},
                                            {"role": "user", "content": "追問：呢？"}])

    def test_slow_empty_or_broken_local_answers_are_explained(self):
        with patch.object(ai_ask.urllib.request, "urlopen", side_effect=TimeoutError):
            self.assertIn("5 分鐘內沒有回答", ai_ask.run_engine("ollama", "問題", model="m").text)
        cases = (({"message": {"content": " "}}, "空白的回答"), ({"message": {"content": "<x></x>"}}, "回答不完整"),
                 ({"message": {"content": None}}, "空白的回答"), ({"message": None}, "空白的回答"), ([1], "空白的回答"))
        for body, expected in cases:
            with self.subTest(body):
                reply = io.BytesIO(json.dumps(body).encode())
                with patch.object(ai_ask.urllib.request, "urlopen", return_value=reply):
                    outcome = ai_ask.run_engine("ollama", "問題", model="m")
                self.assertFalse(outcome.ok)
                self.assertIn(expected, outcome.text)

    def test_unreachable_server_names_the_setting(self):
        with patch.object(ai_ask.urllib.request, "urlopen", side_effect=urllib.error.URLError("refused")):
            outcome = ai_ask.run_engine("ollama", "問題", model="m")
        self.assertFalse(outcome.ok)
        self.assertNotIn("OLLAMA_HOST", outcome.text)
        self.assertIn("可能沒有開啟", outcome.text)
        self.assertNotIn("Ollama", outcome.text)
        self.assertIn("OLLAMA_HOST", outcome.detail)

    def test_an_error_reply_from_a_running_server_does_not_say_it_is_off(self):
        error = urllib.error.HTTPError("http://x/api/chat", 404, "Not Found", {}, io.BytesIO(b'{"error":"model not found"}'))
        with patch.object(ai_ask.urllib.request, "urlopen", side_effect=error):
            outcome = ai_ask.run_engine("ollama", "問題", model="m")
        self.assertFalse(outcome.ok)
        self.assertNotIn("可能沒有開啟", outcome.text)
        self.assertIn("請換一個模型再試", outcome.text)
        self.assertIn("model not found", outcome.detail)

    def test_ollama_never_sets_signed_out(self):
        auth_error = urllib.error.HTTPError(
            "http://x/api/chat", 401, "Unauthorized", {},
            io.BytesIO(b"Failed to authenticate: API Error: 401 Please sign in again"),
        )
        self.addCleanup(auth_error.close)
        for side_effect in (auth_error, urllib.error.URLError("refused"), TimeoutError):
            with self.subTest(error=type(side_effect).__name__), patch.object(
                ai_ask.urllib.request, "urlopen", side_effect=side_effect
            ):
                outcome = ai_ask.run_engine("ollama", "問題", model="m")
            self.assertFalse(outcome.ok)
            self.assertFalse(outcome.signed_out)
        reply = io.BytesIO(json.dumps({"message": {"content": "這是完整的回答"}}).encode())
        with patch.object(ai_ask.urllib.request, "urlopen", return_value=reply):
            self.assertFalse(ai_ask.run_engine("ollama", "問題", model="m").signed_out)

    def test_model_list_leaves_out_embedding_models(self):
        tags = {"models": [
            {"name": "qwen3.5:4b", "details": {"family": "qwen35"}},
            {"name": "bge-m3:latest", "details": {"family": "bert"}},
            {"name": "nomic-embed-text", "details": {}},
            {"name": "gpt-oss:120b-cloud", "details": {"family": "gptoss"}},
        ]}
        with patch.object(ai_ask.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(tags).encode())):
            self.assertEqual(ai_ask.ollama_models(), ["qwen3.5:4b"])
        with patch.object(ai_ask.urllib.request, "urlopen", side_effect=OSError):
            self.assertEqual(ai_ask.ollama_models(), [])

    def test_odd_model_lists_mean_no_local_models_never_a_crash(self):
        odd = ([], {"models": None}, {"models": [{"details": {}}, "x", {"name": None}]},
               {"models": [{"name": "qwen3.5:4b", "details": {"family": None, "families": "bert"}}]},
               {"models": [{"name": "qwen3.5:4b", "details": []}]})
        for body in odd:
            with self.subTest(body), patch.object(ai_ask.urllib.request, "urlopen",
                                                  return_value=io.BytesIO(json.dumps(body).encode())):
                models = ai_ask.ollama_models()
            self.assertIsInstance(models, list)
            self.assertTrue(set(models) <= {"qwen3.5:4b"})


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class LoginTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        files = {"claude": self.home / "claude.json", "codex": self.home / "codex.json"}
        for patcher in (patch.dict(ai_ask.CREDENTIAL_FILES, files),
                        patch.object(ai_ask.shutil, "which", return_value="/usr/bin/x"),
                        # Never ask the real agy: the result would depend on this machine's sign-in.
                        patch.object(ai_ask, "_agy_signed_in", return_value=False),
                        patch.dict(os.environ, {
                            "CLAUDE_CODE_OAUTH_TOKEN": "",
                            "CLAUDE_CONFIG_DIR": "",
                            "CODEX_HOME": "",
                        })):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.files = files

    def test_only_subscription_sign_ins_count(self):
        none = {"claude": False, "codex": False, "agy": False}
        self.assertEqual(ai_ask.login_status(), none)
        self.files["codex"].write_text(json.dumps({"auth_mode": "apikey", "OPENAI_API_KEY": "k"}))
        self.files["claude"].write_text("not json")
        self.assertEqual(ai_ask.login_status(), none)
        self.files["codex"].write_text(json.dumps({"auth_mode": "chatgpt"}))
        self.files["claude"].write_text(json.dumps({"claudeAiOauth": {}}))
        self.assertEqual(ai_ask.login_status(), {"claude": True, "codex": True, "agy": False})

    def fake_login(self, script):
        command = (sys.executable, "-c", script)
        with patch.dict(ai_ask.LOGIN_COMMANDS, {"claude": command}):
            login = ai_ask.start_login("claude")
        self.addCleanup(ai_ask.stop_login, login)
        return login

    def test_sign_in_shows_its_address_and_takes_a_pasted_code(self):
        login = self.fake_login("import time; time.sleep(0.3); print('visit https://example.test/x', flush=True);"
                                "code = input(); print('got ' + code, flush=True)")
        self.assertIn("https://example.test/x", ai_ask.wait_for_url(login, seconds=5))
        ai_ask.send_code(login, " abc \n")
        login.process.wait(timeout=5)
        self.assertIn("got abc", ai_ask.login_output(login))

    def test_stop_ends_the_process_and_removes_its_file(self):
        login = self.fake_login("import time; time.sleep(60)")
        ai_ask.stop_login(login)
        self.assertIsNotNone(login.process.poll())
        self.assertFalse(login.log.exists())

    def test_sign_in_that_cannot_start_leaves_no_file(self):
        before = set(Path(tempfile.gettempdir()).glob("destiny-login-claude-*"))
        with patch.dict(ai_ask.LOGIN_COMMANDS, {"claude": ("/nonexistent/claude-cli",)}), self.assertRaises(OSError):
            ai_ask.start_login("claude")
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("destiny-login-claude-*")), before)

    def test_code_for_an_ended_sign_in_is_refused_and_stop_still_works(self):
        login = self.fake_login("import sys; sys.stdin.close()")
        login.process.wait(timeout=5)
        self.assertFalse(ai_ask.send_code(login, "abc"))
        # A pipe that broke mid-write must not stop 清除 from finishing.
        login.process.stdin.write("x" * 70000)
        ai_ask.stop_login(login)
        self.assertFalse(login.log.exists())

    def test_gemini_sign_in_takes_a_pasted_code(self):
        with patch.object(ai_ask.subprocess, "Popen") as popen:
            login = ai_ask.start_login("agy")
        self.addCleanup(login.log.unlink, missing_ok=True)
        self.assertEqual(popen.call_args.args[0], ("agy", "login", "--no-browser"))
        self.assertEqual(popen.call_args.kwargs["stdin"], subprocess.PIPE)

    def test_sign_in_does_not_get_pay_per_use_settings(self):
        with patch.object(ai_ask.subprocess, "Popen") as popen, patch.dict(os.environ, {"CODEX_API_KEY": "x"}):
            login = ai_ask.start_login("codex")
        self.addCleanup(login.log.unlink, missing_ok=True)
        self.assertEqual(popen.call_args.args[0], ("codex", "login", "--device-auth"))
        self.assertNotIn("CODEX_API_KEY", popen.call_args.kwargs["env"])

    def test_claude_sign_in_does_not_get_another_provider(self):
        env_vars = {"CLAUDE_CODE_USE_FOUNDRY": "1", "ANTHROPIC_PROFILE": "work"}
        with patch.object(ai_ask.subprocess, "Popen") as popen, patch.dict(os.environ, env_vars):
            login = ai_ask.start_login("claude")
        self.addCleanup(login.log.unlink, missing_ok=True)
        self.assertEqual(popen.call_args.args[0], ("claude", "auth", "login", "--claudeai"))
        env = popen.call_args.kwargs["env"]
        self.assertNotIn("CLAUDE_CODE_USE_FOUNDRY", env)
        self.assertNotIn("ANTHROPIC_PROFILE", env)


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class MovedSignInFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.defaults = {
            "claude": self.tmp / "home" / ".claude" / ".credentials.json",
            "codex": self.tmp / "home" / ".codex" / "auth.json",
        }
        for path in self.defaults.values():
            path.parent.mkdir(parents=True, exist_ok=True)
        for patcher in (
            patch.dict(ai_ask.CREDENTIAL_FILES, self.defaults),
            patch.object(ai_ask.shutil, "which", return_value="/usr/bin/x"),
            patch.object(ai_ask, "_agy_signed_in", return_value=False),
            patch.dict(os.environ, {
                "CLAUDE_CODE_OAUTH_TOKEN": "",
                "CLAUDE_CONFIG_DIR": "",
                "CODEX_HOME": "",
            }),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_sign_in_is_read_from_the_folder_the_cli_uses(self):
        work_claude = self.tmp / "work-claude"
        work_codex = self.tmp / "work-codex"
        work_claude.mkdir()
        work_codex.mkdir()
        (work_claude / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {}}))
        (work_codex / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt"}))
        env = {"CLAUDE_CONFIG_DIR": str(work_claude), "CODEX_HOME": str(work_codex)}
        with patch.dict(os.environ, env):
            self.assertEqual(ai_ask.login_status(), {"claude": True, "codex": True, "agy": False})
            child = ai_ask.child_env()
            self.assertEqual(child["CLAUDE_CONFIG_DIR"], str(work_claude))
            self.assertEqual(child["CODEX_HOME"], str(work_codex))

    def test_an_old_sign_in_in_the_default_folder_does_not_count_after_a_move(self):
        self.defaults["claude"].write_text(json.dumps({"claudeAiOauth": {}}))
        self.defaults["codex"].write_text(json.dumps({"auth_mode": "chatgpt"}))
        empty_claude = self.tmp / "empty-claude"
        empty_codex = self.tmp / "empty-codex"
        empty_claude.mkdir()
        empty_codex.mkdir()
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(empty_claude), "CODEX_HOME": str(empty_codex)}):
            self.assertEqual(ai_ask.login_status(), {"claude": False, "codex": False, "agy": False})

    def test_an_empty_folder_setting_means_the_default_folder(self):
        self.defaults["claude"].write_text(json.dumps({"claudeAiOauth": {}}))
        self.defaults["codex"].write_text(json.dumps({"auth_mode": "chatgpt"}))
        self.assertEqual(ai_ask.login_status(), {"claude": True, "codex": True, "agy": False})

    def test_an_api_key_sign_in_in_a_moved_folder_does_not_count(self):
        work_codex = self.tmp / "work-codex"
        work_codex.mkdir()
        (work_codex / "auth.json").write_text(json.dumps({"auth_mode": "apikey"}))
        with patch.dict(os.environ, {"CODEX_HOME": str(work_codex)}):
            self.assertFalse(ai_ask.login_status()["codex"])

    def test_moving_one_tool_leaves_the_other_on_its_default_folder(self):
        self.defaults["claude"].write_text(json.dumps({"claudeAiOauth": {}}))
        self.defaults["codex"].write_text(json.dumps({"auth_mode": "chatgpt"}))
        for variable, moved, kept in (("CLAUDE_CONFIG_DIR", "claude", "codex"), ("CODEX_HOME", "codex", "claude")):
            with self.subTest(variable), patch.dict(os.environ, {variable: str(self.tmp / "not-made-yet")}):
                status = ai_ask.login_status()
                self.assertFalse(status[moved], "a missing folder must not fall back to the default")
                self.assertTrue(status[kept])

    def test_a_damaged_sign_in_file_in_a_moved_folder_means_not_signed_in(self):
        (self.tmp / ".credentials.json").write_text("not json")
        (self.tmp / "auth.json").write_text("[]")
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp), "CODEX_HOME": str(self.tmp)}):
            self.assertEqual(ai_ask.login_status(), {"claude": False, "codex": False, "agy": False})

    def test_claude_token_still_counts_when_the_moved_folder_is_empty(self):
        env = {"CLAUDE_CODE_OAUTH_TOKEN": "t", "CLAUDE_CONFIG_DIR": str(self.tmp / "empty")}
        with patch.dict(os.environ, env):
            self.assertTrue(ai_ask.login_status()["claude"])

    def test_signing_in_from_the_page_counts_once_the_cli_has_saved_it(self):
        # A fake CLI that saves its sign-in where its folder variable says, as the real ones do.
        cases = (("claude", "CLAUDE_CONFIG_DIR", ".credentials.json", {"claudeAiOauth": {}}),
                 ("codex", "CODEX_HOME", "auth.json", {"auth_mode": "chatgpt"}))
        for tool, variable, name, saved in cases:
            folder = self.tmp / f"work-{tool}"
            folder.mkdir()
            script = (f"import os, pathlib; pathlib.Path(os.environ[{variable!r}], {name!r})"
                      f".write_text({json.dumps(saved)!r})")
            with (self.subTest(tool), patch.dict(os.environ, {variable: str(folder)}),
                  patch.dict(ai_ask.LOGIN_COMMANDS, {tool: (sys.executable, "-c", script)})):
                self.assertFalse(ai_ask.login_status()[tool])
                login = ai_ask.start_login(tool)
                self.addCleanup(ai_ask.stop_login, login)
                self.assertEqual(login.process.wait(timeout=10), 0, ai_ask.login_output(login))
                self.assertTrue(ai_ask.login_status()[tool])


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class GeminiSignInTests(unittest.TestCase):
    """The real _agy_signed_in, with a fake agy."""

    def test_gemini_sign_in_is_asked_of_agy_without_api_keys(self):
        with (patch.object(ai_ask.subprocess, "run", return_value=_done(rc=0, out="Signed in")) as run,
              patch.dict(os.environ, {"GEMINI_API_KEY": "x"})):
            self.assertTrue(ai_ask._agy_signed_in())
        self.assertEqual(run.call_args.args[0], ["agy", "login", "--status"])
        self.assertNotIn("GEMINI_API_KEY", run.call_args.kwargs["env"])
        for outcome in (_done(rc=1), subprocess.TimeoutExpired(["agy"], 1), FileNotFoundError("agy")):
            with self.subTest(outcome=outcome), patch.object(
                    ai_ask.subprocess, "run", **({"return_value": outcome} if isinstance(outcome, subprocess.CompletedProcess)
                                                 else {"side_effect": outcome})):
                self.assertFalse(ai_ask._agy_signed_in())

    def test_claude_token_in_the_environment_counts(self):
        with (patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "t"}),
              patch.object(ai_ask.shutil, "which", return_value="/usr/bin/x"),
              patch.object(ai_ask, "_agy_signed_in", return_value=False)):  # never the real CLIs
            self.assertTrue(ai_ask.login_status()["claude"])


class NoSecretsInRepoTests(unittest.TestCase):
    # Built from pieces so this file does not match its own patterns.
    PATTERNS = tuple(re.compile(p) for p in (
        "sk" + r"-ant-[A-Za-z0-9_-]{20,}",
        "sk" + r"-[A-Za-z0-9]{32,}",
        "xa" + r"i-[A-Za-z0-9]{32,}",
        r"\"access" + r"_token\"\s*:\s*\"[^\"]{20,}",
    ))

    def test_tracked_files_hold_no_tokens(self):
        try:
            files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout")
        for name in filter(None, files.decode().split("\0")):
            path = ROOT / name
            if not path.is_file() or path.stat().st_size > 2_000_000:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in self.PATTERNS:
                with self.subTest(file=name, pattern=pattern.pattern):
                    self.assertIsNone(pattern.search(text))


if __name__ == "__main__":
    unittest.main()
