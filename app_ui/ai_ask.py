"""「AI 問答」分頁：把精簡命盤和使用者的問題交給使用者自己登入的 AI 工具，可以一直追問。

The screen is written for people who know neither git nor AI tools: plain labels, sign-in
by button, and raw tool output only inside a 「技術細節」 expander. The tools themselves
are called from app_ui.ai_engines.
"""

from __future__ import annotations

import re
import shutil
import time
from dataclasses import dataclass, field

import streamlit as st

from app_ui.ai_engines import (
    ACCOUNTS,
    ENGINES,
    LOGIN_COMMANDS,
    PASTE_CODE_TOOLS,
    Engine,
    Result,
    compose_follow_up,
    compose_prompt,
    login_output,
    login_status,
    ollama_models,
    run_engine,
    send_code,
    start_login,
    stop_login,
    wait_for_url,
)
from app_ui.report import Report
from destiny_calculator.ai_brief import DEFAULT_TOPIC, TOPICS, build_brief

ANSWER_NOTE = "以下為 AI 的意見，不是命盤計算結果。"
# How much earlier conversation the local model is sent, besides the first question (always
# sent, it holds the chart). ponytail: characters stand in for tokens (num_ctx 32768) and a
# new question can add a 16,000-character brief; count tokens if answers lose the chart.
LOCAL_HISTORY_CHARS = 24_000


@dataclass(frozen=True)
class Turn:
    question: str  # the user's own words, as shown
    prompt: str  # what was sent
    result: Result
    brief: tuple[str, object] | None = None  # (direction, query time) of the brief it carried


@dataclass
class Chat:
    """One conversation, tied to the birth data and the AI and model it started with.

    Moving the timeline or changing the direction keeps the conversation: the next question
    carries the brief for the new query time or direction, so the AI never answers from data
    it was not given.
    """

    birth: object
    engine: str
    model: str | None
    turns: list[Turn] = field(default_factory=list)
    session: str = ""  # the CLI's conversation id once a question was answered

    @property
    def local(self) -> bool:
        return ENGINES[self.engine].tool == "ollama"

    def started(self) -> bool:
        """A CLI conversation exists once it has an id; the local model keeps none, so any answer counts."""
        return any(t.result.ok for t in self.turns) if self.local else bool(self.session)

    def history(self) -> tuple[tuple[str, str], ...]:
        """Earlier (prompt, answer) pairs that worked, for the local model, which keeps no session."""
        return tuple((t.prompt, t.result.text) for t in self._remembered()) if self.local else ()

    def briefs(self) -> set[tuple[str, object]]:
        """The briefs the AI still has: a CLI those answered inside the conversation (an answer without an id
        belongs to none; a new id on resume is the same conversation, as a lost one needs a new Chat), the local
        model only what is resent."""
        return {t.brief for t in self._remembered() if t.brief and (self.local or t.result.session)}

    def _remembered(self) -> list[Turn]:
        answered = [t for t in self.turns if t.result.ok]
        if not self.local or not answered:
            return answered
        first, kept, room = answered[0], [], LOCAL_HISTORY_CHARS
        for turn in reversed(answered[1:]):
            room -= len(turn.prompt) + len(turn.result.text)
            if room < 0:
                break
            kept.append(turn)
        return [first, *reversed(kept)]


def _brief(report: Report, topic: str) -> str:
    return build_brief(report.birth, report.query, report.charts, report.errors, topic)


def ask(chat: Chat, report: Report, topic: str, question: str) -> Result:
    """Send one question in `chat`: the first carries the brief, later ones continue the conversation."""
    seen, brief = (topic, report.query), None
    if not chat.started():
        prompt, brief = compose_prompt(_brief(report, topic), question), seen
    elif seen in chat.briefs():
        prompt = compose_follow_up(question)
    else:
        prompt = compose_follow_up(question, f"「{topic}」方向、查詢時間 {report.query:%Y-%m-%d %H:%M}",
                                   _brief(report, topic))
        brief = seen
    result = run_engine(chat.engine, prompt, session=chat.session, history=chat.history(), model=chat.model)
    if result.ok:
        chat.session = result.session or chat.session
    chat.turns.append(Turn(question, prompt, result, brief))
    return result


def cleanup() -> None:
    """Stop sign-ins still running in this session and remove their scratch files."""
    for login in st.session_state.pop("ai_logins", {}).values():
        stop_login(login)


# ---- Streamlit ----

def _refresh_status() -> None:
    st.session_state["ai_status"] = login_status()
    st.session_state["ai_ollama_models"] = ollama_models()


def _set_rejected(tool: str, rejected: bool) -> None:
    """Remember a sign-in the CLI turned down: its file is still there, so login_status() can't tell."""
    known = st.session_state.get("ai_rejected", frozenset())
    st.session_state["ai_rejected"] = known | {tool} if rejected else known - {tool}


