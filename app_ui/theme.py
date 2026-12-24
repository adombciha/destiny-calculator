"""Shared Imperial Observatory Folio styling and HTML helpers for Streamlit."""

from html import escape
from typing import Iterable

import streamlit as st


# Centralized design tokens shared between CSS and Vega-Lite charts.
FOLIO_COLORS = {
    "canvas": "#F6F3EC",
    "sidebar": "#ECE7DC",
    "surface": "#FFFFFF",
    "surface_alt": "#EFECE4",
    "highlight_bg": "#F9FCFB",
    "ink": "#182226",
    "muted": "#4A5659",
    "primary": "#145A52",
    "accent": "#A33220",
    "border": "#D6CFC2",
}

# Mineral pigment palette harmonized with charts.py archival plates (#F8F6F0).
TIMELINE_PALETTE = (
    "#145A52",  # Celadon-jade
    "#2B5B7C",  # Slate indigo
    "#9E6B24",  # Ochre amber
    "#6F4B7E",  # Mineral plum
    "#A33220",  # Cinnabar vermilion
    "#4E7255",  # Moss green
    "#3B6E68",  # Pine teal
    "#B25C7A",  # Madder rose
    "#8A8D2B",  # Olive gold
)
ACCENT_CINNABAR = FOLIO_COLORS["accent"]

