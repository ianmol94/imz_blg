from __future__ import annotations

import json
import re
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pandas as pd
import streamlit as st

try:
    from agenticAI_project.bwa_project.bwa_backend import app
except ModuleNotFoundError:
    from bwa_backend import app


# -----------------------------
# Helpers
# -----------------------------
def safe_slug(title: str) -> str:
    s = title.strip().lower()
    s = re.sub(r"[^a-z0-9 _-]+", "", s)
    s = re.sub(r"\s+", "_", s).strip("_")
    return s or "blog"


def bundle_zip(md_text: str, md_filename: str, images_dir: Path) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(md_filename, md_text.encode("utf-8"))

        if images_dir.exists() and images_dir.is_dir():
            for p in images_dir.rglob("*"):
                if p.is_file():
                    z.write(p, arcname=str(p))
    return buf.getvalue()


def images_zip(images_dir: Path) -> Optional[bytes]:
    if not images_dir.exists() or not images_dir.is_dir():
        return None
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in images_dir.rglob("*"):
            if p.is_file():
                z.write(p, arcname=str(p))
    return buf.getvalue()


def try_stream(graph_app, inputs: Dict[str, Any]) -> Iterator[Tuple[str, Any]]:
    """
    Stream graph progress using updates mode.
    Raises real execution/API errors immediately instead of retrying the whole graph.
    """
    for step in graph_app.stream(inputs, stream_mode="updates"):
        yield ("updates", step)


def extract_latest_state(current_state: Dict[str, Any], step_payload: Any, kind: str) -> Dict[str, Any]:
    if not isinstance(step_payload, dict):
        return current_state

    if kind == "values":
        current_state.update(step_payload)
        return current_state

    if len(step_payload) == 1 and isinstance(next(iter(step_payload.values())), dict):
        delta = next(iter(step_payload.values()))
    else:
        delta = step_payload

    for k, v in delta.items():
        if k == "sections" and isinstance(v, list):
            current_state.setdefault("sections", [])
            current_state["sections"] = current_state["sections"] + v
        else:
            current_state[k] = v

    return current_state


# -----------------------------
# Markdown renderer that supports local images
# -----------------------------
_MD_IMG_RE = re.compile(r"!\[(?P<alt>[^\]]*)\]\((?P<src>[^)]+)\)")
_CAPTION_LINE_RE = re.compile(r"^\*(?P<cap>.+)\*$")


def _resolve_image_path(src: str) -> Path:
    src = src.strip().lstrip("./")
    return Path(src).resolve()


def render_markdown_with_local_images(md: str):
    matches = list(_MD_IMG_RE.finditer(md))
    if not matches:
        st.markdown(md, unsafe_allow_html=False)
        return

    parts: List[Tuple[str, str]] = []
    last = 0
    for m in matches:
        before = md[last : m.start()]
        if before:
            parts.append(("md", before))

        alt = (m.group("alt") or "").strip()
        src = (m.group("src") or "").strip()
        parts.append(("img", f"{alt}|||{src}"))
        last = m.end()

    tail = md[last:]
    if tail:
        parts.append(("md", tail))

    i = 0
    while i < len(parts):
        kind, payload = parts[i]

        if kind == "md":
            st.markdown(payload, unsafe_allow_html=False)
            i += 1
            continue

        alt, src = payload.split("|||", 1)

        caption = None
        if i + 1 < len(parts) and parts[i + 1][0] == "md":
            nxt = parts[i + 1][1].lstrip()
            if nxt.strip():
                first_line = nxt.splitlines()[0].strip()
                mcap = _CAPTION_LINE_RE.match(first_line)
                if mcap:
                    caption = mcap.group("cap").strip()
                    rest = "\n".join(nxt.splitlines()[1:])
                    parts[i + 1] = ("md", rest)

        if src.startswith("http://") or src.startswith("https://"):
            st.image(src, caption=caption or (alt or None), use_container_width=True)
        else:
            img_path = _resolve_image_path(src)
            if img_path.exists():
                st.image(str(img_path), caption=caption or (alt or None), use_container_width=True)
            else:
                st.warning(f"Image not found: `{src}` (looked for `{img_path}`)")

        i += 1


