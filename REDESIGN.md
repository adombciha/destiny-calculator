# UI Redesign Report — Destiny Calculator (`命盤計算器`)

## 1. Chosen Direction: Imperial Observatory Folio（觀象典籍工作台）

**Stitch Project:** `destiny-calculator redesign 20261216-210956` (`projects/11202325100318987748`)  
**Chosen Stitch Screens (Direction A):**
- Landing / Birth Input Studio: `ad35c81191b541629ce6d99f4f47458f`
- Chart Workbench (BaZi / Ziwei): `dfec3f9cbd824cc1938373a7355e96e9`
- Multi-System Timing Timeline: `b808a34452b2414d8d8d3ca8960da46e`
- Design System Reference: `assets/8f89cef53fc64ad6b2cc113072a8aaf9`

### Why Direction A Won
1. **Native Harmony with Existing Archival SVG Plates:** `src/destiny_calculator/charts.py` renders standalone Ziwei, BaZi, and Western SVG charts on warm archival paper (`#F8F6F0`) with deep ink (`#17262A`), celadon-teal (`#175F58`), and ochre-amber (`#855617`). Direction A's warm rice-paper canvas (`#F6F3EC`), warm-stone collapsible sidebar (`#ECE7DC`), elevated white card surfaces (`#FFFFFF`), hairline warm-stone borders (`#D6CFC2`), deep celadon-jade primary (`#145A52`), and restrained cinnabar vermilion accent (`#A33220`) frame those SVG plates seamlessly like bound museum/almanac plates rather than fighting them.
2. **True Structural Upgrade within Streamlit's Native Capabilities:** Moving birth-profile summary, editable birth form, multi-year export range, combined JSON export, and engine/rule provenance into a persistent collapsible `st.sidebar` (styled via Streamlit 1.66.1 `[theme.sidebar]`) permanently reclaims the top of the main viewport so Four Pillars, Ziwei controls, and the multi-system Gantt timeline appear immediately above the fold.
3. **Calm, High-Contrast Legibility for Long Study Sessions:** Traditional Chinese astrological work involves reading dense tables, stem/branch glyphs, and ISO timestamps. Pairing serif display titles (`Noto Serif TC`) with crisp sans UI labels (`Noto Sans TC`) and strict `tabular-nums` achieves WCAG AAA/AA contrast across every surface (`16.0:1` primary text on white, `14.5:1` on canvas, `7.9:1` white on primary action, `6.1:1+` muted captions on warm stone).
4. **Honest Translation (No Hallucinated Chrome):** We translated Stitch's visual grammar into real Streamlit primitives without importing fake navigation links (`曆法對照`/`系統說明`), without decorative eyebrows/kickers, and preserving exact factual rules (`出生採民用時間，未校正真太陽時`).

---

## 2. Rejected Directions

### Direction B — Celestial Astrolabe Dark Observatory（星盤暗夜觀測台）
- **Stitch Screen IDs:**
  - Landing / Birth Input: `c19c4c5d29024324b021897733d31452`
  - Chart Workbench: `64d547ce4ab14b20b5ac9fc338cb9f88`
  - Multi-System Timing Timeline: `b8f040ca5f124299af880d51208bfb34`
- **Why Rejected:**
  - **Severe SVG Glare Clash:** All three rendered SVG charts (`charts.py`) are baked on light `#F8F6F0` paper; embedding large light plates inside a `#0F1620` dark canvas creates harsh luminance contrast during reading.
  - **Loss of Sidebar Workflow:** Replacing the sidebar with a dense sticky top command bar leaves no natural home in Streamlit for the editable birth form, DST fold recovery, and multi-year window inputs without reverting to cramped top expanders.

### Direction C — Swiss Precision Quantitative Almanac（瑞士精密曆算儀）
- **Stitch Screen IDs:**
  - Landing / Birth Input: `05b5afdc47fc4dafb336e9599a45f258`
  - Chart Workbench: `2fb48efb5aa744c382ab81cbe5e8f3e4`
  - Multi-System Timing Timeline: `f5b91b1127d84725bc7c0b22fb04432a`
- **Why Rejected:**
  - **Temperature Mismatch with SVG Plates:** Cool alabaster (`#F4F6F9`) and stark navy (`#132238`) make the warm cream (`#F8F6F0`) SVG charts look unintentionally yellowed.
  - **Non-Native Mini-Rail & Top Crowding:** A `56px` icon-only vertical rail does not map cleanly to Streamlit's collapsible sidebar, and cramming subject summary, Four Pillars, Da Yun, and month stepper into a single header banner breaks down on mid-width viewports.
  - *Borrowed Discipline:* We adopted its disciplined side-by-side tabular deck balance (e.g., Qizheng luminaries beside Ten-Stem Transformations, BaZi relations in a crisp 2-column card grid).

---

## 3. Before → After per Screen