_FOLIO_CSS = """
<style>
:root {
  --folio-canvas: #F6F3EC;
  --folio-sidebar: #ECE7DC;
  --folio-surface: #FFFFFF;
  --folio-surface-alt: #EFECE4;
  --folio-highlight-bg: #F9FCFB;
  --folio-ink: #182226;
  --folio-muted: #4A5659;
  --folio-primary: #145A52;
  --folio-primary-hover: #0E443E;
  --folio-primary-tint: #EBF3F1;
  --folio-accent: #A33220;
  --folio-accent-tint: #FBECE9;
  --folio-amber: #7E5114;
  --folio-amber-tint: #FAF1E2;
  --folio-border: #D6CFC2;
  --folio-control-border: #8F887A;
  --folio-radius: 4px;
  --folio-serif: "Noto Serif TC", "Songti TC", "PMingLiU", Georgia, serif;
  --folio-sans: "Noto Sans TC", "PingFang TC", "Microsoft JhengHei", system-ui, -apple-system, sans-serif;
}

/* Browser surface polish */
::selection {
  background-color: var(--folio-primary-tint);
  color: var(--folio-ink);
}
input, textarea, select {
  caret-color: var(--folio-primary);
}

/* Hide stale download links during Streamlit reruns */
[data-testid="stApp"]:is([data-test-script-state="running"], [data-test-script-state="rerunRequested"])
  [data-testid="stDownloadButton"] {
  visibility: hidden;
}

/* Main canvas rhythm and typography */
[data-testid="stAppViewContainer"] {
  background-color: var(--folio-canvas);
  color: var(--folio-ink);
  font-family: var(--folio-sans);
}
[data-testid="stMainBlockContainer"] {
  max-width: 1320px;
  padding-top: 1.5rem;
  padding-bottom: 3rem;
}
[data-testid="stHeader"] {
  background-color: rgba(246, 243, 236, 0.92);
  border-bottom: 1px solid var(--folio-border);
}

/* Sidebar styling */
[data-testid="stSidebar"] {
  background-color: var(--folio-sidebar);
  border-right: 1px solid var(--folio-border);
}
[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
  padding-top: 1.25rem;
}

/* Heading hierarchy: more breathing room above than below */
h1, h2, h3,
[data-testid="stHeading"] h1,
[data-testid="stHeading"] h2,
[data-testid="stHeading"] h3 {
  font-family: var(--folio-serif);
  color: var(--folio-ink);
  letter-spacing: -0.01em;
}
[data-testid="stHeading"] h2 {
  margin-top: 1.25rem;
  margin-bottom: 0.35rem;
  font-size: 1.35rem;
}
[data-testid="stHeading"] h3 {
  margin-top: 1rem;
  margin-bottom: 0.25rem;
  font-size: 1.1rem;
}

/* Ensure captions meet WCAG AA contrast on warm stone and paper grounds */
[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p {
  color: var(--folio-muted);
  opacity: 1;
}

/* Tabular numerals across data widgets */
[data-testid="stDataFrame"],
[data-testid="stTable"],
[data-testid="stMetricValue"],
input[type="number"],
input[type="date"],
input[type="time"] {
  font-variant-numeric: tabular-nums;
}

/* Strengthen interactive control borders for WCAG 1.4.11 non-text contrast */
[data-baseweb="input"] > div,
[data-baseweb="select"] > div,
[data-testid="stNumberInputContainer"] {
  border-color: var(--folio-control-border);
  border-radius: var(--folio-radius);
  background-color: var(--folio-surface);
}
[data-baseweb="input"] > div:focus-within,
[data-baseweb="select"] > div:focus-within,
[data-testid="stNumberInputContainer"]:focus-within {
  border-color: var(--folio-primary);
  box-shadow: 0 0 0 2px var(--folio-primary-tint);
}

/* Focus rings for keyboard navigation */
button:focus-visible,
[role="tab"]:focus-visible,
summary:focus-visible,
[tabindex="0"]:focus-visible {
  outline: 2px solid var(--folio-primary);
  outline-offset: 2px;
}

/* Buttons & comfortable hit areas */
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-secondary"],
[data-testid="stBaseButton-tertiary"],
[data-testid="stDownloadButton"] button {
  min-height: 2.5rem;
  border-radius: var(--folio-radius);
  font-weight: 500;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}
[data-testid="stBaseButton-secondary"],
[data-testid="stDownloadButton"] button {
  border-color: var(--folio-control-border);
  background-color: var(--folio-surface);
  color: var(--folio-ink);
}
[data-testid="stBaseButton-secondary"]:hover,
[data-testid="stDownloadButton"] button:hover {
  border-color: var(--folio-primary);
  color: var(--folio-primary);
  background-color: var(--folio-primary-tint);
}
[data-testid="stBaseButton-primary"]:hover {
  background-color: var(--folio-primary-hover);
  border-color: var(--folio-primary-hover);
}

/* Tabs hierarchy */
[data-testid="stTabs"] [role="tablist"] {
  gap: 0.25rem;
  border-bottom: 1px solid var(--folio-border);
  margin-bottom: 1rem;
}
[data-testid="stTabs"] [role="tab"] {
  min-height: 2.5rem;
  padding: 0.45rem 0.9rem;
  color: var(--folio-muted);
  font-weight: 500;
  border-radius: var(--folio-radius) var(--folio-radius) 0 0;
}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {
  color: var(--folio-primary);
  font-weight: 600;
}

/* Bordered containers behave as crisp archival cards */
[data-testid="stVerticalBlockBorderWrapper"] {
  background-color: var(--folio-surface);
  border-color: var(--folio-border);
  border-radius: var(--folio-radius);
}

/* Expanders */
[data-testid="stExpander"] {
  background-color: var(--folio-surface);
  border-color: var(--folio-border);
  border-radius: var(--folio-radius);
}
[data-testid="stExpander"] summary {
  min-height: 2.5rem;
  font-weight: 500;
  color: var(--folio-ink);
}

/* Custom folio components */
.folio-masthead {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 0.75rem 1.5rem;
  padding-bottom: 0.9rem;
  margin-bottom: 1.25rem;
  border-bottom: 1px solid var(--folio-border);
}
.folio-masthead-title {
  margin: 0;
  font-family: var(--folio-serif);
  font-size: 1.85rem;
  font-weight: 600;
  line-height: 1.25;
  color: var(--folio-ink);
}
.folio-masthead-sub {
  margin: 0.3rem 0 0;
  font-size: 0.95rem;
  line-height: 1.55;
  color: var(--folio-muted);
  max-width: 68ch;
}
.folio-badge-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  align-items: center;
}
.folio-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.22rem 0.6rem;
  border-radius: var(--folio-radius);
  border: 1px solid var(--folio-border);
  background-color: var(--folio-surface-alt);
  color: var(--folio-ink);
  font-size: 0.8rem;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  line-height: 1.35;
}
.folio-badge--primary {
  background-color: var(--folio-primary-tint);
  border-color: var(--folio-primary);
  color: var(--folio-primary);
}
.folio-badge--accent {
  background-color: var(--folio-accent-tint);
  border-color: var(--folio-accent);
  color: var(--folio-accent);
}
.folio-badge--amber {
  background-color: var(--folio-amber-tint);
  border-color: var(--folio-amber);
  color: var(--folio-amber);
}

/* Sidebar profile card */
.folio-sidebar-brand {
  font-family: var(--folio-serif);
  font-size: 1.2rem;
  font-weight: 600;
  color: var(--folio-ink);
  padding-bottom: 0.6rem;
  margin-bottom: 0.85rem;
  border-bottom: 1px solid var(--folio-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
}
.folio-profile-card {
  background-color: var(--folio-surface);
  border: 1px solid var(--folio-border);
  border-radius: var(--folio-radius);
  padding: 0.85rem 0.95rem;
  margin-bottom: 0.85rem;
}
.folio-profile-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  margin-bottom: 0.6rem;
  padding-bottom: 0.45rem;
  border-bottom: 1px solid var(--folio-surface-alt);
}
.folio-profile-title {
  font-family: var(--folio-serif);
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--folio-ink);
}
.folio-dl {
  margin: 0;
  display: grid;
  gap: 0.45rem;
}
.folio-dl-row {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
}
.folio-dl-row dt {
  font-size: 0.74rem;
  font-weight: 500;
  color: var(--folio-muted);
}
.folio-dl-row dd {
  margin: 0;
  font-size: 0.86rem;
  font-weight: 500;
  color: var(--folio-ink);
  font-variant-numeric: tabular-nums;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

/* Compact workspace status strip (always visible even when sidebar collapses) */
.folio-context-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 1.25rem;
  padding: 0.65rem 1rem;
  margin-bottom: 0.85rem;
  background-color: var(--folio-surface);
  border: 1px solid var(--folio-border);
  border-radius: var(--folio-radius);
  font-size: 0.88rem;
  font-variant-numeric: tabular-nums;
}
.folio-workspace-title {
  margin: 0;
  font-family: var(--folio-serif);
  font-size: 1.15rem;
  font-weight: 600;
  line-height: 1.25;
  color: var(--folio-ink);
  padding-right: 0.75rem;
  border-right: 1px solid var(--folio-border);
}
.folio-context-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.45rem 0.9rem;
  min-width: 0;
}
.folio-context-item {
  min-width: 0;
  overflow-wrap: anywhere;
}
.folio-context-label {
  color: var(--folio-muted);
  font-size: 0.78rem;
  font-weight: 500;
  margin-right: 0.25rem;
}
.folio-context-value {
  color: var(--folio-ink);
  font-weight: 600;
  overflow-wrap: anywhere;
}

/* KPI / summary cards grid */
.folio-grid {
  display: grid;
  gap: 0.75rem;
  margin-bottom: 0.9rem;
}
.folio-grid--4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.folio-grid--3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.folio-grid--2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.folio-grid--auto { grid-template-columns: repeat(auto-fit, minmax(185px, 1fr)); }

.folio-card {
  background-color: var(--folio-surface);
  border: 1px solid var(--folio-border);
  border-radius: var(--folio-radius);
  padding: 0.85rem 1rem;
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  min-width: 0;
}
.folio-card--highlight {
  border-color: var(--folio-primary);
  background-color: var(--folio-highlight-bg);
}
.folio-card--muted {
  background-color: var(--folio-surface-alt);
}
.folio-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.4rem;
}
.folio-card-label {
  font-size: 0.78rem;
  font-weight: 500;
  color: var(--folio-muted);
}
.folio-card-value {
  font-family: var(--folio-serif);
  font-size: 1.35rem;
  font-weight: 600;
  color: var(--folio-ink);
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.folio-card-value--pillar {
  font-size: 1.95rem;
  letter-spacing: 0.08em;
  margin: 0.15rem 0;
}
.folio-card-value--primary {
  color: var(--folio-primary);
}
.folio-card-meta {
  font-size: 0.8rem;
  color: var(--folio-muted);
  line-height: 1.45;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

/* Full-size SVG scroll frame */
.folio-zoom-region {
  max-height: 70vh;
  overflow: auto;
  border: 1px solid var(--folio-border);
  border-radius: var(--folio-radius);
  background-color: var(--folio-canvas);
}

/* Landing reference panel */
.folio-ref-panel {
  background-color: var(--folio-surface-alt);
  border: 1px solid var(--folio-border);
  border-radius: var(--folio-radius);
  padding: 1.25rem 1.35rem;
}
.folio-ref-title {
  margin: 0 0 0.85rem;
  font-family: var(--folio-serif);
  font-size: 1.15rem;
  font-weight: 600;
  color: var(--folio-ink);
}
.folio-ref-group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin: 0.9rem 0 0.45rem;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--folio-ink);
}
.folio-ref-group-count {
  font-size: 0.76rem;
  font-weight: 500;
  color: var(--folio-muted);
  font-variant-numeric: tabular-nums;
}
.folio-sys-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.45rem;
}
.folio-sys-item {
  background-color: var(--folio-surface);
  border: 1px solid var(--folio-border);
  border-radius: var(--folio-radius);
  padding: 0.45rem 0.65rem;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.35rem;
  font-size: 0.86rem;
  color: var(--folio-ink);
  font-weight: 500;
}
.folio-sys-tag {
  font-size: 0.72rem;
  color: var(--folio-primary);
  font-weight: 500;
}
.folio-pill-list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
}
.folio-pill {
  background-color: var(--folio-surface);
  border: 1px solid var(--folio-border);
  border-radius: var(--folio-radius);
  padding: 0.3rem 0.6rem;
  font-size: 0.82rem;
  color: var(--folio-ink);
  font-weight: 500;
}
.folio-ref-notes {
  margin-top: 1.1rem;
  padding-top: 0.85rem;
  border-top: 1px solid var(--folio-border);
  display: grid;
  gap: 0.55rem;
  font-size: 0.82rem;
  line-height: 1.55;
  color: var(--folio-muted);
}
.folio-ref-notes strong {
  color: var(--folio-ink);
}

/* Plate header inside chart card */
.folio-plate-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.35rem 1rem;
  padding-bottom: 0.55rem;
  margin-bottom: 0.65rem;
  border-bottom: 1px solid var(--folio-surface-alt);
}
.folio-plate-title {
  font-family: var(--folio-serif);
  font-size: 1.02rem;
  font-weight: 600;
  color: var(--folio-ink);
}
.folio-plate-sub {
  font-size: 0.8rem;
  color: var(--folio-muted);
  font-variant-numeric: tabular-nums;
}

/* Notice bar */
.folio-privacy-note {
  padding: 0.6rem 0.8rem;
  margin: 0.5rem 0 0.85rem;
  background-color: var(--folio-surface-alt);
  border: 1px solid var(--folio-border);
  border-radius: var(--folio-radius);
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--folio-muted);
}

/* Responsive reflow */
@media (max-width: 960px) {
  .folio-grid--4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .folio-grid--3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] {
    padding-top: 1rem;
    padding-left: 0.85rem;
    padding-right: 0.85rem;
  }
  .folio-masthead-title { font-size: 1.5rem; }
  .folio-grid--4,
  .folio-grid--3,
  .folio-grid--2 { grid-template-columns: 1fr; }
  .folio-sys-grid { grid-template-columns: 1fr; }
  [data-testid="stBaseButton-primary"],
  [data-testid="stBaseButton-secondary"],
  [data-testid="stBaseButton-tertiary"],
  [data-testid="stDownloadButton"] button {
    min-height: 2.75rem;
  }
}

/* Respect reduced motion preferences */
@media (prefers-reduced-motion: reduce) {
  [data-testid="stBaseButton-primary"],
  [data-testid="stBaseButton-secondary"],
  [data-testid="stBaseButton-tertiary"],
  [data-testid="stDownloadButton"] button {
    transition: none;
  }
}
</style>
"""


