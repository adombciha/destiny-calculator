# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary users (assumed):** Traditional Chinese–speaking destiny-chart enthusiasts, practitioners, and self-studying researchers who cross-reference multiple Eastern and Western systems (八字, 紫微斗數, 西洋占星, 印度占星, 七政四餘, 河洛理數, and birthday calendars) for a single birth chart without uploading sensitive birth details to third-party cloud sites.
- **Usage situation & mindset (assumed):** Focused desktop or laptop study sessions (often with occasional tablet/mobile checks) where the user enters birth coordinates once, inspects natal structures in detail, steps back and forth across months/years to inspect timing cycles (大運／大限、流年、流月、時間主星), and exports verifiable SVG/JSON records.
- **Secondary users (assumed):** Casual/first-time explorers trying the built-in public demo data (`2000-08-16 04:00 臺北`) to see their Four Pillars, Ziwei palaces, or birthday cards (生命靈數、塔羅生日牌、瑪雅曆、宿曜、稱骨).

## Product Purpose

- **What it does:** A local, privacy-first Streamlit workbench that takes one birth input (date, minute-precision local clock time, city or custom coordinates + IANA timezone, traditional luck-calculation gender) and computes 11 destiny systems plus a cross-tradition timing timeline in one pass, with standalone SVG charts (Ziwei, BaZi, Western) and deterministic JSON exports (`destiny-report-v2`).
- **Why it exists:** Eliminates re-entering birth data across fragmented calculators and avoids exposing personal birth timestamps to remote web apps, while enforcing strict astronomical and calendar precision (pinned Swiss Ephemeris DE431, explicit DST fold disambiguation, exact solar-term and lunar leap-month boundaries).
- **What success looks like (assumed):** Users complete first-chart entry in under 30 seconds without confusion around DST or timezone fields, immediately read their key natal markers (Four Pillars, Ziwei layers/transformations, Western ASC/MC) above the fold, smoothly step across time periods without losing context or tab position, and trust the output enough to archive SVG/JSON reports.

## Positioning

- **Differentiating mechanism:** Single-entry, local-only, multi-tradition cross-referencing with transparent calculation provenance — combining 6 birth-hour traditions (紫微斗數、八字、西洋占星、印度占星、七政四餘、河洛理數), 5 birthday traditions (九星氣學、宿曜、瑪雅曆、生日小卡、稱骨), and a unified multi-school timing timeline backed by verifiable rules/engine versions and zero AI-fabricated fortune-telling prose.

## Operating Context

- **Runtime environment:** Localhost Streamlit app (`127.0.0.1:8501`, Streamlit 1.66.1, Python 3.15) running in a desktop browser (`layout="wide"`).
- **Workflow rituals (assumed):**
  1. Enter or edit birth data (or try the pre-filled public sample) and select "now" or a specific query timestamp.
  2. Spend primary reading time on **紫微斗數** (toggling 本命／大限／流年／流月 layers, checking 四化, browsing lunar months/years), **八字** (reading Four Pillars, current 大運, solar-term flow year/month, and 合沖刑害 relations), and **運限時間軸** (comparing overlapping timing periods across BaZi, Ziwei, Western, Jyotish, Qizheng, and Heluo on a shared date axis).
  3. Inspect secondary traditions (西洋占星, 印度占星, 七政四餘, 河洛理數, and 生日系統) and download SVG plates or single/combined JSON reports for external notes or reference.
- **Physical scene (assumed):** Quiet home desk or study room under warm indoor or natural daylight, reading dense Traditional Chinese tabular/diagrammatic charts for 10–40 minutes at a stretch — favoring high-contrast, glare-free surfaces that harmonize with the warm-paper SVG plates (`#F8F6F0`).

## Capabilities and Constraints

- **Framework constraints:** Streamlit 1.66.1 (`st.set_page_config`, `st.sidebar`, `st.columns`, `st.tabs`, `st.expander`, `st.container`, `st.segmented_control` / `st.radio`, `st.metric`, `st.dataframe`, `st.vega_lite_chart`, `.streamlit/config.toml` theming, and scoped CSS via `st.html` / `st.markdown(unsafe_allow_html=True)`). No new Python or frontend dependencies allowed.
- **Functional preservation:** Every existing calculation, widget behavior, validation rule (`AmbiguousTimeError` fold handling, `NonexistentTimeError`, `1900-01-01` to `2099-12-31` bounds, partial-failure resilience when ephemeris is missing or birth < 1900-01-31), SVG preview + full-size viewer, JSON/SVG export, and session isolation must be preserved.
- **Editorial neutrality constraint:** The chart output stays objective chart data and structural relationships only — never interpretive fortune-telling text, auspicious/inauspicious judgments, or five-element strength scores. The one exception is the opt-in 「AI 問答」 tab: it runs only when the user presses 送出, sends a compact chart summary plus the user's question to an AI tool the user signed in to, and every answer is labeled as AI opinion, not a calculation result. The app itself never writes interpretation copy.
- **Localization:** Entire UI is in Traditional Chinese (繁體中文, zh-TW terminology: 臺北/臺中/高雄, 交友宮, 節氣月, 農曆月／分段, 合沖刑害).
- **SVG engine constraint (assumed):** `src/destiny_calculator/charts.py` renders standalone SVG plates with warm archival paper ground (`#f8f6f0`), deep slate ink (`#17262a`), teal (`#175f58`), and amber (`#855617`) accents; the web shell should frame and harmonize with these plates rather than clash with them.

