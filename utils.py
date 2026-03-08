import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd
import requests

try:
    import akshare as ak
except Exception:  # pragma: no cover - runtime dependency
    ak = None


FUND_CODE_RE = re.compile(r"^\d{6}$")


def normalize_fund_code(code: str) -> str:
    if not code:
        return ""
    code = code.strip()
    if FUND_CODE_RE.match(code):
        return code
    return ""


@lru_cache(maxsize=1)
def _fund_name_table() -> pd.DataFrame:
    if ak is None:
        raise RuntimeError("akshare 未安装")
    df = ak.fund_name_em()
    if df is None or df.empty:
        raise RuntimeError("未获取到基金名称列表")
    return df


@lru_cache(maxsize=1)
def _fund_code_name_map() -> Dict[str, str]:
    df = _fund_name_table()
    code_col = "基金代码"
    name_col = "基金简称"
    if code_col not in df.columns or name_col not in df.columns:
        raise RuntimeError("基金名称列表字段不完整")
    codes = df[code_col].astype(str).str.zfill(6)
    names = df[name_col].astype(str)
    return dict(zip(codes, names))


def _asof_day_key(asof: str | None) -> str:
    if asof:
        text = str(asof).strip()
        if len(text) >= 10:
            return text[:10]
    return datetime.now().strftime("%Y-%m-%d")


def _asof_minute_key(asof: str | None) -> str:
    if asof:
        text = str(asof).strip()
        if len(text) >= 16:
            return text[:16]
    return datetime.now().strftime("%Y-%m-%d %H:%M")


@lru_cache(maxsize=8)
def _fund_open_daily_table_cached(cache_key: str) -> pd.DataFrame:
    """
    获取开放式基金日净值表（带缓存）

    注意：此函数依赖 AkShare，可能因数据源变化而失败。
    失败时会抛出 RuntimeError，调用方应捕获并降级处理。
    """
    if ak is None:
        raise RuntimeError("akshare 未安装")
    try:
        df = ak.fund_open_fund_daily_em()
    except Exception as e:
        error_msg = str(e)
        if "match" in error_msg.lower() or "pattern" in error_msg.lower():
            raise RuntimeError(f"AkShare 数据格式解析失败，可能是数据源已变更") from e
        raise RuntimeError(f"获取基金日净值列表失败: {e}") from e
    if df is None or df.empty:
        raise RuntimeError("未获取到基金日净值列表")
    return df


def _fund_open_daily_table(asof: str | None = None) -> pd.DataFrame:
    return _fund_open_daily_table_cached(_asof_day_key(asof))


@lru_cache(maxsize=16)  # 减少缓存大小，因为每分钟都会刷新
def _fund_value_estimation_table_cached(cache_key: str) -> pd.DataFrame:
    """
    获取基金实时估值表（带1分钟缓存）

    注意：此函数依赖 AkShare，可能因数据源变化而失败。
    失败时会抛出 RuntimeError，调用方应捕获并降级处理。
    """
    if ak is None:
        raise RuntimeError("akshare 未安装")
    try:
        df = ak.fund_value_estimation_em(symbol="全部")
    except Exception as e:
        # 捕获 AkShare 内部解析错误，提供更清晰的错误信息
        error_msg = str(e)
        if "match" in error_msg.lower() or "pattern" in error_msg.lower():
            raise RuntimeError(f"AkShare 数据格式解析失败，可能是数据源已变更") from e
        raise RuntimeError(f"获取基金估值列表失败: {e}") from e
    if df is None or df.empty:
        raise RuntimeError("未获取到基金估值列表")
    return df


def _fund_value_estimation_table(asof: str | None = None) -> pd.DataFrame:
    """获取基金估值表，使用当前时间作为缓存键（1分钟粒度）"""
    cache_key = datetime.now().strftime("%Y-%m-%d %H:%M")
    return _fund_value_estimation_table_cached(cache_key)