def inject_theme() -> None:
    """Inject the Imperial Observatory Folio stylesheet once per run."""
    st.html(_FOLIO_CSS)


def badge_html(text: str, variant: str = "neutral") -> str:
    """Return an escaped HTML badge span."""
    suffix = f" folio-badge--{variant}" if variant in ("primary", "accent", "amber") else ""
    return f'<span class="folio-badge{suffix}">{escape(str(text))}</span>'


def render_masthead(title: str, subtitle: str, badges: Iterable[tuple[str, str]] = ()) -> None:
    """Render the top ruled masthead without decorative eyebrows."""
    badge_markup = "".join(badge_html(text, variant) for text, variant in badges)
    badges_block = f'<div class="folio-badge-row">{badge_markup}</div>' if badge_markup else ""
    st.html(
        f'<header class="folio-masthead">'
        f'<div><h1 class="folio-masthead-title">{escape(title)}</h1>'
        f'<p class="folio-masthead-sub">{escape(subtitle)}</p></div>'
        f"{badges_block}"
        f"</header>"
    )


def render_sidebar_profile(
    birth_text: str,
    place_text: str,
    gender_text: str,
    query_text: str,
    timezone_text: str,
    *,
    has_errors: bool = False,
) -> None:
    """Render the persistent birth/query summary card inside the sidebar."""
    status = badge_html("部分可用" if has_errors else "已定盤", "amber" if has_errors else "primary")
    st.html(
        '<div class="folio-sidebar-brand">'
        '<span>命盤計算器</span>'
        f"{status}"
        "</div>"
        '<section class="folio-profile-card" aria-label="本次命盤摘要">'
        '<div class="folio-profile-head">'
        '<span class="folio-profile-title">本次命盤</span>'
        f"{badge_html(gender_text, 'neutral')}"
        "</div>"
        '<dl class="folio-dl">'
        '<div class="folio-dl-row"><dt>已提交的出生資料</dt>'
        f"<dd>{escape(birth_text)} · {escape(place_text)}</dd></div>"
        '<div class="folio-dl-row"><dt>目前查詢時間</dt>'
        f"<dd>{escape(query_text)}</dd></div>"
        '<div class="folio-dl-row"><dt>出生地時區</dt>'
        f"<dd>{escape(timezone_text)}</dd></div>"
        "</dl></section>"
    )