## Brand Commitments

- **Product name:** 命盤計算器 (Destiny Calculator).
- **Voice & tone:** Calm, scholarly, precise, neutral, and privacy-reassuring — an astronomical & calendrical reference instrument rather than a mystical fortune-telling parlor.
- **Privacy stance:** Birth data stays strictly in local session memory until explicitly downloaded or explicitly sent from the 「AI 問答」 tab (whose CLI tools then keep the conversation on this computer); pre-filled defaults are clearly labeled as public demonstration data. Before sending, the tab names the service that will receive the summary. The summary never contains coordinates or a manually typed place name. Choosing local Ollama keeps it on the user's own Ollama server (this computer, or one the administrator points `OLLAMA_HOST` at) and away from online AI services.
- **AI sign-in stance:** The AI tab only uses subscription sign-ins of the user's own CLIs (Claude, Codex, agy for Gemini) or a local Ollama server. API-key variables are removed from the child process so a call never falls back to pay-per-use billing. A sign-in made with an API key does not count as signed in. Claude runs with no tools and without the user's own settings, hooks or plugins; Codex runs in a read-only sandbox with hooks off, but still reads the user's Codex config; agy runs sandboxed in plan mode (asked to create a file, it only proposed a plan), but it still loads the user's own agy setup under `~/.gemini` (hooks, MCP servers, plugins) because agy has no per-run switch to skip it; the screen says so before sending. agy reads no stdin, so the question is a command-line argument that other programs on the same computer can see while it runs. Ollama models that forward to a cloud service are not listed. Grok is not offered. Gemini was left out of the first version under the owner's rule that personal data is not sent to Google; on 2026-12-20 the owner allowed it for this tab.
- **Conversation stance:** The user can keep asking. A follow-up continues the CLI's own saved conversation (Claude `--resume`, `codex exec resume`, agy `--conversation`) and sends only the new question, so the provider can reuse its cache; the local model gets the earlier turns in each request. The CLIs keep these conversations, chart summary included, under `~/.claude`, `~/.codex` and `~/.gemini` on this computer, and the send button says so. A conversation belongs to one person and one AI and model: another birth, AI or model starts a new one, while a new query time or direction sends its summary with the next question. No credential is ever stored in the repository or in exports.

## Evidence on Hand

- Core UI files: `app.py`, `app_ui/classic.py`, `app_ui/birthday.py`, `.streamlit/config.toml`.
- Chart renderers & calculations: `src/destiny_calculator/` (including `charts.py` SVG renderers for Ziwei, BaZi, Western).
- Documentation: `README.md`, `docs/zh-TW/操作說明.md`, `docs/zh-TW/軟體手冊.md`.
- Automated verification: unit tests in `tests/` (including `tests/test_app.py` via Streamlit `AppTest` and `tests/test_charts.py`).
- **Absences not to fabricate:** No user analytics, no real user testimonials, no interpretation copy or destiny predictions written by the app (AI answers come only from the user's own request in the AI tab).

## Product Principles

1. **Enter once, cross-reference effortlessly:** Birth and query parameters stay accessible without crowding the active chart workspace.
2. **Instrument clarity over mystical ornament (assumed):** Use disciplined typography, tabular alignment, and purposeful color coding to make dense Traditional Chinese astrological data scannable at a glance.
3. **Time as a first-class control (assumed):** Stepping through solar-term months, lunar leap-month segments, multi-year windows, and cross-school timelines should feel immediate, predictable, and context-preserving.
4. **Honest precision & graceful degradation:** Surface exact boundaries, DST fold recovery, rule versions, and partial-system warnings clearly without hiding valid charts.
5. **Local-first trust:** Make session-only privacy, explicit export actions, and the explicit AI send (with the receiving service named) obvious and reassuring.

## Accessibility & Inclusion

- **Target standard (assumed):** WCAG 2.2 Level AA contrast (≥4.5:1 body text, ≥3:1 large text/UI components), full keyboard navigation and visible focus rings, screen-reader-friendly SVG `alt` labels and full-size zoom regions (`role="region"`, `tabindex="0"`), tabular numerals for dates/degrees/ages, and respectful `prefers-reduced-motion` behavior.
- **Typography readability (assumed):** CJK legibility prioritized with balanced line-heights, clear hierarchy between Traditional Chinese headings, pillar glyphs, and dense numerical timestamps.
