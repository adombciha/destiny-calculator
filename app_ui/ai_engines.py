"""AI 問答背後的工具：呼叫使用者自己登入的 Claude、Codex、agy，或本機的 Ollama。

Only subscription sign-ins are used: variables that would switch a CLI to pay-per-use
billing are removed from the child environment, and a sign-in made with an API key does
not count as signed in. Claude runs with no tools and without the user's own settings,
hooks and plugins. Codex runs in a read-only sandbox with hooks off, but still reads
~/.codex/config.toml (or $CODEX_HOME/config.toml when CODEX_HOME is set). agy runs
sandboxed in plan mode: asked to create a file, it only
proposed a plan. agy still loads the user's own setup under ~/.gemini (hooks, MCP servers,
plugins), and there is no per-run switch for that: on 2026-12-20 an empty
ANTIGRAVITY_CONFIG_REL_DIR still listed every MCP server. agy reads no stdin, so the
question is a command-line argument that other programs on this computer can see while
agy runs.

A conversation continues the CLI's own saved session (Claude --resume, codex exec resume,
agy --conversation), so a follow-up sends only the new question and the provider can
reuse its cache. The CLIs keep those sessions under ~/.claude, ~/.codex and ~/.gemini.
When CLAUDE_CONFIG_DIR or CODEX_HOME is set, Claude or Codex uses that folder instead.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

TIMEOUT_SECONDS = 300
STATUS_TIMEOUT_SECONDS = 10
OLLAMA_NUM_CTX = 32768
OLLAMA_DEFAULT_PORT = 11434
LOGIN_URL_WAIT_SECONDS = 8
# An answer with fewer characters than this, once tags are removed, is a broken output
# (seen once from Claude: 「Ꮯ<reasoning_effort>10</reasoning_effort>」), not a reply.
MIN_ANSWER_CHARS = 5
# Claude Code ranks cloud-provider switches, ANTHROPIC_PROFILE and the federation
# variables above the subscription login: https://code.claude.com/docs/en/authentication
PAY_PER_USE_VARIABLES = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "ANTHROPIC_PROFILE", "ANTHROPIC_FEDERATION_RULE_ID",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_MANTLE",
    "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
    "OPENAI_API_KEY", "CODEX_API_KEY",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI",
)
# Claude resumes a session only from the folder it started in, so every call runs here.
WORKDIR = Path.home() / ".cache" / "destiny-calculator-ai"


@dataclass(frozen=True)
class Engine:
    label: str
    hint: str
    tool: str  # CLI name, or "ollama"
    model: str = ""
    service: str = ""


ENGINES: dict[str, Engine] = {
    "claude-sonnet": Engine("Claude（快速）", "Anthropic 的 AI，回答快，適合大部分問題。", "claude",
                            "claude-sonnet-5-5", "Anthropic（你的 Claude 帳號）"),
    "claude-opus": Engine("Claude（深入，較慢）", "Anthropic 最強的 AI，想得比較深，要等比較久。", "claude",
                          "claude-opus-5-5", "Anthropic（你的 Claude 帳號）"),
    # The model is always named: a ChatGPT sign-in rejects some config defaults.
    "codex": Engine("ChatGPT", "OpenAI 的 AI，使用你的 ChatGPT 帳號。", "codex", "gpt-6-luna",
                    "OpenAI（你的 ChatGPT 帳號）"),
    "gemini-helium": Engine("Gemini（快速）", "Google 的 AI，回答快，使用你的 Gemini 帳號。", "agy",
                            "gemini-helium-medium", "Google（你的 Gemini 帳號）"),
    "gemini-neon": Engine("Gemini（深入，較慢）", "Google 的 AI，想得比較深，要等比較久。", "agy",
                          "gemini-4-neon-high", "Google（你的 Gemini 帳號）"),
    "ollama": Engine("這台電腦上的模型", "在你自己的電腦（或管理者指定的電腦）上執行，不經過網路上的 AI 服務，但回答品質比較弱。",
                     "ollama"),
}

ACCOUNTS = {"claude": "Claude 帳號", "codex": "ChatGPT 帳號", "agy": "Gemini 帳號"}
CREDENTIAL_FILES = {
    "claude": Path.home() / ".claude" / ".credentials.json",
    "codex": Path.home() / ".codex" / "auth.json",
}
# Each CLI keeps its sign-in in this folder instead when the variable is set.
CONFIG_DIR_VARIABLES = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME"}
LOGIN_COMMANDS = {
    "claude": ("claude", "auth", "login", "--claudeai"),
    "codex": ("codex", "login", "--device-auth"),
    "agy": ("agy", "login", "--no-browser"),
}
# These print an address, then read the code the browser shows back on stdin (checked with the real CLIs).
PASTE_CODE_TOOLS = frozenset({"claude", "agy"})


@dataclass(frozen=True)
class Result:
    ok: bool
    text: str
    detail: str = ""
    session: str = ""  # the CLI's conversation id, for the next question
    signed_out: bool = False  # the CLI turned down the saved sign-in


def child_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in PAY_PER_USE_VARIABLES}


def ollama_host() -> str:
    """The server address from OLLAMA_HOST, read as Ollama does: a host without a scheme or port uses 11434."""
    raw = os.environ.get("OLLAMA_HOST", "").strip()
    if "://" in raw:  # a full URL keeps its scheme's own default port
        return raw.rstrip("/")
    host, slash, path = raw.partition("/")
    if host.count(":") > 1 and not host.startswith("["):  # bare IPv6
        host = f"[{host}]"
    if not re.search(r":[0-9]+$", host):
        host += f":{OLLAMA_DEFAULT_PORT}"
    if host.startswith(":"):  # only a port, or nothing set
        host = "127.0.0.1" + host
    return f"http://{host}{slash}{path}".rstrip("/")


def compose_prompt(brief: str, question: str) -> str:
    return (
        "你是熟悉八字、紫微斗數與西洋占星的命理顧問。以下是使用者的命盤摘要（JSON），"
        "請只根據這些資料，用繁體中文回答使用者的問題，並說明命盤上的依據。不要使用任何工具。"
        "使用者之後可能會接著追問，請記得前面談過的內容。\n\n"
        f"命盤摘要：\n{brief}\n\n問題：{question.strip()}"
    )


def compose_follow_up(question: str, what: str = "", brief: str = "") -> str:
    """A follow-up sends only the question, plus a brief the conversation has not seen yet (`what` names it)."""
    # Never starts with "/", so agy cannot read it as a slash command.
    if not brief:
        return f"追問：{question.strip()}"
    return f"補充{what}的命盤摘要（JSON）：\n{brief}\n\n追問：{question.strip()}"


# ---- Asking ----

# A missing, expired or revoked sign-in. Claude's messages: https://code.claude.com/docs/en/errors
# "unexpected status 401" is Codex's wording for a rejected request (codex 0.164.0 against a local
# stub, 2026-12-24). A bare 401 is not matched: it can turn up in ids and counts. The \b keeps
# the module name codex_login in a log line from matching.
_NOT_SIGNED_IN = re.compile(r"not (signed|logged) in|\blog ?in|failed to authenticate|oauth (access )?token"
                            r"|API Error: 401|unexpected status 401|sign in again", re.IGNORECASE)
# Another process holds the refresh, or the disk is full: the sign-in was not turned down (same page).
_REFRESH_BLOCKED = re.compile(r"failed to refresh oauth token", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")
# What each CLI prints when a saved conversation is gone (checked 2026-12-20 with an unknown
# id; all three exit 1 and print it to stderr): Claude, Codex, agy.
_SESSION_LOST = re.compile(r"No conversation found|no rollout found|conversation \S+ not found", re.IGNORECASE)


def command(engine: Engine, prompt: str, session: str = "") -> tuple[list[str], str | None]:
    """The argv and the stdin text for one question; a session id continues that conversation."""
    if engine.tool == "claude":
        argv = ["claude", "-p", "--model", engine.model, "--output-format", "json",
                "--tools", "", "--strict-mcp-config", "--setting-sources", ""]
        return argv + (["--resume", session] if session else []), prompt
    if engine.tool == "codex":
        argv = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--disable", "hooks",
                "-m", engine.model, "-c", 'model_reasoning_effort="medium"', "--json"]
        return argv + (["resume", session] if session else []) + ["-"], prompt
    # agy's print mode reads no stdin: the question has to be attached to -p. Plan mode keeps
    # it from acting; --disable-slash-commands would switch plan mode off, so it is not used.
    argv = ["agy", "--sandbox", "--mode", "plan", "--model", engine.model, "--output-format", "json"]
    return argv + (["--conversation", session] if session else []) + [f"-p={prompt}"], None


def parse_output(tool: str, stdout: str) -> tuple[str, str]:
    """(answer, conversation id) from a CLI's JSON output.

    ValueError when the CLI reports a failure; its text is the CLI's own error and may be empty.
    """
    if tool == "codex":
        session, answer, failure = "", "", ""
        for line in stdout.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            if event.get("type") == "thread.started":
                session = _text(event.get("thread_id"))
            # A top-level error can be a reconnect notice with an answer still to come.
            if event.get("type") == "error":
                failure = _text(event.get("message")) or failure
            if event.get("type") == "turn.failed":
                error = event.get("error")
                failure = (_text(error.get("message")) if isinstance(error, dict) else "") or failure
                answer = ""
            item = event.get("item")
            if event.get("type") == "item.completed" and isinstance(item, dict) and item.get("type") == "agent_message":
                answer = _text(item.get("text"))
        if failure and not answer:
            raise ValueError(failure)
        return answer, session
    data = json.loads(stdout)
    if not isinstance(data, dict):
        return "", ""
    if tool == "claude":
        if data.get("is_error"):
            raise ValueError(_text(data.get("result")))
        return _text(data.get("result")), _text(data.get("session_id"))
    if data.get("status") != "SUCCESS":
        raise ValueError(_text(data.get("error")))
    return _text(data.get("response")), _text(data.get("conversation_id"))


def _text(value) -> str:
    """A string field from a CLI's JSON; anything else (null, a number) counts as missing."""
    return value if isinstance(value, str) else ""