def render_context_bar(
    birth_text: str,
    place_text: str,
    gender_text: str,
    query_text: str,
    timezone_text: str,
    year_window_text: str,
) -> None:
    """Render a compact workspace header with h1 landmark and active profile summary."""
    st.html(
        '<header class="folio-context-bar" aria-label="排盤基準摘要">'
        '<div class="folio-context-group">'
        '<h1 class="folio-workspace-title">命盤計算器</h1>'
        f'<span class="folio-context-item"><span class="folio-context-label">出生</span>'
        f'<span class="folio-context-value">{escape(birth_text)} · {escape(place_text)}（{escape(gender_text)}）</span></span>'
        f'<span class="folio-context-item"><span class="folio-context-label">查詢</span>'
        f'<span class="folio-context-value">{escape(query_text)}</span></span>'
        "</div>"
        '<div class="folio-badge-row">'
        f"{badge_html(timezone_text, 'neutral')}"
        f"{badge_html(year_window_text, 'primary')}"
        "</div>"
        "</header>"
    )


def render_cards(
    items: Iterable[dict],
    *,
    columns: str = "auto",
) -> None:
    """Render a responsive grid of archival folio cards.

    Each item accepts: label, value, and optional meta, badge, badge_variant,
    highlight (bool), muted (bool), value_style ('pillar' | 'primary' | '').
    """
    cards = []
    for item in items:
        classes = ["folio-card"]
        if item.get("highlight"):
            classes.append("folio-card--highlight")
        elif item.get("muted"):
            classes.append("folio-card--muted")
        badge = item.get("badge")
        badge_markup = (
            badge_html(badge, item.get("badge_variant", "neutral")) if badge else ""
        )
        val_classes = ["folio-card-value"]
        if item.get("value_style") == "pillar":
            val_classes.append("folio-card-value--pillar")
        if item.get("highlight") or item.get("value_style") == "primary":
            val_classes.append("folio-card-value--primary")
        meta = item.get("meta")
        meta_markup = f'<div class="folio-card-meta">{escape(str(meta))}</div>' if meta else ""
        cards.append(
            f'<div class="{" ".join(classes)}" role="listitem">'
            f'<div class="folio-card-head">'
            f'<span class="folio-card-label">{escape(str(item["label"]))}</span>'
            f"{badge_markup}"
            f"</div>"
            f'<div class="{" ".join(val_classes)}">{escape(str(item["value"]))}</div>'
            f"{meta_markup}"
            f"</div>"
        )
    grid_class = f"folio-grid folio-grid--{columns}"
    st.html(f'<div class="{grid_class}" role="list">{"".join(cards)}</div>')