def get_fund_name_by_code(code: str) -> str:
    if not code:
        return ""
    try:
        c = str(code).zfill(6)
        try:
            df = _fund_open_daily_table()
            match = df[df["基金代码"] == c]
            if not match.empty:
                name = str(match["基金简称"].iloc[0]).strip()
                if name:
                    return name
        except Exception:
            pass
        return _fund_code_name_map().get(c, "")
    except Exception:
        return ""


def get_fund_type_by_code(code: str) -> str:
    if not code:
        return ""
    try:
        df = _fund_name_table()
        if "基金代码" not in df.columns or "基金类型" not in df.columns:
            return ""
        c = str(code).zfill(6)
        match = df[df["基金代码"] == c]
        if match.empty:
            return ""
        return str(match["基金类型"].iloc[0]).strip()
    except Exception:
        return ""


def find_fund_candidates(query: str, limit: int = 20) -> List[Dict]:
    if not query:
        return []
    q = str(query).strip()
    if not q:
        return []

    df = _fund_name_table()
    code_col = "基金代码"
    name_col = "基金简称"
    pinyin_abbr_col = "拼音缩写"
    pinyin_full_col = "拼音全称"
    type_col = "基金类型"

    if code_col not in df.columns or name_col not in df.columns:
        raise RuntimeError("基金名称列表字段不完整")

    exact = df[df[name_col] == q]
    if exact.empty:
        mask = df[name_col].astype(str).str.contains(q, case=False, na=False)
        if re.search(r"[a-zA-Z]", q) and pinyin_abbr_col in df.columns:
            mask = mask | df[pinyin_abbr_col].astype(str).str.contains(
                q, case=False, na=False
            )
        if re.search(r"[a-zA-Z]", q) and pinyin_full_col in df.columns:
            mask = mask | df[pinyin_full_col].astype(str).str.contains(
                q, case=False, na=False
            )
        exact = df[mask]

    results = []
    for _, row in exact.head(limit).iterrows():
        results.append(
            {
                "code": str(row[code_col]).zfill(6),
                "name": str(row[name_col]),
                "type": str(row[type_col]) if type_col in df.columns else "",
            }
        )
    if results:
        return results

    # fallback to open fund daily list
    try:
        daily = _fund_open_daily_table()
        if "基金代码" in daily.columns and "基金简称" in daily.columns:
            mask = daily["基金简称"].astype(str).str.contains(q, case=False, na=False)
            for _, row in daily[mask].head(limit).iterrows():
                results.append(
                    {
                        "code": str(row["基金代码"]).zfill(6),
                        "name": str(row["基金简称"]),
                        "type": "",
                    }
                )
    except Exception:
        pass
    return results


def get_fund_yesterday_change(code: str, asof: str) -> float | None:
    return _get_fund_yesterday_change_cached(code, _asof_day_key(asof))


@lru_cache(maxsize=256)
def _get_fund_yesterday_change_cached(code: str, asof_day: str) -> float | None:
    if ak is None:
        return None
    c = normalize_fund_code(code)
    if not c:
        return None
    try:
        df = _fund_open_daily_table(asof_day)
    except Exception:
        df = None
    if df is None or df.empty or "日增长率" not in df.columns:
        try:
            df = ak.fund_open_fund_info_em(
                symbol=c, indicator="单位净值走势", period="近一年"
            )
        except Exception:
            return None
        if df is None or df.empty or "日增长率" not in df.columns:
            return None
        series = df["日增长率"].dropna()
        if series.empty:
            return None
        val = series.iloc[-1]
        if isinstance(val, str):
            val = val.strip().replace("%", "")
        try:
            return float(val)
        except Exception:
            return None

    match = df[df["基金代码"] == c]
    if match.empty:
        return _fetch_yesterday_change_from_em(c)
    val = match["日增长率"].iloc[0]
    if isinstance(val, str):
        val = val.strip().replace("%", "")
    try:
        return float(val)
    except Exception:
        return _fetch_yesterday_change_from_em(c)