def looks_broken(answer: str) -> bool:
    return len(_TAG.sub("", answer).strip()) < MIN_ANSWER_CHARS


def run_engine(key: str, prompt: str, *, session: str = "", history: tuple[tuple[str, str], ...] = (),
               model: str | None = None) -> Result:
    """Ask one question. CLIs continue `session`; the local model gets `history` (earlier question, answer pairs)."""
    engine = ENGINES[key]
    if engine.tool == "ollama":
        return _run_ollama(model or "", prompt, history)
    if shutil.which(engine.tool) is None:
        return Result(False, f"這台電腦還沒有安裝「{engine.label}」需要的程式，請管理這台電腦的人協助安裝。",
                      f"找不到 {engine.tool}")
    argv, stdin = command(engine, prompt, session)
    try:
        WORKDIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        done = subprocess.run(argv, input=stdin, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=TIMEOUT_SECONDS, env=child_env(), cwd=WORKDIR, check=False,
                              stdin=None if stdin is not None else subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return Result(False, f"「{engine.label}」在 {TIMEOUT_SECONDS // 60} 分鐘內沒有回答，請稍後再試，或換一個模型。")
    except OSError as error:
        return Result(False, f"「{engine.label}」沒辦法啟動，請管理這台電腦的人協助。", str(error))
    return _result(engine, done, session)


def _result(engine: Engine, done: subprocess.CompletedProcess, session: str) -> Result:
    """Only a conversation the CLI no longer has asks for a restart; any other failure keeps it for a retry."""
    answer = new_session = reported = ""
    try:
        answer, new_session = parse_output(engine.tool, done.stdout)
    except json.JSONDecodeError:  # plain text: the raw output below says what happened
        pass
    except ValueError as error:
        reported = _tail(str(error))
    answer = answer.strip()
    if done.returncode == 0:
        if answer and not looks_broken(answer):
            return Result(True, answer, session=new_session or session)
        if answer:
            return Result(False, "這次的回答不完整，請再送一次。", f"原始回答：{answer}")
    # Once the CLI has reported its own error, stderr is only log noise: shown, not judged.
    reason = reported or _tail(done.stderr or done.stdout)
    log = _tail(done.stderr) if reported else ""
    detail = "\n".join(part for part in (f"代碼 {done.returncode}", reason, log) if part)
    if _NOT_SIGNED_IN.search(reason) and not _REFRESH_BLOCKED.search(reason):
        return Result(False, f"「{engine.label}」還沒登入，或登入已經失效，請先在「AI 帳號登入」登入。", detail,
                      signed_out=True)
    if session and _SESSION_LOST.search(detail):
        return Result(False, "這段對話接不上了（可能已經過期），請按「重新開始」再問一次。", detail)
    if session:
        return Result(False, f"「{engine.label}」這次沒有回答，請稍後再送一次；一直失敗的話，再按「重新開始」。", detail)
    return Result(False, f"「{engine.label}」這次沒有回答，請稍後再試，或換一個模型。", detail)


def _tail(text: str, lines: int = 6) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


def _run_ollama(model: str, prompt: str, history: tuple[tuple[str, str], ...]) -> Result:
    if not model:
        return Result(False, "請先選擇要用哪一個模型。")
    messages = [m for question, answer in history
                for m in ({"role": "user", "content": question}, {"role": "assistant", "content": answer})]
    body = json.dumps({"model": model, "stream": False, "think": False, "options": {"num_ctx": OLLAMA_NUM_CTX},
                       "messages": [*messages, {"role": "user", "content": prompt}]}).encode()
    try:
        request = urllib.request.Request(f"{ollama_host()}/api/chat", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            data = json.load(response)
        message = data.get("message") if isinstance(data, dict) else None
        answer = _text(message.get("content") if isinstance(message, dict) else None).strip()
    except TimeoutError:
        return Result(False, f"這台電腦上的模型在 {TIMEOUT_SECONDS // 60} 分鐘內沒有回答，請稍後再試，或換一個模型。")
    except urllib.error.HTTPError as error:  # the server runs but refused, e.g. a deleted model or no memory
        return Result(False, "這台電腦上的模型這次沒有回答，請換一個模型再試。",
                      f"HTTP {error.code}：{_tail(error.read().decode('utf-8', 'replace'))}")
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
        return Result(False, "連不到這台電腦上的模型（可能沒有開啟）。請改用其他選項，或請管理這台電腦的人協助。",
                      f"OLLAMA_HOST={ollama_host()}：{error}")
    if not answer:
        return Result(False, "這台電腦上的模型回傳了空白的回答，請換一個模型再試。")
    if looks_broken(answer):
        return Result(False, "這次的回答不完整，請再送一次。", f"原始回答：{answer}")
    return Result(True, answer)


def ollama_models(timeout: float = 3) -> list[str]:
    """Local chat models; embedding-only and cloud-forwarded models are left out."""
    try:
        with urllib.request.urlopen(f"{ollama_host()}/api/tags", timeout=timeout) as response:
            data = json.load(response)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        return []
    models = data.get("models") if isinstance(data, dict) else None
    if not isinstance(models, list):
        return []
    named = [m for m in models if isinstance(m, dict) and isinstance(m.get("name"), str)]
    return sorted(m["name"] for m in named if not _is_embedding(m) and "cloud" not in m["name"])


def _is_embedding(model: dict) -> bool:
    details = model.get("details")
    details = details if isinstance(details, dict) else {}
    listed = details.get("families")
    families = [details.get("family"), *(listed if isinstance(listed, list) else [])]
    return (any(isinstance(f, str) and "bert" in f for f in families)
            or "embed" in model["name"] or model["name"].startswith("bge"))


# ---- Sign-in ----

def _credential_file(tool: str) -> Path:
    """Where the CLI itself keeps its sign-in: its own folder setting wins over the default."""
    default = CREDENTIAL_FILES[tool]
    folder = os.environ.get(CONFIG_DIR_VARIABLES[tool])
    return Path(folder) / default.name if folder else default


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _agy_signed_in() -> bool:
    """agy keeps its sign-in in its own store; its status command exits 0 when signed in."""
    try:
        done = subprocess.run(["agy", "login", "--status"], capture_output=True, text=True,
                              timeout=STATUS_TIMEOUT_SECONDS, env=child_env(), check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def login_status() -> dict[str, bool]:
    """Subscription sign-ins only: an API-key sign-in would bill per use, so it does not count."""
    claude = bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")) or "claudeAiOauth" in _read_json(_credential_file("claude"))
    codex = _read_json(_credential_file("codex")).get("auth_mode") == "chatgpt"
    return {
        "claude": claude and shutil.which("claude") is not None,
        "codex": codex and shutil.which("codex") is not None,
        "agy": shutil.which("agy") is not None and _agy_signed_in(),
    }


@dataclass
class Login:
    process: subprocess.Popen
    log: Path


def start_login(tool: str) -> Login:
    """Start the CLI's own sign-in in the background; its output goes to a scratch file."""
    fd, name = tempfile.mkstemp(prefix=f"destiny-login-{tool}-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            process = subprocess.Popen(
                LOGIN_COMMANDS[tool], stdout=out, stderr=subprocess.STDOUT, text=True,
                stdin=subprocess.PIPE if tool in PASTE_CODE_TOOLS else subprocess.DEVNULL,
                env=child_env(), start_new_session=True,
            )
    except OSError:
        Path(name).unlink(missing_ok=True)
        raise
    return Login(process, Path(name))


_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def login_output(login: Login, lines: int = 20) -> str:
    try:
        text = login.log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(_ANSI.sub("", text).splitlines()[:lines])


def wait_for_url(login: Login, seconds: float = LOGIN_URL_WAIT_SECONDS) -> str:
    """The sign-in prints its address after a moment; wait so the first screen already shows it."""
    deadline = time.monotonic() + seconds
    while "https://" not in (output := login_output(login)) and login.process.poll() is None:
        if time.monotonic() > deadline:
            break
        time.sleep(0.2)
    return output


def send_code(login: Login, code: str) -> bool:
    """False when the sign-in already ended and could not take the code."""
    if not login.process.stdin or login.process.poll() is not None:
        return False
    try:
        login.process.stdin.write(code.strip() + "\n")
        login.process.stdin.flush()
    except OSError:  # BrokenPipeError: it ended between the check and the write
        return False
    return True


def stop_login(login: Login) -> None:
    if login.process.poll() is None:
        login.process.terminate()
        try:
            login.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            login.process.kill()
    if login.process.stdin:
        try:
            login.process.stdin.close()
        except OSError:  # unsent text in a closed pipe
            pass
    login.log.unlink(missing_ok=True)