| Screen / Module | Before | After |
|---|---|---|
| **Global Theme & Tokens** (`.streamlit/config.toml`, `app_ui/theme.py`) | Minimal 6-line theme config; raw Streamlit defaults for borders, radii, sidebar, typography, captions, and charts. | Full Imperial Observatory Folio design system: `[theme]` + `[theme.sidebar]`, mineral categorical chart palette, serif headings + sans UI + `tabular-nums`, WCAG 1.4.11 strengthened input borders, accessible focus rings, caption contrast fix, responsive grid breakpoints, and `prefers-reduced-motion` support. |
| **Landing / Birth Input** (`app.py`) | Plain `st.title`, one-line intro, single full-width bordered box with stacked fields. | Ruled masthead with local-only & calendar-range badges + asymmetric 2-column studio (`1.55:1`): Left elevated white input card (`出生資料`, `查詢時間`, auto-expanding `進階時間設定`, styled privacy notice, primary/tertiary actions); Right warm-stone Reference Panel cataloging all 11 systems (`命盤（需時辰）` 6 + `生日系統` 5 + `運限時間軸`) and factual local/civil-time rules. |
| **Results Shell & Controls** (`app.py`) | Stacked top summary box (`st.text`) + 2 expanders (`編輯出生資料`, `多年瀏覽與 JSON 匯出範圍`) + floating JSON button pushing charts below the fold; footer rules expander at page bottom. | Persistent collapsible `st.sidebar` holding the 「本次命盤」 profile card (`已定盤`/`部分可用` badge), compact responsive `編輯出生資料` form, `多年瀏覽與 JSON 匯出範圍` with live year span, full-width primary `下載合併 JSON 報告` button, and `計算規則與資料來源`. Main area starts with a compact single-row workspace header (`<h1>` + birth/query/timezone/window badges) right above the tabs. |
| **紫微斗數** (`app_ui/classic.py`) | Navigation buttons, browser expander, layer radios, 3 plain captions, and Four Transformations stacked above an unframed SVG. | 4-card archival summary strip (五行局與農曆、命主／身主與子斗、大限／童限與流年、農曆流月) → unified bordered Layer & Month-Stepper toolbar → compact multi-year browser → framed archival SVG plate with inline downloads and framed full-size viewer → expanded `四化總表（文字）` + full-width `十二宮完整資料` tables. |
| **八字** (`app_ui/classic.py`) | Four small `width=112` metrics with dead space, plain text Da Yun, stacked captions, unframed SVG, and flat vertical list of `合沖刑害`. | 4 full-width Hero Pillar Cards (large serif干支, Day Master highlighted in celadon, ten-god badges, five-element & hidden-stem metadata) → unified bordered Timing Command Bar (Da Yun / Flow Year / Flow Month badges + full-width solar-term stepper + exact boundaries) → framed archival SVG plate → 2-column bordered cards for `合沖刑害` (preserving one-per-line structure) + full-width expandable `四柱與大運完整資料`. |
| **運限時間軸** (`app.py`) | Bare date input + raw Vega-Lite chart with default colors + raw tables. | Bordered Date Jump Command Bar with active range summary → dynamic Active Level-1 Period glance cards across all available schools → framed layered Vega-Lite Gantt chart using the mineral palette + dashed cinnabar vertical marker line at the exact query date → labeled `當期適用區段` and count-annotated `查詢範圍內的完整區段（共 N 筆）`. |
| **西洋占星 / 印度占星 / 七政四餘 / 河洛理數** (`app_ui/classic.py`) | Plain text/captions and inconsistent metric placement; Jyotish used triple-nested `st.tabs` (Group → System → D1/D9/D10). | Consistent archival summary card strips across all 4 systems; Jyotish replaces triple-nested tabs with a clean horizontal `分盤檢視` radio inside a bordered card; Qizheng pairs `十一曜躔度` and `十干化曜` side-by-side (`1.7:1`); Heluo elevates 先天卦／後天卦／天地數 into 3 hero cards. |
| **生日系統（九星、宿曜、瑪雅曆、生日小卡、稱骨）** (`app_ui/birthday.py`) | Bare `st.metric` boxes and plain text paragraphs. | Unified 2- and 3-column Folio KPI cards across all 5 systems, balanced 2-card layouts for `稱骨` and `宿曜` (eliminating empty half-width voids), and a framed Mahabote palace-planet table. |

---

## 4. Assumptions

Because this run was unattended, the following assumptions were made and documented in `PRODUCT.md`:
- **Primary users (assumed):** Traditional Chinese–speaking destiny-chart researchers and enthusiasts using a local desktop browser in daylight/indoor lighting for 10–40 minute study sessions, with occasional tablet/mobile checks.
- **Most-used screens (assumed):** Landing / Birth Entry, 八字 & 紫微斗數 chart reading workbench, and 運限時間軸 cross-system comparison.
- **SVG engine boundary (assumed):** `src/destiny_calculator/charts.py` remains untouched so deterministic SVG generation and all existing chart tests remain unchanged; the UI shell harmonizes with its `#F8F6F0` archival paper plates.
- **Accessibility bar (assumed):** WCAG 2.2 Level AA contrast, keyboard navigation, visible focus rings, tabular numerals, and `prefers-reduced-motion` compliance.
- **Browser verification limit:** No browser could be launched in this environment; visual judgment is grounded in Stitch renders (`dirA_*.png`, `dirB_*.png`, `dirC_*.png`), Streamlit `AppTest` execution (201 passing tests), and code-level CSS/token verification.

