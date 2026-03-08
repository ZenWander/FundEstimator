from datetime import datetime
import html
from pathlib import Path
from typing import Dict, List

import pandas as pd
import streamlit as st
from streamlit_echarts import JsCode, st_echarts
from streamlit_autorefresh import st_autorefresh

from utils import (
    find_fund_candidates,
    get_fund_detail,
    get_fund_estimate_change,
    get_fund_name_by_code,
    get_fund_type_by_code,
    get_fund_yesterday_change,
    load_funds,
    normalize_fund_code,
    save_funds,
)
from quote_helpers import (
    LUNCH_END,
    LUNCH_START,
    TRADING_END,
    TRADING_START,
    close_date_for,
    date_label_from,
    in_window,
    is_lunch_break,
    load_json,
    load_json_if_fresh,
    previous_trade_date_label,
    save_json,
)

DATA_PATH = Path("funds.json")
SNAPSHOT_PATH = Path("snapshot.json")
LIVE_CACHE_PATH = Path("live_cache.json")
REFRESH_INTERVAL_MS = 60_000  # 交易时段每分钟刷新一次

st.set_page_config(
    page_title="中国场外基金实时净值估算器",
    layout="wide",
)

st.markdown(
    """
    <style>
    :root {
      color-scheme: light dark;
      --app-bg: #f6f7fb;
      --app-bg-2: #ffffff;
      --app-text: #0f172a;
      --app-muted: #64748b;
      --app-border: rgba(15, 23, 42, 0.12);
      --app-accent: #2563eb;
      --app-pos: #e11d48;
      --app-neg: #16a34a;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        --app-bg: #0b0f14;
        --app-bg-2: #0f1620;
        --app-text: #e5e7eb;
        --app-muted: #9ca3af;
        --app-border: rgba(229, 231, 235, 0.16);
        --app-accent: #60a5fa;
        --app-pos: #fb7185;
        --app-neg: #34d399;
      }
    }

    html, body, [data-testid="stAppViewContainer"] {
      background: var(--app-bg);
      color: var(--app-text);
    }

    [data-testid="stHeader"], [data-testid="stToolbar"] {
      background: var(--app-bg);
      color: var(--app-text);
    }

    [data-testid="stSidebar"] {
      background: var(--app-bg-2);
      color: var(--app-text);
      border-right: 1px solid var(--app-border);
    }

    [data-testid="stMarkdownContainer"], .stText, .stCaption {
      color: var(--app-text);
    }

    a {
      color: var(--app-accent);
    }

    .stTabs [data-baseweb="tab-list"] {
      background: var(--app-bg-2);
      border-bottom: 1px solid var(--app-border);
    }

    .stTabs [data-baseweb="tab"] {
      color: var(--app-text);
    }

    .stTabs [aria-selected="true"] {
      color: var(--app-accent);
    }

    .stTextInput input, textarea, select, .stNumberInput input {
      background: var(--app-bg-2);
      color: var(--app-text);
      border-color: var(--app-border);
    }

    button, [data-baseweb="button"] {
      border-color: var(--app-border);
    }

    [data-testid="stAlert"] {
      border-color: var(--app-border);
    }

    .fund-mobile-card {
      position: relative;
      overflow: hidden;
      margin: 0 0 0.8rem 0;
      padding: 1rem 1rem 0.9rem;
      border: 1px solid var(--app-border);
      border-radius: 22px;
      background:
        radial-gradient(circle at top right, rgba(37, 99, 235, 0.16), transparent 34%),
        linear-gradient(180deg, rgba(255,255,255,0.92), rgba(248,250,252,0.94));
      box-shadow: 0 18px 42px rgba(15, 23, 42, 0.08);
    }

    @media (prefers-color-scheme: dark) {
      .fund-mobile-card {
        background:
          radial-gradient(circle at top right, rgba(96, 165, 250, 0.2), transparent 36%),
          linear-gradient(180deg, rgba(15,22,32,0.98), rgba(12,18,28,0.96));
        box-shadow: 0 18px 42px rgba(2, 6, 23, 0.42);
      }
    }

    .fund-mobile-card.selected {
      border-color: rgba(37, 99, 235, 0.38);
      box-shadow: 0 20px 48px rgba(37, 99, 235, 0.16);
    }

    .fund-card-top {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 0.8rem;
      margin-bottom: 0.9rem;
    }

    .fund-card-title {
      font-size: 1rem;
      font-weight: 700;
      line-height: 1.35;
      color: var(--app-text);
    }

    .fund-card-sub {
      margin-top: 0.28rem;
      font-size: 0.8rem;
      color: var(--app-muted);
    }

    .fund-selection-badge {
      padding: 0.28rem 0.7rem;
      border-radius: 999px;
      font-size: 0.72rem;
      font-weight: 700;
      color: var(--app-accent);
      background: rgba(37, 99, 235, 0.12);
      white-space: nowrap;
    }

    .fund-metrics-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.7rem;
    }

    .fund-metric-card {
      padding: 0.8rem 0.85rem;
      border-radius: 18px;
      background: rgba(255, 255, 255, 0.82);
      border: 1px solid rgba(148, 163, 184, 0.18);
      backdrop-filter: blur(8px);
    }

    .fund-metric-card.estimate {
      background: linear-gradient(180deg, rgba(37, 99, 235, 0.12), rgba(37, 99, 235, 0.03));
      border-color: rgba(37, 99, 235, 0.22);
    }

    .fund-metric-card.actual {
      background: linear-gradient(180deg, rgba(15, 23, 42, 0.06), rgba(15, 23, 42, 0.02));
      border-color: rgba(15, 23, 42, 0.12);
    }

    @media (prefers-color-scheme: dark) {
      .fund-metric-card {
        background: rgba(15, 23, 42, 0.72);
        border-color: rgba(148, 163, 184, 0.16);
      }

      .fund-metric-card.estimate {
        background: linear-gradient(180deg, rgba(96, 165, 250, 0.2), rgba(96, 165, 250, 0.05));
        border-color: rgba(96, 165, 250, 0.26);
      }

      .fund-metric-card.actual {
        background: linear-gradient(180deg, rgba(148, 163, 184, 0.12), rgba(148, 163, 184, 0.04));
        border-color: rgba(148, 163, 184, 0.16);
      }
    }

    .fund-metric-chip {
      display: inline-flex;
      align-items: center;
      margin-bottom: 0.5rem;
      padding: 0.22rem 0.55rem;
      border-radius: 999px;
      font-size: 0.68rem;
      font-weight: 800;
      letter-spacing: 0.02em;
    }

    .fund-metric-chip.estimate {
      color: #1d4ed8;
      background: rgba(37, 99, 235, 0.12);
    }

    .fund-metric-chip.actual {
      color: #475569;
      background: rgba(148, 163, 184, 0.18);
    }

    @media (prefers-color-scheme: dark) {
      .fund-metric-chip.estimate {
        color: #93c5fd;
        background: rgba(96, 165, 250, 0.16);
      }

      .fund-metric-chip.actual {
        color: #cbd5e1;
        background: rgba(148, 163, 184, 0.16);
      }
    }

    .fund-metric-label {
      font-size: 0.76rem;
      font-weight: 700;
      color: var(--app-muted);
    }

    .fund-metric-hint {
      margin-top: 0.26rem;
      font-size: 0.72rem;
      line-height: 1.45;
      color: var(--app-muted);
    }

    .fund-metric-date {
      margin-top: 0.35rem;
      font-size: 0.72rem;
      color: var(--app-muted);
    }

    .fund-metric-value {
      margin-top: 0.45rem;
      font-size: 1.2rem;
      font-weight: 800;
      letter-spacing: -0.02em;
      color: var(--app-text);
    }

    .fund-metric-value.pos {
      color: var(--app-pos);
    }

    .fund-metric-value.neg {
      color: var(--app-neg);
    }

    .fund-metric-value.zero,
    .fund-metric-value.na {
      color: var(--app-muted);
    }

    .detail-shell {
      margin-top: 0.55rem;
      padding: 1.05rem;
      border-radius: 24px;
      border: 1px solid var(--app-border);
      background:
        radial-gradient(circle at top left, rgba(37, 99, 235, 0.12), transparent 32%),
        linear-gradient(180deg, rgba(255,255,255,0.96), rgba(248,250,252,0.98));
      box-shadow: 0 22px 48px rgba(15, 23, 42, 0.08);
    }

    @media (prefers-color-scheme: dark) {
      .detail-shell {
        background:
          radial-gradient(circle at top left, rgba(96, 165, 250, 0.18), transparent 36%),
          linear-gradient(180deg, rgba(15,22,32,0.98), rgba(12,18,28,0.98));
        box-shadow: 0 22px 48px rgba(2, 6, 23, 0.42);
      }
    }

    .detail-kicker {
      display: inline-flex;
      align-items: center;
      gap: 0.35rem;
      padding: 0.3rem 0.68rem;
      border-radius: 999px;
      font-size: 0.72rem;
      font-weight: 700;
      color: var(--app-accent);
      background: rgba(37, 99, 235, 0.12);
    }

    .detail-title {
      margin-top: 0.8rem;
      font-size: 1.2rem;
      font-weight: 800;
      line-height: 1.3;
      color: var(--app-text);
    }

    .detail-subtitle {
      margin-top: 0.35rem;
      font-size: 0.82rem;
      color: var(--app-muted);
    }

    .trend-summary {
      display: inline-flex;
      align-items: center;
      gap: 0.55rem;
      margin-top: 0.9rem;
      padding: 0.55rem 0.8rem;
      border-radius: 18px;
      background: rgba(15, 23, 42, 0.04);
    }

    @media (prefers-color-scheme: dark) {
      .trend-summary {
        background: rgba(255, 255, 255, 0.06);
      }
    }

    .trend-summary-label {
      font-size: 0.76rem;
      color: var(--app-muted);
    }

    .trend-summary-value {
      font-size: 1.08rem;
      font-weight: 800;
      letter-spacing: -0.02em;
    }

    .trend-summary-value.pos {
      color: var(--app-pos);
    }

    .trend-summary-value.neg {
      color: var(--app-neg);
    }

    .trend-summary-value.zero,
    .trend-summary-value.na {
      color: var(--app-muted);
    }

    .detail-section-title {
      margin: 1.05rem 0 0.75rem;
      font-size: 0.92rem;
      font-weight: 800;
      color: var(--app-text);
    }

    .detail-info-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.65rem;
    }

    .detail-info-card {
      padding: 0.78rem 0.82rem;
      border-radius: 18px;
      border: 1px solid var(--app-border);
      background: rgba(255, 255, 255, 0.72);
    }

    @media (prefers-color-scheme: dark) {
      .detail-info-card {
        background: rgba(15, 23, 42, 0.56);
      }
    }

    .detail-info-label {
      font-size: 0.74rem;
      color: var(--app-muted);
    }

    .detail-info-value {
      margin-top: 0.42rem;
      font-size: 0.92rem;
      font-weight: 700;
      line-height: 1.45;
      color: var(--app-text);
      word-break: break-word;
    }

    .detail-copy-block {
      padding: 0.9rem;
      border-radius: 18px;
      border: 1px solid var(--app-border);
      background: rgba(255, 255, 255, 0.72);
      color: var(--app-text);
      line-height: 1.65;
    }

    @media (prefers-color-scheme: dark) {
      .detail-copy-block {
        background: rgba(15, 23, 42, 0.56);
      }
    }

    .holdings-guide {
      margin: 0 0 1rem 0;
      padding: 0.95rem 1rem;
      border-radius: 22px;
      border: 1px solid var(--app-border);
      background:
        radial-gradient(circle at top right, rgba(37, 99, 235, 0.08), transparent 30%),
        linear-gradient(180deg, rgba(255,255,255,0.96), rgba(248,250,252,0.98));
      box-shadow: 0 16px 40px rgba(15, 23, 42, 0.05);
    }

    @media (prefers-color-scheme: dark) {
      .holdings-guide {
        background:
          radial-gradient(circle at top right, rgba(96, 165, 250, 0.12), transparent 34%),
          linear-gradient(180deg, rgba(15,22,32,0.98), rgba(12,18,28,0.96));
        box-shadow: 0 16px 40px rgba(2, 6, 23, 0.28);
      }
    }

    .holdings-guide-title {
      font-size: 0.86rem;
      font-weight: 800;
      color: var(--app-text);
    }

    .holdings-guide-row {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.72rem;
      margin-top: 0.8rem;
    }

    .holdings-guide-item {
      padding: 0.8rem 0.86rem;
      border-radius: 18px;
      border: 1px solid var(--app-border);
      background: rgba(255, 255, 255, 0.78);
    }

    @media (prefers-color-scheme: dark) {
      .holdings-guide-item {
        background: rgba(15, 23, 42, 0.62);
      }
    }

    .holdings-guide-item strong {
      display: block;
      font-size: 0.8rem;
      color: var(--app-text);
    }

    .holdings-guide-item span {
      display: block;
      margin-top: 0.35rem;
      font-size: 0.73rem;
      line-height: 1.5;
      color: var(--app-muted);
    }

    @media (max-width: 640px) {
      .fund-mobile-card,
      .detail-shell {
        border-radius: 20px;
      }

      .fund-metrics-grid,
      .detail-info-grid,
      .holdings-guide-row {
        grid-template-columns: 1fr;
      }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

now = datetime.now()
date_label = now.strftime("%m-%d")

yesterday_label = previous_trade_date_label(now)

# 十大持仓估算已移除，仅保留三方估算和实际涨幅
estimate_label = "三方估算"
fund_label = "实际涨幅"

st.title("净值估算器")
st.caption("仅供参考，不构成投资建议。数据来源于公开接口。点击下方基金卡片可查看详细信息。")

# 添加强制刷新按钮
col1, col2, col3 = st.columns([3, 1, 1])
with col1:
    st.write(f"当前时间: {now.strftime('%Y-%m-%d %H:%M:%S')}")
with col2:
    if st.button("强制刷新数据", use_container_width=True):
        st.session_state["force_refresh_once"] = True
        st.rerun()
with col3:
    if st.button("清除缓存", use_container_width=True):
        LIVE_CACHE_PATH.unlink(missing_ok=True)
        SNAPSHOT_PATH.unlink(missing_ok=True)
        st.success("缓存已清除，请刷新页面")
        st.rerun()

auto_refresh = in_window(TRADING_START, LUNCH_START, now.time()) or in_window(
    LUNCH_END, TRADING_END, now.time()
)
market_hours = TRADING_START <= now.time() <= TRADING_END
in_lunch = is_lunch_break(now)
force_refresh_once = st.session_state.get("force_refresh_once", False)
should_live_fetch = (not in_lunch) and (market_hours or force_refresh_once)


def _rows_cover_funds(rows: list, fund_codes: set) -> bool:
    if not rows:
        return False
    row_codes = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = row.get("代码") or row.get("基金代码")
        if not code:
            continue
        row_codes.add(str(code).zfill(6))
    if not row_codes:
        return False
    return fund_codes.issubset(row_codes)


refresh_count = None
if auto_refresh:
    refresh_count = st_autorefresh(interval=REFRESH_INTERVAL_MS, key="auto_refresh")

funds = load_funds(DATA_PATH)

name_cache: Dict[str, str] = {}
type_cache: Dict[str, str] = {}


def _get_name_cached(code: str) -> str:
    if code in name_cache:
        return name_cache[code]
    name = get_fund_name_by_code(code)
    name_cache[code] = name
    return name


def _get_type_cached(code: str) -> str:
    if code in type_cache:
        return type_cache[code]
    fund_type = get_fund_type_by_code(code)
    type_cache[code] = fund_type
    return fund_type


has_cache = LIVE_CACHE_PATH.exists() or SNAPSHOT_PATH.exists()
prefer_cache = (
    refresh_count == 0
    and has_cache
    and not st.session_state.get("force_refresh_once")
    and not st.session_state.get("just_added_fund")
)
if (
    funds
    and not st.session_state.get("force_refresh_once")
    and not LIVE_CACHE_PATH.exists()
    and not SNAPSHOT_PATH.exists()
):
    st.session_state["force_refresh_once"] = True
    force_refresh_once = True
    should_live_fetch = (not in_lunch) and (market_hours or force_refresh_once)

tab_holdings, tab_manage = st.tabs(["持有", "管理"])

with tab_manage:
    st.subheader("管理")
    st.caption("搜索添加基金，指数/ETF类请设置参考场内ETF。")
    col_search, col_add, col_refresh = st.columns([6, 2, 2])
    with col_search:
        code_input = st.text_input(
            "输入基金代码或名称",
            value="",
            max_chars=32,
            label_visibility="collapsed",
            key="manage_search_input",
        )
    with col_add:
        add_clicked = st.button("添加", use_container_width=True, key="manage_add_btn")
    with col_refresh:
        refresh_clicked = st.button(
            "刷新信息", use_container_width=True, key="manage_refresh_btn"
        )

    selected_code = ""
    candidates = []
    if code_input:
        code = normalize_fund_code(code_input)
        if code:
            selected_code = code
        else:
            if len(code_input.strip()) >= 2:
                try:
                    candidates = find_fund_candidates(code_input)
                except Exception as exc:
                    st.warning(f"基金名称搜索失败：{exc}")
                if candidates:
                    options = [
                        f"{item['code']}  {item['name']}  {item.get('type', '')}"
                        for item in candidates
                    ]
                    choice = st.selectbox("匹配基金", options=options)
                    selected_code = choice.split()[0]
                else:
                    st.caption("未找到匹配基金，请尝试更完整的名称")
            else:
                st.caption("请输入至少2个字符进行名称搜索")

    if add_clicked:
        code = selected_code
        if not code:
            st.error("请输入有效基金代码或名称")
        else:
            try:
                name = _get_name_cached(code) or code
                fund_type = _get_type_cached(code)

                funds[code] = {
                    "name": name,
                    "type": fund_type,
                    "update_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                save_funds(DATA_PATH, funds)
                # 设置标志，强制持有页面重新获取数据（跳过缓存）
                st.session_state["force_refresh_once"] = True
                st.session_state["just_added_fund"] = True
                st.success(f"已添加：{name} ({code})")
                st.rerun()
            except Exception as exc:
                st.error(f"添加失败：{exc}")

    if refresh_clicked:
        if not funds:
            st.info("暂无基金可刷新")
        else:
            refreshed = 0
            for code in list(funds.keys()):
                try:
                    name = _get_name_cached(code) or code
                    fund_type = _get_type_cached(code)

                    funds[code] = {
                        "name": name,
                        "type": fund_type,
                        "update_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    }
                    refreshed += 1
                except Exception as exc:
                    st.warning(f"{code} 刷新失败：{exc}")
            save_funds(DATA_PATH, funds)
            st.success(f"已刷新 {refreshed} 只基金")
            st.session_state["force_refresh_once"] = True
            st.rerun()

    st.subheader("已添加")
    updated_name = False
    if not funds:
        st.caption("暂无基金")
    else:
        edit_code = st.session_state.get("manage_edit_code", "")
        for code, info in list(funds.items()):
            name = info.get("name", "") or code
            fund_type = info.get("type", "")

            name_text = name or ""
            is_index_like = (
                "指数" in (fund_type or "")
                or "指数" in name_text
                or "ETF" in name_text.upper()
                or "ETF" in (fund_type or "").upper()
                or "联接" in name_text
                or "联结" in name_text
                or "联接" in (fund_type or "")
                or "联结" in (fund_type or "")
            )
            tag = "指数/ETF" if is_index_like else "普通基金"

            row = st.container()
            with row:
                col_left, col_mid, col_right = st.columns([6, 2, 2])
                with col_left:
                    st.markdown(f"**{name or code}**")
                    st.caption(f"{code} · {tag}")
                with col_mid:
                    if is_index_like:
                        if st.button(
                            "设置参考ETF", key=f"set_{code}", use_container_width=True
                        ):
                            st.session_state["manage_edit_code"] = code
                            st.rerun()
                with col_right:
                    if st.button("删除", key=f"del_{code}", use_container_width=True):
                        funds.pop(code, None)
                        save_funds(DATA_PATH, funds)
                        if st.session_state.get("manage_edit_code") == code:
                            st.session_state["manage_edit_code"] = ""
                        # 设置标志，强制持有页面重新获取数据
                        st.session_state["force_refresh_once"] = True
                        st.session_state["just_added_fund"] = True
                        st.rerun()


if not funds:
    st.info("请在左侧添加基金代码以开始估算。")
    st.stop()

# 十大持仓估算已移除，仅保留三方估算和实际涨幅
quotes: Dict[str, Dict] = {}
rows = []
warnings = []
funds_dirty = False

if prefer_cache:
    cache = load_json_if_fresh(LIVE_CACHE_PATH, max_age_minutes=10)
    if cache and cache.get("rows"):
        rows = cache.get("rows", [])
        date_label = date_label_from(cache.get("time"), now)
    else:
        snapshot = load_json(SNAPSHOT_PATH)
        if snapshot and snapshot.get("rows"):
            rows = snapshot.get("rows", [])
            date_label = date_label_from(str(snapshot.get("date", "")), now)
        else:
            prefer_cache = False

if should_live_fetch and not prefer_cache:
    calc_time = now.strftime("%Y-%m-%d %H:%M:%S")
    date_label = date_label_from(calc_time, now)
    for code, info in funds.items():
        name = info.get("name", "") or _get_name_cached(code) or code
        fund_type = info.get("type", "") or _get_type_cached(code)

        # 第三方估算（东方财富）
        third_party_est = get_fund_estimate_change(code, now.date().isoformat())

        # 昨日实际涨幅
        yesterday_change = get_fund_yesterday_change(code, now.date().isoformat())

        rows.append(
            {
                "名称": name,
                "代码": code,
                estimate_label: third_party_est,
                fund_label: yesterday_change,
            }
        )

    if rows:
        save_json(LIVE_CACHE_PATH, {"time": calc_time, "rows": rows})
    if funds_dirty:
        save_funds(DATA_PATH, funds)

    snapshot = load_json(SNAPSHOT_PATH)
    if now.time() >= TRADING_END:
        close_date = close_date_for(now)
        close_time_str = f"{close_date} 15:00:00"
        if not snapshot or snapshot.get("date") != str(close_date):
            snapshot_rows = []
            for row in rows:
                row_copy = dict(row)
                snapshot_rows.append(row_copy)
            save_json(
                SNAPSHOT_PATH,
                {"date": str(close_date), "time": "15:00:00", "rows": snapshot_rows},
            )
elif in_lunch:
    cache = load_json_if_fresh(LIVE_CACHE_PATH, max_age_minutes=10)
    if cache and cache.get("rows"):
        rows = cache.get("rows", [])
        date_label = date_label_from(cache.get("time"), now)
    else:
        st.info("午休时段无可用缓存，请在 11:30 前刷新获取估算值。")
else:
    close_date = close_date_for(now)
    close_time_str = f"{close_date} 15:00:00"
    snapshot = load_json(SNAPSHOT_PATH)

    if snapshot and snapshot.get("date") == str(close_date):
        rows = snapshot.get("rows", [])
        date_label = date_label_from(str(snapshot.get("date", "")), now)
    else:
        for code, info in funds.items():
            name = info.get("name", "") or _get_name_cached(code) or code
            fund_type = info.get("type", "") or _get_type_cached(code)

            # 第三方估算（东方财富）
            third_party_est = get_fund_estimate_change(code, now.date().isoformat())

            # 昨日实际涨幅
            yesterday_change = get_fund_yesterday_change(code, now.date().isoformat())

            rows.append(
                {
                    "名称": name,
                    "代码": code,
                    estimate_label: third_party_est,
                    fund_label: yesterday_change,
                }
            )
        save_json(
            SNAPSHOT_PATH,
            {"date": str(close_date), "time": "15:00:00", "rows": rows},
        )
        if funds_dirty:
            save_funds(DATA_PATH, funds)

result_df = pd.DataFrame(rows)
estimate_col = estimate_label
fund_col = fund_label

# 兼容旧列名重命名
if "基金名称" in result_df.columns and "名称" not in result_df.columns:
    result_df = result_df.rename(columns={"基金名称": "名称"})
if "基金代码" in result_df.columns and "代码" not in result_df.columns:
    result_df = result_df.rename(columns={"基金代码": "代码"})
if "估算涨幅" in result_df.columns and estimate_col not in result_df.columns:
    result_df = result_df.rename(columns={"估算涨幅": estimate_col})
if "估算涨幅(%)" in result_df.columns and estimate_col not in result_df.columns:
    result_df = result_df.rename(columns={"估算涨幅(%)": estimate_col})
if "基金涨幅" in result_df.columns and fund_col not in result_df.columns:
    result_df = result_df.rename(columns={"基金涨幅": fund_col})
if "基金涨幅(%)" in result_df.columns and fund_col not in result_df.columns:
    result_df = result_df.rename(columns={"基金涨幅(%)": fund_col})
if "估算时间" in result_df.columns:
    result_df = result_df.drop(columns=["估算时间"])

# 兼容 API 格式（third_party_estimate, yesterday）
if "estimate" in result_df.columns and estimate_col not in result_df.columns:
    result_df = result_df.rename(columns={"estimate": estimate_col})
if (
    "third_party_estimate" in result_df.columns
    and estimate_col not in result_df.columns
):
    result_df = result_df.rename(columns={"third_party_estimate": estimate_col})
if "yesterday" in result_df.columns and fund_col not in result_df.columns:
    result_df = result_df.rename(columns={"yesterday": fund_col})

# 确保所有列都存在
if estimate_col not in result_df.columns:
    result_df[estimate_col] = None
if fund_col not in result_df.columns:
    result_df[fund_col] = None


def _format_change(val):
    try:
        num = float(val)
    except Exception:
        return "-", "na"
    if num > 0:
        return f"{num:+.2f}%", "pos"
    if num < 0:
        return f"{num:+.2f}%", "neg"
    return f"{num:+.2f}%", "zero"


def _safe_float(val) -> float | None:
    try:
        if val in (None, "", "-", "--"):
            return None
        return float(val)
    except Exception:
        return None


def _display_text(val, fallback: str = "--") -> str:
    if val is None:
        return fallback
    text = str(val).strip()
    if not text or text.lower() == "nan":
        return fallback
    return text


def _escape_text(val, fallback: str = "--") -> str:
    return html.escape(_display_text(val, fallback))


@st.cache_data(ttl=300, show_spinner=False)
def _get_fund_detail_cached(code: str) -> Dict | None:
    return get_fund_detail(code)


def _trend_style_cls(start_val: float | None, end_val: float | None) -> str:
    if start_val is None or end_val is None:
        return "na"
    if end_val > start_val:
        return "pos"
    if end_val < start_val:
        return "neg"
    return "zero"


def _render_detail_info_grid(items: List[tuple[str, str]]) -> None:
    cards = []
    for label, value in items:
        text = _display_text(value)
        if text == "--" or text == "---（每年）":
            continue
        cards.append(
            "<div class='detail-info-card'>"
            f"<div class='detail-info-label'>{html.escape(label)}</div>"
            f"<div class='detail-info-value'>{html.escape(text)}</div>"
            "</div>"
        )
    if cards:
        st.markdown(
            f"<div class='detail-info-grid'>{''.join(cards)}</div>",
            unsafe_allow_html=True,
        )


def _build_nav_trend_option(trend_rows: List[Dict], period_label: str) -> Dict | None:
    points = []
    for item in trend_rows:
        nav = _safe_float(item.get("nav"))
        date = _display_text(item.get("date"), "")
        if nav is None or not date:
            continue
        points.append((date, nav))

    if len(points) < 2:
        return None

    dates = [item[0][5:] if len(item[0]) >= 10 else item[0] for item in points]
    values = [item[1] for item in points]

    start_val = values[0]
    end_val = values[-1]
    trend_cls = _trend_style_cls(start_val, end_val)
    if trend_cls == "neg":
        line_color = "#16a34a"
        area_top = "rgba(22, 163, 74, 0.26)"
        area_bottom = "rgba(22, 163, 74, 0.02)"
    else:
        line_color = "#e11d48"
        area_top = "rgba(225, 29, 72, 0.28)"
        area_bottom = "rgba(225, 29, 72, 0.02)"

    value_min = min(values)
    value_max = max(values)
    span = value_max - value_min
    padding = max(span * 0.14, max(abs(value_max), abs(value_min), 1) * 0.0035)

    return {
        "animation": True,
        "animationDuration": 420,
        "color": [line_color],
        "grid": {"left": 16, "right": 16, "top": 28, "bottom": 18, "containLabel": True},
        "tooltip": {
            "trigger": "axis",
            "borderWidth": 0,
            "backgroundColor": "rgba(15, 23, 42, 0.92)",
            "textStyle": {"color": "#f8fafc"},
            "padding": [10, 12],
            "formatter": JsCode(
                """
                function(params) {
                  const point = Array.isArray(params) ? params[0] : params;
                  const value = Number(point.value);
                  const valueText = Number.isFinite(value) ? value.toFixed(4) : "--";
                  return `
                    <div style="min-width:112px;">
                      <div style="font-size:12px;color:rgba(248,250,252,0.72);margin-bottom:6px;">${point.axisValue}</div>
                      <div style="display:flex;align-items:center;gap:8px;">
                        <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${point.color};"></span>
                        <span style="font-size:13px;">单位净值</span>
                      </div>
                      <div style="margin-top:6px;font-size:18px;font-weight:800;">${valueText}</div>
                    </div>
                  `;
                }
                """
            ),
            "axisPointer": {
                "type": "line",
                "lineStyle": {"color": line_color, "opacity": 0.22, "width": 1},
            },
        },
        "xAxis": {
            "type": "category",
            "boundaryGap": False,
            "data": dates,
            "axisLine": {"show": False},
            "axisTick": {"show": False},
            "axisLabel": {"color": "#94a3b8", "fontSize": 11, "margin": 12},
        },
        "yAxis": {
            "type": "value",
            "scale": True,
            "min": round(value_min - padding, 4),
            "max": round(value_max + padding, 4),
            "splitNumber": 4,
            "axisLabel": {
                "color": "#94a3b8",
                "fontSize": 11,
                "formatter": JsCode("function(value) { return Number(value).toFixed(4); }"),
            },
            "splitLine": {"lineStyle": {"color": "rgba(148, 163, 184, 0.12)", "type": "dashed"}},
        },
        "dataZoom": [
            {
                "type": "inside",
                "zoomOnMouseWheel": False,
                "moveOnMouseMove": True,
                "moveOnMouseWheel": True,
                "preventDefaultMouseMove": True,
            }
        ],
        "series": [
            {
                "name": f"{period_label}单位净值",
                "type": "line",
                "smooth": True,
                "showSymbol": False,
                "symbol": "circle",
                "symbolSize": 7,
                "lineStyle": {"width": 3, "color": line_color},
                "itemStyle": {"color": line_color},
                "areaStyle": {
                    "color": {
                        "type": "linear",
                        "x": 0,
                        "y": 0,
                        "x2": 0,
                        "y2": 1,
                        "colorStops": [
                            {"offset": 0, "color": area_top},
                            {"offset": 1, "color": area_bottom},
                        ],
                    }
                },
                "markPoint": {
                    "symbol": "circle",
                    "symbolSize": 10,
                    "label": {"show": False},
                    "itemStyle": {"color": line_color, "shadowBlur": 16, "shadowColor": area_top},
                    "data": [{"coord": [dates[-1], values[-1]], "value": round(values[-1], 4)}],
                },
                "data": values,
            }
        ],
    }


def _render_fund_card(row: pd.Series, selected_code: str | None) -> None:
    code = _display_text(row.get("代码"), "")
    name = _display_text(row.get("名称"))
    fund_type = _display_text(funds.get(code, {}).get("type"), "基金")
    est_text, est_cls = _format_change(row.get(estimate_col))
    fund_text, fund_cls = _format_change(row.get(fund_col))
    is_selected = selected_code == code
    badge = "<span class='fund-selection-badge'>当前查看</span>" if is_selected else ""
    estimate_date_text = f"{date_label} 盘中参考"
    actual_date_text = f"{yesterday_label} 已披露"

    st.markdown(
        (
            f"<div class='fund-mobile-card {'selected' if is_selected else ''}'>"
            "<div class='fund-card-top'>"
            "<div>"
            f"<div class='fund-card-title'>{html.escape(name)}</div>"
            f"<div class='fund-card-sub'>{html.escape(code)} · {html.escape(fund_type)}</div>"
            "</div>"
            f"{badge}"
            "</div>"
            "<div class='fund-metrics-grid'>"
            "<div class='fund-metric-card estimate'>"
            "<div class='fund-metric-chip estimate'>盘中估算</div>"
            f"<div class='fund-metric-label'>{html.escape(estimate_label)}涨幅</div>"
            "<div class='fund-metric-hint'>来源：东方财富估算，仅作盘中参考，不代表最终净值。</div>"
            f"<div class='fund-metric-value {est_cls}'>{html.escape(est_text)}</div>"
            f"<div class='fund-metric-date'>{html.escape(estimate_date_text)}</div>"
            "</div>"
            "<div class='fund-metric-card actual'>"
            "<div class='fund-metric-chip actual'>已披露净值</div>"
            f"<div class='fund-metric-label'>{html.escape(fund_label)}涨幅</div>"
            "<div class='fund-metric-hint'>来源：基金净值日增长率，通常滞后于盘中估算。</div>"
            f"<div class='fund-metric-value {fund_cls}'>{html.escape(fund_text)}</div>"
            f"<div class='fund-metric-date'>{html.escape(actual_date_text)}</div>"
            "</div>"
            "</div>"
            "</div>"
        ),
        unsafe_allow_html=True,
    )

    button_label = "查看详情" if not is_selected else "正在查看"
    button_type = "primary" if not is_selected else "secondary"
    if st.button(button_label, key=f"detail_btn_{code}", use_container_width=True, type=button_type):
        st.session_state["selected_detail_code"] = code
        st.rerun()


with tab_holdings:
    st.subheader("实时估算")
    st.caption("左侧数值看盘中估算，右侧数值看已披露净值结果；点击卡片下方按钮查看净值走势与基金资料。")

    st.markdown(
        (
            "<div class='holdings-guide'>"
            "<div class='holdings-guide-title'>怎么看这两个数字</div>"
            "<div class='holdings-guide-row'>"
            "<div class='holdings-guide-item'>"
            f"<strong>盘中估算 · {html.escape(date_label)}</strong>"
            "<span>来自第三方实时估算，适合看当下方向和强弱，收盘后可能与最终净值有偏差。</span>"
            "</div>"
            "<div class='holdings-guide-item'>"
            f"<strong>已披露净值 · {html.escape(yesterday_label)}</strong>"
            "<span>来自基金已公布的日增长率，是最终披露结果，用来校验估算是否接近。</span>"
            "</div>"
            "</div>"
            "</div>"
        ),
        unsafe_allow_html=True,
    )

    codes = [str(row.get("代码", "")) for _, row in result_df.iterrows() if row.get("代码")]
    selected_code = st.session_state.get("selected_detail_code")
    if codes and selected_code not in codes:
        selected_code = codes[0]
        st.session_state["selected_detail_code"] = selected_code

    for _, row in result_df.iterrows():
        _render_fund_card(row, selected_code)

    if warnings:
        st.warning("；".join(warnings))

    if selected_code:
        selected_name = funds.get(selected_code, {}).get("name") or _get_name_cached(selected_code)
        with st.spinner(f"正在加载 {selected_name} 详情..."):
            detail = _get_fund_detail_cached(selected_code) or {}

        if detail.get("error"):
            st.error(detail["error"])
        else:
            nav_value = _display_text(detail.get("nav"))
            fund_type = _display_text(detail.get("type"), funds.get(selected_code, {}).get("type", "基金"))
            nav_trends = detail.get("nav_trends") or {}
            period_options = list(nav_trends.keys())
            default_period = detail.get("nav_trends_default")
            if default_period not in period_options and period_options:
                default_period = period_options[0]

            start_nav = None
            end_nav = None
            period_change_text = "--"
            period_change_cls = "na"
            if default_period and nav_trends.get(default_period):
                current_points = nav_trends[default_period]
                start_nav = _safe_float(current_points[0].get("nav"))
                end_nav = _safe_float(current_points[-1].get("nav"))
                if start_nav not in (None, 0) and end_nav is not None:
                    change_pct = (end_nav - start_nav) / start_nav * 100
                    period_change_text, period_change_cls = _format_change(change_pct)

            st.markdown(
                (
                    "<div class='detail-shell'>"
                    "<div class='detail-kicker'>基金详情</div>"
                    f"<div class='detail-title'>{_escape_text(detail.get('name') or selected_name)}</div>"
                    f"<div class='detail-subtitle'>{html.escape(selected_code)} · {_escape_text(fund_type)}</div>"
                    "<div class='trend-summary'>"
                    "<span class='trend-summary-label'>当前单位净值</span>"
                    f"<span class='trend-summary-value'>{_escape_text(nav_value)}</span>"
                    f"<span class='trend-summary-label' style='margin-left:0.35rem;'>默认区间涨跌</span>"
                    f"<span class='trend-summary-value {period_change_cls}'>{html.escape(period_change_text)}</span>"
                    "</div>"
                    "</div>"
                ),
                unsafe_allow_html=True,
            )

            if period_options:
                st.markdown("<div class='detail-section-title'>近期净值走势</div>", unsafe_allow_html=True)
                selected_period = st.radio(
                    "净值走势区间",
                    options=period_options,
                    horizontal=True,
                    index=period_options.index(default_period),
                    label_visibility="collapsed",
                    key=f"nav_period_{selected_code}",
                )

                current_points = nav_trends.get(selected_period, [])
                start_nav = _safe_float(current_points[0].get("nav")) if current_points else None
                end_nav = _safe_float(current_points[-1].get("nav")) if current_points else None
                change_text = "--"
                change_cls = "na"
                if start_nav not in (None, 0) and end_nav is not None:
                    change_pct = (end_nav - start_nav) / start_nav * 100
                    change_text, change_cls = _format_change(change_pct)

                st.markdown(
                    (
                        "<div class='trend-summary' style='margin-top:0;margin-bottom:0.75rem;'>"
                        f"<span class='trend-summary-label'>{html.escape(selected_period)}区间涨跌</span>"
                        f"<span class='trend-summary-value {change_cls}'>{html.escape(change_text)}</span>"
                        "</div>"
                    ),
                    unsafe_allow_html=True,
                )

                chart_option = _build_nav_trend_option(current_points, selected_period)
                if chart_option:
                    st_echarts(
                        options=chart_option,
                        height="320px",
                        key=f"nav_chart_{selected_code}_{selected_period}",
                    )
                else:
                    st.info("该区间暂无可视化净值数据。")
            else:
                st.info("该基金暂无近期净值走势数据。")

            st.markdown("<div class='detail-section-title'>基本信息</div>", unsafe_allow_html=True)
            _render_detail_info_grid(
                [
                    ("基金类型", fund_type),
                    ("单位净值", nav_value),
                    ("成立日期", detail.get("establish_date")),
                    ("净资产规模", detail.get("scale")),
                    ("基金经理", detail.get("manager")),
                    ("管理费率", detail.get("management_fee")),
                ]
            )

            fee_items = [
                ("托管费率", detail.get("custody_fee")),
                ("销售服务费率", detail.get("sales_service_fee")),
            ]
            if any(_display_text(value) not in {"--", "---（每年）"} for _, value in fee_items):
                st.markdown("<div class='detail-section-title'>费率信息</div>", unsafe_allow_html=True)
                _render_detail_info_grid(fee_items)

            if _display_text(detail.get("benchmark")) not in {"--", "该基金暂未披露业绩比较基准"}:
                st.markdown("<div class='detail-section-title'>业绩比较基准</div>", unsafe_allow_html=True)
                st.markdown(
                    f"<div class='detail-copy-block'>{_escape_text(detail.get('benchmark'))}</div>",
                    unsafe_allow_html=True,
                )

            if _display_text(detail.get("tracking_target")) not in {"--", "该基金无跟踪标的"}:
                st.markdown("<div class='detail-section-title'>跟踪标的</div>", unsafe_allow_html=True)
                st.markdown(
                    f"<div class='detail-copy-block'>{_escape_text(detail.get('tracking_target'))}</div>",
                    unsafe_allow_html=True,
                )

if auto_refresh:
    st.caption("交易时段 09:00–11:30、13:00–15:00 每分钟自动刷新")
elif in_lunch:
    st.caption("午休时段仅显示 11:30 前缓存（不联网）")
elif should_live_fetch:
    st.caption("当前不自动刷新（非交易时段），已联网刷新一次")
else:
    st.caption("非交易时段仅显示 15:00 估算值（不自动刷新）")

if force_refresh_once:
    st.session_state["force_refresh_once"] = False
if st.session_state.get("just_added_fund"):
    st.session_state["just_added_fund"] = False