def get_fund_nav(code: str) -> str | None:
    """
    获取基金最新单位净值

    返回格式：字符串形式的净值，如 "1.1574"
    失败时返回 None
    """
    c = normalize_fund_code(code)
    if not c:
        return None

    try:
        df = _fund_open_daily_table()
    except Exception:
        return None

    if df is None or df.empty:
        return None

    match = df[df["基金代码"] == c]
    if match.empty:
        return None

    # 找到第一个单位净值列（最新日期的）
    nav_col = None
    for col in df.columns:
        if "单位净值" in col:
            nav_col = col
            break

    if nav_col:
        val = match[nav_col].iloc[0]
        if pd.notna(val):
            return str(val)

    return None


def get_fund_estimate_change(code: str, asof: str) -> float | None:
    """
    获取基金实时估算涨幅（统一1分钟刷新）

    缓存策略：每分钟缓存一次，避免频繁请求第三方API
    支持传入 asof 日期参数，优先使用传入的日期
    """
    now = datetime.now()

    # 优先使用传入的 asof 参数，否则使用当前时间
    if asof:
        cache_key = f"{code}_{asof.strip()}"
    else:
        # 统一使用1分钟缓存粒度
        cache_key = f"{code}_{now.strftime('%Y-%m-%d %H:%M')}"

    return _get_fund_estimate_change_cached(code, cache_key)


@lru_cache(maxsize=512)
def _get_fund_estimate_change_cached(code: str, cache_key: str) -> float | None:
    """
    获取基金实时估算涨幅（带缓存）

    优先使用 AkShare 数据源，失败时降级到东方财富网页抓取。
    """
    c = normalize_fund_code(code)
    if not c:
        return None

    # 方法1：尝试使用 AkShare
    if ak is not None:
        try:
            df = _fund_value_estimation_table(cache_key)
            if df is not None and not df.empty:
                match = df[df["基金代码"] == c]
                if not match.empty:
                    col = None
                    for c_name in df.columns:
                        if "估算增长率" in c_name:
                            col = c_name
                            break
                    if col:
                        val = match[col].iloc[0]
                        if isinstance(val, str):
                            val = val.strip().replace("%", "")
                        try:
                            return float(val)
                        except Exception:
                            pass
        except Exception:
            # AkShare 失败，继续尝试降级方案
            pass

    # 方法2：降级到东方财富网页抓取
    return _fetch_estimate_change_from_em(c)