def render_plate_header(title: str, subtitle: str = "") -> None:
    """Render a clean header bar above an SVG chart plate or Gantt visualization."""
    sub_markup = f'<span class="folio-plate-sub">{escape(subtitle)}</span>' if subtitle else ""
    st.html(
        f'<div class="folio-plate-head">'
        f'<span class="folio-plate-title">{escape(title)}</span>'
        f"{sub_markup}"
        f"</div>"
    )


def render_landing_reference() -> None:
    """Render the right-hand system overview panel on the landing screen."""
    hour_systems = (
        ("紫微斗數", "十二宮"),
        ("八字", "四柱"),
        ("西洋占星", "黃道"),
        ("印度占星", "恆星制"),
        ("七政四餘", "星曜"),
        ("河洛理數", "卦象"),
    )
    birthday_systems = ("九星氣學", "宿曜", "瑪雅曆", "生日小卡", "稱骨（需時辰）")
    hour_markup = "".join(
        f'<div class="folio-sys-item"><span>{escape(name)}</span>'
        f'<span class="folio-sys-tag">{escape(tag)}</span></div>'
        for name, tag in hour_systems
    )
    bday_markup = "".join(
        f'<span class="folio-pill">{escape(name)}</span>' for name in birthday_systems
    )
    st.html(
        '<aside class="folio-ref-panel" aria-label="支援排盤系統總覽">'
        '<h2 class="folio-ref-title">一次排盤涵蓋十一套系統</h2>'
        '<div class="folio-badge-row" style="margin-bottom:0.75rem">'
        f'{badge_html("運限時間軸 · 多系統平行對照", "accent")}'
        f'{badge_html("SVG 圖版與 JSON 匯出", "primary")}'
        "</div>"
        '<div class="folio-ref-group-head"><span>命盤（需時辰）</span>'
        '<span class="folio-ref-group-count">6 系統</span></div>'
        f'<div class="folio-sys-grid">{hour_markup}</div>'
        '<div class="folio-ref-group-head"><span>生日系統</span>'
        '<span class="folio-ref-group-count">5 系統</span></div>'
        f'<div class="folio-pill-list">{bday_markup}</div>'
        '<div class="folio-ref-notes">'
        "<div><strong>時間與曆法基準：</strong>出生採出生地當地民用時間（填至分鐘），未校正真太陽時；支援西元 1900 至 2099 年與夏令時間重複時刻判定。</div>"
        "<div><strong>純排盤、無雲端上傳：</strong>僅輸出客觀命盤結構、節氣／農曆交接時刻與運限區段，不附 AI 詮釋；資料僅暫存於本機本次連線記憶體。</div>"
        "</div>"
        "</aside>"
    )