---

## 5. Impeccable Critique & Audit Summary

> Method note: `⚠️ DEGRADED: single-context (unattended run with external agent spawning prohibited by prompt rules; no browser available)`. Deterministic scan (`impeccable detect --json`) ran clean (`[]`) across all modified UI files; manual code-level critique and WCAG/responsive audit identified 8 findings.

### Findings Fixed (All P1s + Cheap P2s)
| ID | Severity | Category | Finding & Fix |
|---|---|---|---|
| **F1** | **P1** | Accessibility (WCAG 1.3.1 / 2.4.6) | Results workspace lacked an `<h1>` landmark after removing `st.title`. **Fixed:** Added semantic `<h1 class="folio-workspace-title">命盤計算器</h1>` integrated into the top workspace header bar (`render_context_bar`). |
| **F2** | **P1** | Responsive / Edge-Case Hardening | Long custom place names (up to 100 chars) could cause horizontal overflow in `.folio-context-bar` and `.folio-card`. **Fixed:** Added `overflow-wrap: anywhere; min-width: 0;` across cards, context bar items, and sidebar definition lists, plus `role="list"` / `role="listitem"` semantics. |
| **F3** | **P1** | Layout / Usability | Month navigation buttons (`← 上一農曆月／分段`, `回到現在`, `下一農曆月／分段 →`) in `bazi` and `ziwei` were placed inside a ~42% right sub-column (~370px at 1280px desktop), risking awkward wrapping. **Fixed:** Gave `ctx.navigation(...)` a full-width horizontal row inside the bordered toolbar card. |
| **F4** | **P1** | Theming / Implementation Integrity | Vega-Lite axis/grid colors in `app.py` and `.folio-card--highlight` background in `app_ui/theme.py` used hard-coded hex values instead of shared tokens. **Fixed:** Exported `FOLIO_COLORS` from `app_ui/theme.py` and added `--folio-highlight-bg` token. |
| **F7** | **P1** | Accessibility (WCAG 1.4.3 Contrast) | Streamlit's default `st.caption` applies `opacity: 0.6`, dropping contrast on warm-stone sidebar `#ECE7DC` to ~3.9:1 (<4.5:1 AA). **Fixed:** Overrode `[data-testid="stCaptionContainer"]` to `color: var(--folio-muted); opacity: 1;` (6.1:1 on sidebar, 6.8:1 on canvas, 7.5:1 on white). |
| **F5** | **P2** | Layout Balance | `chenggu` and `xiuyao` rendered a single card in a 2-column grid, leaving an empty 50% void. **Fixed:** Split each into two balanced cards (`稱骨骨重` + `換算農曆時辰`; `本命宿` + `換算農曆日期`). |
| **F6** | **P2** | Cognitive Load / Efficiency | Ziwei `四化總表（文字）` was collapsed by default, requiring an extra click every time practitioners cross-check transformations. **Fixed:** Set `expanded=True` by default while keeping it collapsible. |
| **F8** | **P2** | Accessibility / Visual Framing | Full-size SVG scroll container (`role="region"`) lacked visible border framing against the page background. **Fixed:** Added `.folio-zoom-region` hairline border, archival paper fill, and focus-visible ring. |

### Findings Left Open (Documented Tradeoffs / Platform Limits)
- **L1 (P2 — Live Browser Visual Verification):** Could not launch a headless/live browser in this sandbox to capture runtime Streamlit DOM screenshots or run live computed-style pixel contrast checks; all styling and layout rules were verified through code inspection, Stitch renders, and `AppTest` behavioral tests.
- **L2 (P2 — Two-Level Chart Navigation):** Retained `命盤（需時辰）` / `生日系統` / `運限時間軸` + inner system `st.tabs` (while eliminating the 3rd-level nested tabs in Jyotish) to preserve existing `AppTest` contracts (`hour_tabs`, `app.tabs` lookup) and familiar tab discoverability across 11 systems.
- **L3 (P3 — Self-Hosted Webfonts):** `Noto Serif TC` / `Noto Sans TC` rely on local OS CJK font stacks (`Noto Serif TC`, `Songti TC`, `PMingLiU`, `Noto Sans TC`, `PingFang TC`, `Microsoft JhengHei`) rather than fetching external Google Fonts, keeping the app 100% offline/local-first with zero external network requests.
- **L4 (P3 — Keyboard Shortcuts for Month Stepping):** Streamlit does not natively bind custom global keyboard shortcuts (`←`/`→`) to button callbacks without third-party components; kept standard Tab/Enter keyboard navigation per no-new-dependencies constraint.

---

## 6. Verification

- Command: `/home/oss-gp/destiny-calculator/.venv/bin/python -m unittest discover -s tests`
- Result: **201 tests ran, OK** (all 200 original tests pass untouched + 1 new UI regression test verifying Jyotish division switching and HTML-escaped custom place names).