def _fetch_yesterday_change_from_em(code: str) -> float | None:
    """从东方财富获取昨日实际涨幅（降级方案）"""
    c = normalize_fund_code(code)
    if not c:
        return None
    url = f"https://fund.eastmoney.com/pingzhongdata/{c}.js"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        resp = requests.get(url, headers=headers, timeout=8)
        resp.raise_for_status()
    except Exception:
        return None
    text = resp.text
    # Prefer equityReturn from net worth trend if available
    match = re.search(r"Data_netWorthTrend\s*=\s*(\[[\s\S]*?\]);", text, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
    except Exception:
        return None
    if not data:
        return None
    last = data[-1]
    val = last.get("equityReturn")
    if val is not None:
        try:
            return float(val)
        except Exception:
            pass
    if len(data) < 2:
        return None
    try:
        prev = float(data[-2].get("y", 0.0))
        curr = float(data[-1].get("y", 0.0))
        if prev == 0:
            return None
        return (curr - prev) / prev * 100.0
    except Exception:
        return None


def _fetch_estimate_change_from_em(code: str) -> float | None:
    """
    从东方财富 API 获取实时估算涨幅

    优先使用 fundgz API，失败时降级到网页抓取。
    """
    c = normalize_fund_code(code)
    if not c:
        return None

    # 方法1：使用 fundgz API（更稳定可靠）
    try:
        url = f"https://fundgz.1234567.com.cn/js/{c}.js"
        headers = {"User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code == 200:
            text = resp.text.strip()
            # JSONP 格式: jsonpgz({...});
            match = re.search(r"jsonpgz\(\s*(\{[^}]+\})\s*\);?", text)
            if match:
                try:
                    data = json.loads(match.group(1))
                    gszzl = data.get("gszzl")
                    if gszzl is not None:
                        return float(gszzl)
                except (json.JSONDecodeError, ValueError):
                    pass
    except Exception:
        pass

    # 方法2：降级到网页抓取
    try:
        url = f"https://fund.eastmoney.com/{c}.html"
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code != 200:
            return None
        html = resp.text

        # 从 JavaScript 数据中提取估算增长率（grsgz 本身就是百分比）
        grsgz_match = re.search(r'Data_grsgz\s*=\s*"([-\+]?\d+\.?\d*)"', html)
        if grsgz_match:
            try:
                return float(grsgz_match.group(1))
            except ValueError:
                pass
    except Exception:
        pass

    return None


def load_funds(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_funds(path: Path, data: Dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ==================== 基金详细信息获取 ====================

def _is_stock_fund(fund_type: str, fund_name: str) -> bool:
    """判断是否是股票型基金"""
    type_str = fund_type or ""
    name_str = fund_name or ""
    return (
        "股票" in type_str
        or "混合" in type_str
        or "指数" in type_str
        or "ETF" in type_str.upper()
        or "指数" in name_str
        or "ETF" in name_str.upper()
    )


def _is_bond_fund(fund_type: str, fund_name: str) -> bool:
    """判断是否是债券型基金"""
    type_str = fund_type or ""
    name_str = fund_name or ""
    return (
        "债券" in type_str
        or "债" in type_str
        or "债券" in name_str
    )


def _is_money_market_fund(fund_type: str, fund_name: str) -> bool:
    """判断是否是货币市场基金"""
    type_str = fund_type or ""
    name_str = fund_name or ""
    return (
        "货币" in type_str
        or "现金" in type_str
        or "货币" in name_str
    )


@lru_cache(maxsize=32)
def _get_fund_detail_cached(code: str, cache_key: str) -> Dict | None:
    """
    获取基金详细信息（带缓存）

    缓存键使用分钟级时间戳，缓存5分钟

    获取数据包括：
    - 基本概况 (fund_overview_em)
    - 净值走势 (fund_open_fund_info_em)
    - 股票持仓 (fund_portfolio_hold_em) - 股票型/混合型/指数型
    - 债券持仓 (fund_portfolio_bond_hold_em) - 债券型/混合型
    - 分红公告 (fund_announcement_dividend_em)
    - 费率信息 (fund_fee_em)
    """
    if ak is None:
        return {
            "code": code,
            "error": "AkShare 未安装"
        }

    c = normalize_fund_code(code)
    if not c:
        return {
            "code": code,
            "error": "无效的基金代码"
        }

    result = {
        "code": c,
        # 基本信息
        "name": "",
        "full_name": "",
        "type": "",
        "issue_date": "",
        "establish_date": "",
        "scale": "",
        "shares": "",
        "manager": "",
        "custodian": "",
        "management_fee": "",
        "custody_fee": "",
        "sales_service_fee": "",
        "benchmark": "",
        "tracking_target": "",
        "total_dividend": "",
        # 净值信息
        "nav": "",
        "accum_nav": "",
        "day_growth": "",
        # 净值走势（多个时间段）
        "nav_trends": {
            "近1月": [],
            "近3月": [],
            "近6月": [],
            "近1年": [],
        },
        "accum_nav_trends": [],
        # 持仓信息
        "top_stocks": [],
        "top_bonds": [],
        # 分红历史
        "dividend_history": [],
        # 交易信息
        "trading_status": {},
        # 错误信息
        "error": None,
    }

    errors = []

    try:
        # 1. 获取基本信息（从 fund_overview_em 获取最全面的信息）
        try:
            df_overview = ak.fund_overview_em(symbol=c)
            if df_overview is not None and not df_overview.empty:
                result["full_name"] = str(df_overview.iloc[0].get("基金全称", ""))
                result["name"] = str(df_overview.iloc[0].get("基金简称", ""))
                result["type"] = str(df_overview.iloc[0].get("基金类型", ""))
                result["issue_date"] = str(df_overview.iloc[0].get("发行日期", ""))

                # 解析"成立日期/规模"字段，只提取成立日期
                establish_date_scale = str(df_overview.iloc[0].get("成立日期/规模", ""))
                if "/" in establish_date_scale:
                    # 格式: "2001年12月18日 / 32.368亿份"，提取日期部分
                    result["establish_date"] = establish_date_scale.split("/")[0].strip()
                else:
                    result["establish_date"] = establish_date_scale

                result["scale"] = str(df_overview.iloc[0].get("净资产规模", ""))
                result["shares"] = str(df_overview.iloc[0].get("份额规模", ""))
                result["manager"] = str(df_overview.iloc[0].get("基金经理人", ""))
                result["custodian"] = str(df_overview.iloc[0].get("基金托管人", ""))
                result["management_fee"] = str(df_overview.iloc[0].get("管理费率", ""))
                result["custody_fee"] = str(df_overview.iloc[0].get("托管费率", ""))
                result["sales_service_fee"] = str(df_overview.iloc[0].get("销售服务费率", ""))
                result["benchmark"] = str(df_overview.iloc[0].get("业绩比较基准", ""))
                result["tracking_target"] = str(df_overview.iloc[0].get("跟踪标的", ""))
                result["total_dividend"] = str(df_overview.iloc[0].get("成立来分红", ""))
        except Exception as e:
            errors.append(f"基本信息获取失败: {str(e)}")

        # 2. 获取最新净值信息
        try:
            df_nav = _fund_open_daily_table()
            match = df_nav[df_nav["基金代码"] == c]
            if not match.empty:
                # 新数据格式：净值列名为 "YYYY-MM-DD-单位净值" 格式
                # 找到第一个单位净值列（最新日期的）
                nav_col = None
                accum_nav_col = None
                for col in df_nav.columns:
                    if "单位净值" in col:
                        nav_col = col
                        break
                for col in df_nav.columns:
                    if "累计净值" in col:
                        accum_nav_col = col
                        break

                if nav_col:
                    result["nav"] = str(match[nav_col].iloc[0])
                if accum_nav_col:
                    result["accum_nav"] = str(match[accum_nav_col].iloc[0])
                if "日增长率" in df_nav.columns:
                    result["day_growth"] = str(match["日增长率"].iloc[0])
        except Exception as e:
            errors.append(f"净值信息获取失败: {str(e)}")

        # 3. 获取不同时间段的净值走势（7天、30天、180天）
        periods = {
            "7天": "近1月",
            "30天": "近1月",
            "180天": "近6月",
        }
        result["nav_trends"] = {}
        for period_label, ak_period in periods.items():
            try:
                df_trend = ak.fund_open_fund_info_em(symbol=c, indicator="单位净值走势", period=ak_period)
                if df_trend is not None and not df_trend.empty:
                    # 根据时间段取不同数量的数据
                    if period_label == "7天":
                        days = 7
                    elif period_label == "30天":
                        days = 30
                    else:  # 180天
                        days = min(180, len(df_trend))
                    recent = df_trend.tail(days)
                    trend_data = []
                    for _, row in recent.iterrows():
                        trend_data.append({
                            "date": str(row["净值日期"]) if "净值日期" in row else "",
                            "nav": float(row["单位净值"]) if "单位净值" in row and pd.notna(row["单位净值"]) else None,
                            "day_growth": float(row["日增长率"]) if "日增长率" in row and pd.notna(row["日增长率"]) else None,
                        })
                    result["nav_trends"][period_label] = trend_data
            except Exception:
                pass

        # 默认显示7天数据
        if result["nav_trends"]:
            result["nav_trends_default"] = "7天"
            result["nav_trends_list"] = result["nav_trends"].get("7天", [])

        # 4. 获取累计净值走势（只取最近5条）
        try:
            df_accum = ak.fund_open_fund_info_em(symbol=c, indicator="累计净值走势", period="近1年")
            if df_accum is not None and not df_accum.empty:
                recent = df_accum.tail(5)
                accum_trends = []
                for _, row in recent.iterrows():
                    accum_trends.append({
                        "date": str(row["净值日期"]) if "净值日期" in row else "",
                        "accum_nav": float(row["累计净值"]) if "累计净值" in row and pd.notna(row["累计净值"]) else None,
                    })
                result["accum_nav_trends"] = accum_trends
        except Exception:
            pass

        # 根据基金类型决定获取哪些持仓数据
        fund_type = result.get("type", "")
        fund_name = result.get("name", "")
        is_stock = _is_stock_fund(fund_type, fund_name)
        is_bond = _is_bond_fund(fund_type, fund_name)
        is_money_market = _is_money_market_fund(fund_type, fund_name)

        # 5. 获取股票持仓（仅股票型/混合型/指数型基金）
        if is_stock or "混合" in fund_type:
            try:
                # 收集所有季度的数据
                all_quarters = []  # [(sort_key, quarter_str, df), ...]
                for year in [datetime.now().year, datetime.now().year - 1]:
                    try:
                        df_stocks = ak.fund_portfolio_hold_em(symbol=c, date=str(year))
                        if df_stocks is not None and not df_stocks.empty:
                            # 按季度分组
                            for q_str, q_df in df_stocks.groupby("季度"):
                                # 解析季度用于排序：2025年4季度 -> (2025, 4)
                                match = re.search(r"(\d{4})年(\d)季度", q_str)
                                if match:
                                    sort_key = (int(match.group(1)), int(match.group(2)))
                                    all_quarters.append((sort_key, q_str, q_df))
                    except Exception:
                        continue

                if not all_quarters:
                    pass
                else:
                    # 按季度排序（最新的在前）
                    all_quarters.sort(key=lambda x: x[0], reverse=True)

                    # 获取最新季度数据
                    current_quarter_str, current_df = all_quarters[0][1], all_quarters[0][2]
                    stocks_list = []

                    # 构建上一季度的持仓映射（用于快速查找）
                    prev_quarter_map = {}
                    if len(all_quarters) > 1:
                        prev_df = all_quarters[1][2]
                        for _, row in prev_df.iterrows():
                            code = str(row.get("股票代码", ""))
                            ratio = row.get("占净值比例", None)
                            if code:
                                try:
                                    prev_quarter_map[code] = float(ratio) if ratio is not None else None
                                except (ValueError, TypeError):
                                    prev_quarter_map[code] = None

                    # 构建当前季度持仓列表并计算变化
                    for _, row in current_df.head(10).iterrows():
                        code = str(row.get("股票代码", ""))
                        name = str(row.get("股票名称", ""))
                        ratio = str(row.get("占净值比例", ""))

                        # 计算较上期变化
                        change = ""
                        if code in prev_quarter_map:
                            prev_ratio = prev_quarter_map[code]
                            if prev_ratio is not None:
                                try:
                                    curr_ratio = float(ratio)
                                    change_val = curr_ratio - prev_ratio
                                    change = f"{change_val:+.2f}"
                                except (ValueError, TypeError):
                                    change = "-"
                            else:
                                change = "新进"
                        else:
                            change = "新进"

                        stocks_list.append({
                            "code": code,
                            "name": name,
                            "ratio": ratio,
                            "quarter": current_quarter_str,
                            "change": change,
                        })

                    if stocks_list:
                        result["top_stocks"] = stocks_list
            except Exception:
                pass

        # 6. 获取债券持仓（仅债券型/混合型基金）
        if is_bond or "混合" in fund_type:
            try:
                current_year = datetime.now().year
                for year in [current_year, current_year - 1]:
                    try:
                        df_bonds = ak.fund_portfolio_bond_hold_em(symbol=c, date=str(year))
                        if df_bonds is not None and not df_bonds.empty:
                            bonds_list = []
                            for _, row in df_bonds.head(10).iterrows():
                                bonds_list.append({
                                    "code": str(row.get("债券代码", "")),
                                    "name": str(row.get("债券名称", "")),
                                    "ratio": str(row.get("占净值比例", "")),
                                    "market_value": str(row.get("持仓市值", "")),
                                    "quarter": str(row.get("季度", "")),
                                })
                            if bonds_list:
                                result["top_bonds"] = bonds_list
                                break
                    except Exception:
                        continue
            except Exception:
                pass

        # 7. 获取分红历史
        try:
            df_dividend = ak.fund_announcement_dividend_em(symbol=c)
            if df_dividend is not None and not df_dividend.empty:
                dividend_list = []
                for _, row in df_dividend.head(10).iterrows():
                    dividend_list.append({
                        "title": str(row.get("公告标题", "")),
                        "date": str(row.get("公告日期", "")),
                    })
                result["dividend_history"] = dividend_list
        except Exception:
            pass

        # 9. 获取交易状态
        try:
            df_fee = ak.fund_fee_em(symbol=c, indicator="交易状态")
            if df_fee is not None and not df_fee.empty:
                trading_status = {}
                for _, row in df_fee.iterrows():
                    for col in df_fee.columns:
                        if pd.notna(row[col]):
                            trading_status[str(col)] = str(row[col])
                result["trading_status"] = trading_status
        except Exception:
            pass

        # 10. 获取申购费率
        try:
            df_fee = ak.fund_fee_em(symbol=c, indicator="申购费率（前端）")
            if df_fee is not None and not df_fee.empty:
                fee_list = []
                for _, row in df_fee.iterrows():
                    fee_dict = {str(col): str(row[col]) for col in df_fee.columns if pd.notna(row[col])}
                    if fee_dict:
                        fee_list.append(fee_dict)
                if fee_list:
                    result["subscription_fee"] = fee_list
        except Exception:
            pass

        # 11. 获取赎回费率
        try:
            df_fee = ak.fund_fee_em(symbol=c, indicator="赎回费率")
            if df_fee is not None and not df_fee.empty:
                fee_list = []
                for _, row in df_fee.iterrows():
                    fee_dict = {str(col): str(row[col]) for col in df_fee.columns if pd.notna(row[col])}
                    if fee_dict:
                        fee_list.append(fee_dict)
                if fee_list:
                    result["redemption_fee"] = fee_list
        except Exception:
            pass

    except Exception as e:
        errors.append(f"总体错误: {str(e)}")

    # 只在基本信息也无法获取时才设置错误
    if errors and not result["name"]:
        result["error"] = "; ".join(errors[:3])
    elif errors:
        pass

    return result


def get_fund_detail(code: str) -> Dict | None:
    """
    获取基金详细信息（统一接口）

    缓存策略：使用5分钟缓存键
    """
    if ak is None:
        return {"error": "AkShare 未安装"}

    # 5分钟缓存粒度
    cache_key = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 将时间戳转换为5分钟间隔
    minute = int(datetime.now().minute)
    cache_minute = (minute // 5) * 5
    cache_key = datetime.now().strftime(f"%Y-%m-%d %H:{cache_minute:02d}")

    return _get_fund_detail_cached(code, cache_key)