def _note_sign_in(tool: str, result: Result) -> None:
    if result.signed_out or result.ok:  # any other failure says nothing about the sign-in
        _set_rejected(tool, result.signed_out)


def _begin_login(tool: str) -> None:
    logins = st.session_state.setdefault("ai_logins", {})
    if tool in logins:
        stop_login(logins.pop(tool))
    st.session_state.pop(f"ai_login_error_{tool}", None)
    try:
        logins[tool] = login = start_login(tool)
    except OSError as error:
        st.session_state[f"ai_login_error_{tool}"] = f"{LOGIN_COMMANDS[tool][0]}：{error}"
        return
    wait_for_url(login)


def _send_code(tool: str) -> None:
    login = st.session_state.get("ai_logins", {}).get(tool)
    code = st.session_state.get(f"ai_code_{tool}", "")
    if login and code.strip() and send_code(login, code):
        time.sleep(1)
    _refresh_status()


def _render_login_row(tool: str, signed_in: bool) -> None:
    account = ACCOUNTS[tool]
    logins = st.session_state.setdefault("ai_logins", {})
    # A rejected sign-in goes on to the button: the branch below would stop a new sign-in under way.
    if signed_in and tool not in st.session_state.get("ai_rejected", ()):
        st.write(f"✓ {account}：已登入")
        if tool in logins:
            stop_login(logins.pop(tool))
        return
    finished = logins.get(tool)
    if finished is not None and finished.process.poll() == 0:  # done in the browser: check again, not "failed"
        stop_login(logins.pop(tool))
        _set_rejected(tool, False)
        _refresh_status()
        st.rerun()
    if shutil.which(tool) is None:
        st.write(f"{account}：這台電腦還沒有安裝需要的程式，請管理這台電腦的人協助安裝。")
        return
    st.write(f"{account}：{'登入已失效，請重新登入' if signed_in else '還沒登入'}")
    if error := st.session_state.get(f"ai_login_error_{tool}"):
        st.error("登入沒辦法開始，請管理這台電腦的人協助。")
        with st.expander("技術細節"):
            st.code(error, language=None)
    login = logins.get(tool)
    running = login is not None and login.process.poll() is None
    if not running:
        st.button(f"登入 {account}", key=f"ai_login_{tool}", on_click=_begin_login, args=(tool,))
    if login is None:
        return
    st.caption("請在瀏覽器打開下面的網址，照畫面完成登入；畫面上有代碼的話，照指示輸入。完成後按「重新檢查」。"
               if running else "這次登入沒有完成，請再按一次登入。")
    st.code(login_output(login) or "準備中…", language=None)
    if running and tool in PASTE_CODE_TOOLS:
        st.text_input("瀏覽器要求貼回的代碼（沒有要求就不用填）", key=f"ai_code_{tool}")
        st.button("送出代碼", key=f"ai_send_code_{tool}", on_click=_send_code, args=(tool,))


def _render_logins(status: dict[str, bool]) -> None:
    for tool in ACCOUNTS:
        _render_login_row(tool, status.get(tool, False))
    if st.session_state.get("ai_ollama_models"):
        st.write("✓ 這台電腦上的模型：可以使用")
    else:
        st.write("這台電腦上的模型：目前沒有偵測到。不影響其他選項；需要的話請管理這台電腦的人協助開啟。")
    st.button("重新檢查", key="ai_recheck", on_click=_refresh_status)


def _available(status: dict[str, bool]) -> list[str]:
    keys = [k for k, e in ENGINES.items() if e.tool != "ollama" and status.get(e.tool)]
    return keys + (["ollama"] if st.session_state.get("ai_ollama_models") else [])


def _privacy_line(engine: Engine) -> str:
    if engine.tool == "ollama":
        return "按下送出後，命盤摘要只送到這台電腦上的模型（或管理者指定的那台電腦），不經過網路上的 AI 服務。"
    line = (f"按下送出後，命盤摘要（不含出生地的經緯度）和你的問題會送到 {engine.service}。"
            "這段對話也會存在這台電腦上，讓你可以接著追問。")
    if engine.tool == "agy":  # agy can't skip the user's own setup; see app_ui.ai_engines
        line += "Gemini 會照這台電腦上 Gemini 程式原有的設定執行，包括你自己加的外掛和記憶工具，它們也看得到這段對話。"
    return line


def _current_chat(report: Report, key: str, model: str | None) -> Chat:
    """The open conversation, or a new one when the person, the AI or the model changed."""
    chat = st.session_state.get("ai_chat")
    if chat is None or (chat.birth, chat.engine, chat.model) != (report.birth, key, model):
        chat = st.session_state["ai_chat"] = Chat(report.birth, key, model)
    return chat