# -----------------------------
# Past blogs helpers
# -----------------------------
def list_past_blogs() -> List[Path]:
    cwd = Path(".")
    files = [
        p for p in cwd.glob("*.md")
        if p.is_file() and p.name.lower() != "readme.md"
    ]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def read_md_file(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def extract_title_from_md(md: str, fallback: str) -> str:
    for line in md.splitlines():
        if line.startswith("# "):
            t = line[2:].strip()
            return t or fallback
    return fallback


# -----------------------------
# Page Config & Styling
# -----------------------------
st.set_page_config(
    page_title="AI Blog Writer",
    page_icon="✍️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

CUSTOM_CSS = """
<style>
/* Light canvas with subtle muted lavender-mist top gradient */
.stApp {
    background: radial-gradient(
        ellipse 82% 40% at 50% 0%,
        #EFF1FA 0%,
        #F7F8FC 46%,
        #FFFFFF 100%
    );
    color: #1F2937;
}

/* Hide Streamlit's default wide sidebar and native collapse toggle */
section[data-testid="stSidebar"],
div[data-testid="stSidebarCollapsedControl"],
div[data-testid="collapsedControl"] {
    display: none !important;
}

/* Transparent top header so fixed rail stays interactive */
header[data-testid="stHeader"] {
    background: transparent !important;
    pointer-events: none;
}
header[data-testid="stHeader"] button,
[data-testid="stToolbar"] {
    pointer-events: auto;
}
#MainMenu, footer {
    visibility: hidden;
}

/* Main workspace spacing (clears 60px fixed rail) */
.block-container {
    max-width: 1080px !important;
    padding-top: 1.4rem !important;
    padding-bottom: 2.5rem !important;
    padding-left: 84px !important;
    padding-right: 28px !important;
}

/* ---- Fixed 60px vertical icon rail ---- */
div.st-key-icon_rail {
    position: fixed !important;
    top: 0 !important;
    left: 0 !important;
    width: 60px !important;
    height: 100vh !important;
    background: #FFFFFF !important;
    border-right: 1px solid #ECEEF2 !important;
    padding: 14px 8px 20px 8px !important;
    z-index: 1000001 !important;
    box-shadow: 1px 0 6px rgba(15, 23, 42, 0.02);
}
div.st-key-icon_rail [data-testid="stVerticalBlock"] {
    gap: 6px !important;
    align-items: center !important;
}
div.st-key-icon_rail [data-testid="stElementContainer"],
div.st-key-icon_rail [data-testid="stTooltipHoverTarget"],
div.st-key-icon_rail div.stButton {
    width: 100% !important;
    display: flex !important;
    justify-content: center !important;
    margin: 0 !important;
}
div.st-key-icon_rail button {
    width: 40px !important;
    height: 40px !important;
    min-width: 40px !important;
    min-height: 40px !important;
    padding: 0 !important;
    border-radius: 10px !important;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    color: #4B5563 !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    transition: background 0.15s ease, color 0.15s ease;
}
div.st-key-icon_rail button:hover {
    background: #F3F4F6 !important;
    color: #111827 !important;
}
div.st-key-icon_rail button[data-testid="stBaseButton-primary"],
div.st-key-icon_rail button[kind="primary"] {
    background: #EFF2F9 !important;
    color: #111827 !important;
}
div.st-key-icon_rail button[data-testid="stBaseButton-primary"]:hover,
div.st-key-icon_rail button[kind="primary"]:hover {
    background: #E5E9F5 !important;
}
div.st-key-icon_rail button [data-testid="stMarkdownContainer"] {
    display: none !important;
}
div.st-key-icon_rail button span[data-testid="stIconMaterial"] {
    font-size: 20px !important;
    margin: 0 !important;
}
.rail-divider {
    width: 28px;
    height: 1px;
    background: #ECEEF2;
    margin: 4px auto;
}

/* ---- Toggleable Sidebar Drawer ---- */
div.st-key-side_drawer {
    background: #FCFCFD !important;
    border: 1px solid #ECEEF2 !important;
    border-radius: 14px !important;
    padding: 0.9rem 0.85rem !important;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.03);
}
div.st-key-side_drawer button {
    justify-content: flex-start !important;
    text-align: left !important;
    border-radius: 9px !important;
    font-size: 0.83rem !important;
    border: 1px solid transparent !important;
    background: transparent !important;
    color: #374151 !important;
    padding: 0.38rem 0.55rem !important;
}
div.st-key-side_drawer button:hover {
    background: #F1F3F7 !important;
    border-color: #E5E7EB !important;
}
div.st-key-side_drawer button p {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}
div.st-key-drawer_new_btn button {
    background: #1F2937 !important;
    color: #FFFFFF !important;
    border-color: #1F2937 !important;
    justify-content: center !important;
    font-weight: 500 !important;
}
div.st-key-drawer_new_btn button:hover {
    background: #374151 !important;
    border-color: #374151 !important;
}

/* ---- Top utility bar ---- */
div.st-key-top_sidebar_toggle button {
    width: 36px !important;
    height: 36px !important;
    min-width: 36px !important;
    min-height: 36px !important;
    padding: 0 !important;
    border-radius: 10px !important;
    background: #FFFFFF !important;
    border: 1px solid #E6E8EC !important;
    color: #4B5563 !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03) !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
}
div.st-key-top_sidebar_toggle button:hover {
    background: #F3F4F6 !important;
    color: #111827 !important;
    border-color: #D5D9E2 !important;
}
div.st-key-top_sidebar_toggle button [data-testid="stMarkdownContainer"] {
    display: none !important;
}
div.st-key-top_sidebar_toggle button span[data-testid="stIconMaterial"] {
    font-size: 18px !important;
    margin: 0 !important;
}
.model-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    height: 36px;
    padding: 0 12px;
    border-radius: 10px;
    background: #FFFFFF;
    border: 1px solid #E6E8EC;
    color: #374151;
    font-size: 0.85rem;
    font-weight: 500;
    white-space: nowrap;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
}
.model-dot {
    width: 8px;
    height: 8px;
    border-radius: 999px;
    background: #6B7FD7;
}
div.st-key-blog_search_box label[data-testid="stWidgetLabel"] {
    display: none !important;
}
div.st-key-blog_search_box [data-testid="stTextInput"] {
    margin-bottom: 0 !important;
}
div.st-key-blog_search_box [data-baseweb="input"] {
    height: 36px !important;
    border-radius: 10px !important;
    border: 1px solid #E6E8EC !important;
    background: #FFFFFF !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.02);
}
div.st-key-blog_search_box input {
    font-size: 0.84rem !important;
    color: #374151 !important;
}

/* ---- Centered Hero ---- */
.home-spacer {
    height: 15vh;
}
.hero-wrap {
    text-align: center;
    margin: 0 0 1.65rem 0;
}
.hero-badge {
    width: 52px;
    height: 52px;
    margin: 0 auto 1rem auto;
    border-radius: 14px;
    background: #FFFFFF;
    border: 1px solid #E8EAF0;
    box-shadow: 0 6px 20px rgba(31, 41, 55, 0.06);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.35rem;
}
.hero-title {
    font-size: 1.95rem;
    font-weight: 600;
    color: #1F2937;
    line-height: 1.25;
    margin: 0;
}
.hero-subtitle {
    font-size: 1.6rem;
    font-weight: 500;
    color: #7A8291;
    line-height: 1.3;
    margin: 0.15rem 0 0 0;
}

/* ---- Rounded prompt composer (borderless inner textarea) ---- */
div.st-key-composer_box {
    background: #FFFFFF !important;
    border: 1px solid #E3E6EC !important;
    border-radius: 16px !important;
    padding: 0.75rem 0.95rem 0.6rem 0.95rem !important;
    box-shadow: 0 8px 28px rgba(15, 23, 42, 0.05);
    margin-top: 0.5rem;
}
div.st-key-composer_box label[data-testid="stWidgetLabel"] {
    display: none !important;
}
div.st-key-composer_box [data-testid="stTextAreaRootElement"],
div.st-key-composer_box [data-baseweb="textarea"],
div.st-key-composer_box [data-baseweb="base-input"],
div.st-key-composer_box textarea {
    border: none !important;
    border-color: transparent !important;
    outline: none !important;
    box-shadow: none !important;
    background: transparent !important;
    font-size: 0.95rem !important;
    padding-left: 0.1rem !important;
    padding-right: 0.1rem !important;
    resize: none;
}
div.st-key-composer_box [data-testid="stTextAreaRootElement"]:focus-within,
div.st-key-composer_box [data-baseweb="textarea"]:focus-within,
div.st-key-composer_box textarea:focus {
    border: none !important;
    box-shadow: none !important;
    outline: none !important;
}
div.st-key-generate_btn button {
    border-radius: 10px !important;
    background: #1F2937 !important;
    border: 1px solid #1F2937 !important;
    color: #FFFFFF !important;
    font-weight: 500 !important;
}
div.st-key-generate_btn button:hover {
    background: #374151 !important;
    border-color: #374151 !important;
}
</style>
"""

st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# -----------------------------
# Session State & Callbacks
# -----------------------------
st.session_state.setdefault("active_nav", "home")  # "home" | "output"
st.session_state.setdefault("drawer", None)        # None | "history" | "settings"
st.session_state.setdefault("topic_input", "")
st.session_state.setdefault("as_of_date", date.today())
st.session_state.setdefault("blog_search", "")
st.session_state.setdefault("last_out", None)
st.session_state.setdefault("logs", [])


def log(msg: str) -> None:
    st.session_state["logs"].append(msg)


def _new_blog() -> None:
    st.session_state["topic_input"] = ""
    st.session_state["blog_search"] = ""
    st.session_state["last_out"] = None
    st.session_state["active_nav"] = "home"
    st.session_state["drawer"] = None


def _set_nav(target: str) -> None:
    st.session_state["active_nav"] = target
    st.session_state["drawer"] = None


def _toggle_drawer(name: str) -> None:
    st.session_state["drawer"] = None if st.session_state["drawer"] == name else name


def _toggle_sidebar() -> None:
    st.session_state["drawer"] = "history" if st.session_state["drawer"] is None else None


def _load_past_blog(md_path: Path) -> None:
    md_text = read_md_file(md_path)
    title = extract_title_from_md(md_text, md_path.stem.replace("_", " ").title())
    st.session_state["last_out"] = {
        "topic": title,
        "mode": "saved",
        "needs_research": False,
        "queries": [],
        "evidence": [],
        "plan": None,
        "sections": [],
        "merged_md": md_text,
        "md_with_placeholders": md_text,
        "image_specs": [],
        "final": md_text,
    }
    st.session_state["blog_search"] = ""
    st.session_state["active_nav"] = "output"
    st.session_state["drawer"] = None


# -----------------------------
# Fixed Left Vertical Icon Rail
# -----------------------------
past_files = list_past_blogs()
past_meta: List[Tuple[Path, str]] = []
for _p in past_files[:50]:
    try:
        _title = extract_title_from_md(read_md_file(_p), _p.stem.replace("_", " ").title())
    except Exception:
        _title = _p.stem.replace("_", " ").title()
    past_meta.append((_p, _title))

nav = st.session_state["active_nav"]
drawer = st.session_state["drawer"]
drawer_open = drawer is not None

with st.container(key="icon_rail"):
    st.button("", icon=":material/add:", help="New blog", key="rail_new", on_click=_new_blog)
    st.markdown('<div class="rail-divider"></div>', unsafe_allow_html=True)
    st.button(
        "",
        icon=":material/chat_bubble:",
        help="Workspace",
        key="rail_home",
        type="primary" if (nav == "home" and not drawer_open) else "secondary",
        on_click=_set_nav,
        args=("home",),
    )
    st.button(
        "",
        icon=":material/history:",
        help="Past blogs",
        key="rail_history",
        type="primary" if drawer == "history" else "secondary",
        on_click=_toggle_drawer,
        args=("history",),
    )
    st.button(
        "",
        icon=":material/description:",
        help="Generated output",
        key="rail_output",
        type="primary" if (nav == "output" and not drawer_open) else "secondary",
        on_click=_set_nav,
        args=("output",),
    )
    st.button(
        "",
        icon=":material/settings:",
        help="Settings & model info",
        key="rail_settings",
        type="primary" if drawer == "settings" else "secondary",
        on_click=_toggle_drawer,
        args=("settings",),
    )


# -----------------------------
# Toggleable Sidebar Drawer + Main Workspace
# -----------------------------
if drawer_open:
    drawer_col, main_col = st.columns([0.29, 0.71], gap="large")
    with drawer_col:
        with st.container(border=True, key="side_drawer"):
            h_col, x_col = st.columns([0.8, 0.2], vertical_alignment="center")
            with h_col:
                st.markdown("**Past blogs**" if drawer == "history" else "**Settings**")
            with x_col:
                st.button("×", key="drawer_close", help="Close sidebar", on_click=_toggle_drawer, args=(drawer,))

            st.button(
                "＋  New Blog",
                key="drawer_new_btn",
                use_container_width=True,
                on_click=_new_blog,
            )
            st.divider()

            if drawer == "history":
                q = st.session_state.get("blog_search", "").strip().lower()
                filtered_meta = (
                    [(p, t) for p, t in past_meta if q in t.lower() or q in p.name.lower()]
                    if q
                    else past_meta
                )
                if not filtered_meta:
                    st.caption("No saved blogs found." if not q else "No matching blogs.")
                else:
                    for p, title in filtered_meta:
                        st.button(
                            title,
                            key=f"hist_{p.name}",
                            help=p.name,
                            use_container_width=True,
                            on_click=_load_past_blog,
                            args=(p,),
                        )
                st.divider()
                st.button(
                    "Settings & model info",
                    key="drawer_to_settings",
                    use_container_width=True,
                    on_click=_toggle_drawer,
                    args=("history",),
                ) if False else None
                if st.button("Settings", key="drawer_switch_settings", use_container_width=True):
                    st.session_state["drawer"] = "settings"
                    st.rerun()
            else:
                st.caption("LLM: `gemini-3.5-flash-lite`")
                st.caption("Search: `Tavily` (open_book 7d / hybrid 45d)")
                st.caption("Images: `Cloudflare FLUX.1 schnell`")
                st.divider()
                if st.button("View past blogs", key="drawer_switch_history", use_container_width=True):
                    st.session_state["drawer"] = "history"
                    st.rerun()
                st.button(
                    "Reset topic & workspace",
                    key="settings_reset",
                    use_container_width=True,
                    on_click=_new_blog,
                )
else:
    main_col = st.container()


with main_col:
    # Top utility bar with sidebar toggle button, model pill, and search
    if drawer_open:
        tb_toggle, tb_model, _, tb_search = st.columns([0.8, 4.4, 1.3, 3.5], vertical_alignment="center")
    else:
        tb_toggle, tb_model, _, tb_search = st.columns([0.6, 3.7, 2.9, 2.8], vertical_alignment="center")

    with tb_toggle:
        st.button(
            "",
            icon=":material/left_panel_close:" if drawer_open else ":material/left_panel_open:",
            help="Close sidebar" if drawer_open else "Open sidebar",
            key="top_sidebar_toggle",
            on_click=_toggle_sidebar,
        )
    with tb_model:
        st.markdown(
            '<div class="model-pill"><span class="model-dot"></span>Gemini 3.5 Flash-lite · FLUX.1</div>',
            unsafe_allow_html=True,
        )
    with tb_search:
        with st.container(key="blog_search_box"):
            st.text_input(
                "Search past blogs",
                key="blog_search",
                placeholder="Search past blogs...",
                label_visibility="collapsed",
            )

    # Inline search results when typing while sidebar drawer is closed
    search_q = st.session_state.get("blog_search", "").strip().lower()
    if search_q and drawer != "history":
        hits = [(p, t) for p, t in past_meta if search_q in t.lower() or search_q in p.name.lower()]
        with st.container(border=True):
            if not hits:
                st.caption("No matching past blogs.")
            else:
                st.caption(f"Matching past blogs ({len(hits)})")
                for p, title in hits[:5]:
                    st.button(
                        f"{title}  ·  {p.name}",
                        key=f"qhit_{p.name}",
                        use_container_width=True,
                        on_click=_load_past_blog,
                        args=(p,),
                    )

    show_home = nav == "home"

    # Centered Hero & vertically centered composer box
    if show_home:
        st.markdown(
            """
            <style>
            div.st-key-composer_box {
                max-width: 720px !important;
                margin-left: auto !important;
                margin-right: auto !important;
            }
            </style>
            <div class="home-spacer"></div>
            <div class="hero-wrap">
                <div class="hero-badge">✍️</div>
                <p class="hero-title">Hey, I'm BlogWriter AI.</p>
                <p class="hero-subtitle">How can I help you write today?</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Rounded prompt composer (centered in middle on home, compact above tabs on output)
    with st.container(border=True, key="composer_box"):
        topic = st.text_area(
            "Topic",
            key="topic_input",
            placeholder="How can I help you write today? Enter a blog topic...",
            height=96 if show_home else 64,
            label_visibility="collapsed",
        )
        c_meta, c_date, c_send = st.columns([5.1, 2.4, 1.5], vertical_alignment="center")
        with c_meta:
            st.caption(f"{len(past_files)} saved blog(s) · Use the top-left toggle to open the sidebar")
        with c_date:
            as_of = st.date_input("As-of date", key="as_of_date", label_visibility="collapsed")
        with c_send:
            run_btn = st.button("Generate ↑", key="generate_btn", type="primary", use_container_width=True)

    # Run graph
    if run_btn:
        if not topic.strip():
            st.warning("Please enter a blog topic.")
            st.stop()

        inputs: Dict[str, Any] = {
            "topic": topic.strip(),
            "mode": "",
            "needs_research": False,
            "queries": [],
            "max_results_per_query": 5,
            "evidence": [],
            "plan": None,
            "as_of": as_of.isoformat(),
            "recency_days": 7,
            "sections": [],
            "merged_md": "",
            "md_with_placeholders": "",
            "image_specs": [],
            "final": "",
        }

        status = st.status("Running graph…", expanded=True)
        progress_area = st.empty()

        current_state: Dict[str, Any] = dict(inputs)
        last_node = None
        log(f"--- Run started: {topic.strip()} ---")

        for kind, payload in try_stream(app, inputs):
            if kind in ("updates", "values"):
                node_name = None
                if kind == "updates" and isinstance(payload, dict) and len(payload) == 1:
                    node_name = next(iter(payload.keys()))
                if node_name and node_name != last_node:
                    status.write(f"➡️ Node: `{node_name}`")
                    last_node = node_name

                current_state = extract_latest_state(current_state, payload, kind)

                plan_val = current_state.get("plan")
                if hasattr(plan_val, "tasks"):
                    task_count = len(plan_val.tasks)
                elif isinstance(plan_val, dict):
                    task_count = len(plan_val.get("tasks", []))
                else:
                    task_count = None

                summary = {
                    "mode": current_state.get("mode"),
                    "needs_research": current_state.get("needs_research"),
                    "queries": current_state.get("queries", [])[:5] if isinstance(current_state.get("queries"), list) else [],
                    "evidence_count": len(current_state.get("evidence", []) or []),
                    "tasks": task_count,
                    "images": len(current_state.get("image_specs", []) or []),
                    "sections_done": len(current_state.get("sections", []) or []),
                }
                progress_area.json(summary)
                log(f"[{kind}] {json.dumps(payload, default=str)[:1200]}")

        st.session_state["last_out"] = current_state
        st.session_state["active_nav"] = "output"
        st.session_state["drawer"] = None
        status.update(label="✅ Done", state="complete", expanded=False)
        log("[final] received final state")
        st.rerun()

    # Render output tabs when viewing a generated or loaded blog
    out = st.session_state.get("last_out")
    if not show_home:
        if out:
            st.markdown("")
            tab_plan, tab_evidence, tab_preview, tab_images, tab_logs = st.tabs(
                ["🧩 Plan", "🔎 Evidence", "📝 Markdown Preview", "🖼️ Images", "🧾 Logs"]
            )

            with tab_plan:
                st.subheader("Plan")
                plan_obj = out.get("plan")
                if not plan_obj:
                    st.info("No plan found in output.")
                else:
                    if hasattr(plan_obj, "model_dump"):
                        plan_dict = plan_obj.model_dump()
                    elif isinstance(plan_obj, dict):
                        plan_dict = plan_obj
                    else:
                        plan_dict = json.loads(json.dumps(plan_obj, default=str))

                    st.write("**Title:**", plan_dict.get("blog_title"))
                    cols = st.columns(3)
                    cols[0].write("**Audience:** " + str(plan_dict.get("audience")))
                    cols[1].write("**Tone:** " + str(plan_dict.get("tone")))
                    cols[2].write("**Blog kind:** " + str(plan_dict.get("blog_kind", "")))

                    tasks = plan_dict.get("tasks", [])
                    if tasks:
                        df = pd.DataFrame(
                            [
                                {
                                    "id": t.get("id"),
                                    "title": t.get("title"),
                                    "target_words": t.get("target_words"),
                                    "requires_research": t.get("requires_research"),
                                    "requires_citations": t.get("requires_citations"),
                                    "requires_code": t.get("requires_code"),
                                    "tags": ", ".join(t.get("tags") or []),
                                }
                                for t in tasks
                            ]
                        ).sort_values("id")
                        st.dataframe(df, use_container_width=True, hide_index=True)

                        with st.expander("Task details"):
                            st.json(tasks)

            with tab_evidence:
                st.subheader("Evidence")
                evidence = out.get("evidence") or []
                if not evidence:
                    st.info("No evidence returned (maybe closed_book mode or no Tavily key/results).")
                else:
                    rows = []
                    for e in evidence:
                        if hasattr(e, "model_dump"):
                            e = e.model_dump()
                        rows.append(
                            {
                                "title": e.get("title"),
                                "published_at": e.get("published_at"),
                                "source": e.get("source"),
                                "url": e.get("url"),
                            }
                        )
                    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            with tab_preview:
                st.subheader("Markdown Preview")
                final_md = out.get("final") or ""
                if not final_md:
                    st.warning("No final markdown found.")
                else:
                    render_markdown_with_local_images(final_md)

                    plan_obj = out.get("plan")
                    if hasattr(plan_obj, "blog_title"):
                        blog_title = plan_obj.blog_title
                    elif isinstance(plan_obj, dict):
                        blog_title = plan_obj.get("blog_title", "blog")
                    else:
                        blog_title = extract_title_from_md(final_md, "blog")

                    md_filename = f"{safe_slug(blog_title)}.md"
                    st.download_button(
                        "⬇️ Download Markdown",
                        data=final_md.encode("utf-8"),
                        file_name=md_filename,
                        mime="text/markdown",
                    )

                    bundle = bundle_zip(final_md, md_filename, Path("images"))
                    st.download_button(
                        "📦 Download Bundle (MD + images)",
                        data=bundle,
                        file_name=f"{safe_slug(blog_title)}_bundle.zip",
                        mime="application/zip",
                    )

            with tab_images:
                st.subheader("Images")
                specs = out.get("image_specs") or []
                images_dir = Path("images")

                if not specs and not images_dir.exists():
                    st.info("No images generated for this blog.")
                else:
                    if specs:
                        st.write("**Image plan:**")
                        st.json(specs)

                    if images_dir.exists():
                        files = [p for p in images_dir.iterdir() if p.is_file()]
                        if not files:
                            st.warning("images/ exists but is empty.")
                        else:
                            for p in sorted(files):
                                st.image(str(p), caption=p.name, use_container_width=True)

                        z = images_zip(images_dir)
                        if z:
                            st.download_button(
                                "⬇️ Download Images (zip)",
                                data=z,
                                file_name="images.zip",
                                mime="application/zip",
                            )

            with tab_logs:
                st.subheader("Logs")
                st.text_area(
                    "Event log",
                    value="\n\n".join(st.session_state["logs"][-80:]),
                    height=520,
                )
        else:
            st.info("No generated blog yet. Enter a topic above or click the sidebar toggle to load a saved post.")