def _drop_stale_chat(report: Report) -> None:
    chat = st.session_state.get("ai_chat")
    if chat is not None and chat.birth != report.birth:
        del st.session_state["ai_chat"]  # it was about another person


def _restart() -> None:
    st.session_state.pop("ai_chat", None)


def render(report: Report, *, opened: bool) -> None:
    """The 「AI 問答」tab.

    Nothing runs until the tab is opened for the first time, so the result page never waits
    on the sign-in checks. After that the tab is drawn on every run, even while another tab
    is open, so the choices and the conversation survive switching tabs.
    """
    _drop_stale_chat(report)
    if "ai_status" not in st.session_state:
        if not opened:
            return
        _refresh_status()
    status = st.session_state["ai_status"]
    st.session_state.setdefault("ai_topic_choice", DEFAULT_TOPIC)
    st.caption("排盤結果本身不含解讀。這裡可以請 AI 根據你的命盤回答問題，也可以一直追問；回答只是 AI 的意見。")
    choices = _available(status)
    rejected = any(status.get(tool) for tool in st.session_state.get("ai_rejected", ()))
    with st.expander("AI 帳號登入", expanded=not choices or rejected):
        _render_logins(status)
    if not choices:
        st.info("目前還沒有可以用的 AI。請先在上面登入一個帳號。")
        return
    key = st.selectbox("要問哪一個 AI", choices, format_func=lambda k: ENGINES[k].label, key="ai_engine")
    st.caption(ENGINES[key].hint)
    model = None
    if key == "ollama":
        model = st.selectbox("用哪一個模型（不確定就用第一個）", st.session_state["ai_ollama_models"],
                             key="ai_ollama_model")
    chat = _current_chat(report, key, model)
    _render_chat(chat)
    topic = st.selectbox("想問的方向", list(TOPICS), key="ai_topic_choice")
    if st.session_state.pop("ai_answered", False):
        st.session_state["ai_own_prompt"] = ""  # cleared only after an answer, before the text box exists
    # A form sends the typed question with the click; outside one, the first click only
    # commits the text box and the user has to press again.
    with st.form("ai_form", border=False):  # not cleared on submit: a failed question stays to send again
        picked = st.radio("建議問題", TOPICS[topic], key="ai_prompt_choice")
        own = st.text_area("或自己輸入問題（有填就用這一題）", max_chars=1000, key="ai_own_prompt")
        st.caption(_privacy_line(ENGINES[key]))
        sent = st.form_submit_button("送出", type="primary")
    if chat.turns:
        st.caption("換一個 AI、模型或出生資料，會從頭開始新的對話。")
        st.button("重新開始", key="ai_restart", on_click=_restart)
    if sent:
        question = (own or "").strip() or picked
        with st.spinner(f"「{ENGINES[key].label}」回答中，可能需要一到兩分鐘…"):
            # The turn is saved inside the spinner: leaving it can raise a rerun when the
            # user clicked something while waiting, and the answer would be lost.
            result = ask(chat, report, topic, question)
            _note_sign_in(ENGINES[key].tool, result)
        st.session_state["ai_answered"] = result.ok
        st.rerun()


# Streamlit's markdown reads "32~41歲…42~51歲" as strikethrough and "$1…$2" as a formula.
# Code (fenced blocks and single-paragraph spans), web addresses, ~~real strikethrough~~
# and marks already escaped are left alone.
_LITERAL_MARKS = re.compile(
    r"^[ \t]*(`{3,})[^`\n]*\n(?:.*?\n)?[ \t]*\1`*[ \t]*$"
    r"|(?<!`)(`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)\2(?!`)"
    r"|https?://[!-~]+"
    r"|(?<![\\~])~(?!~)"
    r"|(?<!\\)\$",
    re.DOTALL | re.MULTILINE,
)


def _literal_marks(text: str) -> str:
    """Escape a single ~ and any $ so ranges and prices are shown as written."""
    return _LITERAL_MARKS.sub(lambda m: "\\" + m[0] if m[0] in ("~", "$") else m[0], text)


def _render_chat(chat: Chat) -> None:
    label = ENGINES[chat.engine].label
    for turn in chat.turns:
        with st.chat_message("user"):
            st.markdown(_literal_marks(turn.question))
        with st.chat_message("assistant"):
            st.caption(f"{label} 的回答")
            if turn.result.ok:
                st.info(ANSWER_NOTE)
                st.markdown(_literal_marks(turn.result.text))
                continue
            st.error(turn.result.text)
            if turn.result.detail:
                with st.expander("技術細節"):
                    st.code(turn.result.detail, language=None)
