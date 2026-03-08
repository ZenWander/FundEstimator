"""Flask API for Fund Estimator - 轻量级后端接口"""
from datetime import datetime
from pathlib import Path
from typing import Dict

from flask import Flask, jsonify, request, render_template, send_from_directory

from utils import (
    find_fund_candidates,
    get_fund_detail,
    get_fund_estimate_change,
    get_fund_name_by_code,
    get_fund_nav,
    get_fund_type_by_code,
    get_fund_yesterday_change,
    load_funds,
    normalize_fund_code,
    save_funds,
)
from quote_helpers import (
    TRADING_END,
    close_date_for,
    date_label_from,
    is_lunch_break,
    is_trading_time,
    load_json,
    previous_trade_date_label,
    save_json,
)

app = Flask(__name__)

# 配置
DATA_PATH = Path("funds.json")
SNAPSHOT_PATH = Path("snapshot.json")
LIVE_CACHE_PATH = Path("live_cache.json")
REFRESH_INTERVAL_SEC = 60  # 交易时段每分钟刷新一次
# 模板资源目录路径
TEMPLATES_DIR = Path(__file__).parent / "templates"


def _is_index_like(name: str, fund_type: str) -> bool:
    """判断是否是指数/ETF类基金"""
    return (
        "指数" in (fund_type or "")
        or "指数" in name
        or "ETF" in name.upper()
        or "ETF" in (fund_type or "").upper()
        or "联接" in name
        or "联结" in name
        or "联接" in (fund_type or "")
        or "联结" in (fund_type or "")
    )


def _is_bond_like(name: str, fund_type: str) -> bool:
    """判断是否是债券类基金"""
    return "债券" in (fund_type or "")


def _calculate_quotes(funds: Dict, force_refresh: bool = False) -> tuple[list, str, str, list]:
    """
    计算基金的实时估算数据

    返回: (rows, date_label, yesterday_date_label, warnings)
    """
    now = datetime.now()
    warnings = []
    date_label = now.strftime("%m-%d")

    # 计算实际涨幅的日期标签
    # 收盘后（15:00之后）显示今天日期，收盘前显示昨天日期
    yesterday_date_label = previous_trade_date_label(now)

    # 判断数据源
    cache = load_json(LIVE_CACHE_PATH)
    snapshot = load_json(SNAPSHOT_PATH)

    use_cache = not force_refresh and cache is not None
    date_label = now.strftime("%m-%d")

    # 午休时段使用缓存（除非强制刷新）
    if is_lunch_break(now) and not force_refresh:
        if cache and cache.get("rows"):
            return cache.get("rows", []), date_label_from(cache.get("time"), now), yesterday_date_label, []

    # 非交易时段使用快照
    if not is_trading_time(now) and not force_refresh:
        close_date = close_date_for(now)
        if snapshot and snapshot.get("date") == str(close_date):
            return snapshot.get("rows", []), date_label_from(str(snapshot.get("date", "")), now), yesterday_date_label, []

    # 计算每个基金的估算值
    rows = []
    calc_time = now.strftime("%Y-%m-%d %H:%M:%S")
    date_label = date_label_from(calc_time, now)

    for code, info in funds.items():
        name = info.get("name", "") or get_fund_name_by_code(code) or code
        fund_type = info.get("type", "") or get_fund_type_by_code(code)

        # 第三方估算（东方财富）
        third_party_est = None
        try:
            third_party_est = get_fund_estimate_change(code, now.date().isoformat())
        except RuntimeError as e:
            # 记录 AkShare 错误但继续运行
            if "AkShare" in str(e) and "数据源" not in " ".join(warnings):
                warnings.append("第三方估算数据源异常")
        except Exception:
            third_party_est = None

        # 昨日实际涨幅
        yesterday_change = None
        try:
            yesterday_change = get_fund_yesterday_change(code, now.date().isoformat())
        except RuntimeError as e:
            if "AkShare" in str(e) and "数据源" not in " ".join(warnings):
                warnings.append("昨日净值数据源异常")
        except Exception:
            yesterday_change = None

        # 单位净值
        nav = None
        try:
            nav = get_fund_nav(code)
        except Exception:
            nav = None

        rows.append({
            "name": name,
            "code": code,
            "type": fund_type,
            "nav": nav,
            "is_bond": _is_bond_like(name, fund_type),
            "is_index": _is_index_like(name, fund_type),
            "third_party_estimate": third_party_est,
            "yesterday": yesterday_change,
        })

    # 保存缓存
    if rows:
        save_json(LIVE_CACHE_PATH, {"time": calc_time, "rows": rows})

    # 收盘时保存快照
    if now.time() >= TRADING_END:
        close_date = close_date_for(now)
        if not snapshot or snapshot.get("date") != str(close_date):
            save_json(SNAPSHOT_PATH, {
                "date": str(close_date),
                "time": "15:00:00",
                "rows": rows
            })

    return rows, date_label, yesterday_date_label, warnings


# ==================== API 路由 ====================

@app.route("/assets/css/<path:filename>")
def serve_css(filename):
    """提供 templates/css 目录下的CSS文件"""
    return send_from_directory(TEMPLATES_DIR / "css", filename)


@app.route("/assets/js/<path:filename>")
def serve_js(filename):
    """提供 templates/js 目录下的JS文件"""
    return send_from_directory(TEMPLATES_DIR / "js", filename)


@app.route("/")
def index():
    """主页面"""
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    """获取系统状态"""
    now = datetime.now()
    is_trading = is_trading_time(now)
    in_lunch = is_lunch_break(now)

    return jsonify({
        "now": now.strftime("%Y-%m-%d %H:%M:%S"),
        "is_trading": is_trading,
        "in_lunch": in_lunch,
        "refresh_interval": REFRESH_INTERVAL_SEC if is_trading else None,
    })


@app.route("/api/funds", methods=["GET"])
def api_get_funds():
    """获取基金列表"""
    funds = load_funds(DATA_PATH)
    result = []
    for code, info in funds.items():
        result.append({
            "code": code,
            "name": info.get("name", ""),
            "type": info.get("type", ""),
            "update_time": info.get("update_time", ""),
        })
    return jsonify(result)


@app.route("/api/funds", methods=["POST"])
def api_add_fund():
    """添加基金（所有基金均使用第三方估算数据）"""
    data = request.get_json()
    code = data.get("code", "").strip()

    if not code:
        return jsonify({"error": "基金代码不能为空"}), 400

    code = normalize_fund_code(code)
    if not code:
        return jsonify({"error": "无效的基金代码"}), 400

    funds = load_funds(DATA_PATH)

    if code in funds:
        return jsonify({"error": f"基金 {code} 已存在"}), 400

    try:
        name = get_fund_name_by_code(code) or code
        fund_type = get_fund_type_by_code(code)

        funds[code] = {
            "name": name,
            "type": fund_type,
            "update_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        save_funds(DATA_PATH, funds)

        return jsonify({
            "message": f"已添加：{name} ({code})，使用第三方估算数据",
            "fund": {
                "code": code,
                "name": name,
                "type": fund_type,
            }
        })
    except Exception as exc:
        return jsonify({"error": f"添加失败：{exc}"}), 500


@app.route("/api/funds/<code>", methods=["DELETE"])
def api_delete_fund(code: str):
    """删除基金"""
    code = normalize_fund_code(code)
    if not code:
        return jsonify({"error": "无效的基金代码"}), 400

    funds = load_funds(DATA_PATH)
    if code not in funds:
        return jsonify({"error": f"基金 {code} 不存在"}), 404

    name = funds[code].get("name", code)
    del funds[code]
    save_funds(DATA_PATH, funds)

    return jsonify({"message": f"已删除：{name} ({code})"})


@app.route("/api/search")
def api_search():
    """搜索基金"""
    query = request.args.get("q", "").strip()
    limit = int(request.args.get("limit", 20))

    if len(query) < 2:
        return jsonify({"error": "请输入至少2个字符"}), 400

    try:
        results = find_fund_candidates(query, limit)
        return jsonify(results)
    except Exception as exc:
        return jsonify({"error": f"搜索失败：{exc}"}), 500


@app.route("/api/funds/<code>/detail", methods=["GET"])
def api_fund_detail(code: str):
    """获取基金详细信息"""
    code = normalize_fund_code(code)
    if not code:
        return jsonify({"error": "无效的基金代码"}), 400

    try:
        detail = get_fund_detail(code)
        if detail is None:
            return jsonify({"error": "获取基金详情失败"}), 500

        # 只在有严重错误时才返回错误状态码
        # 部分数据获取失败不影响使用，返回 200
        return jsonify(detail)
    except Exception as exc:
        return jsonify({"error": f"获取详情失败：{exc}"}), 500


@app.route("/api/quote")
def api_quote():
    """获取实时估算数据"""
    force = request.args.get("force", "false").lower() == "true"

    funds = load_funds(DATA_PATH)

    if not funds:
        return jsonify({"rows": [], "date_label": "", "warnings": ["暂无基金"]})

    rows, date_label, yesterday_date_label, warnings = _calculate_quotes(funds, force_refresh=force)

    return jsonify({
        "rows": rows,
        "date_label": date_label,
        "yesterday_date_label": yesterday_date_label,
        "warnings": warnings,
    })


@app.route("/api/cache/clear", methods=["POST"])
def api_clear_cache():
    """清除所有缓存文件和内存缓存"""
    import utils
    import shutil

    cleared = []

    # 清除内存缓存
    for func in [
        "_fund_name_table",
        "_fund_code_name_map",
        "_fund_open_daily_table_cached",
        "_fund_value_estimation_table_cached",
        "_get_fund_yesterday_change_cached",
        "_get_fund_estimate_change_cached",
        "_get_fund_detail_cached",
        "_index_spot_table",
    ]:
        if hasattr(utils, func):
            f = getattr(utils, func)
            if hasattr(f, "cache_clear"):
                f.cache_clear()
                cleared.append(f"内存缓存: {func}")

    # 清除文件缓存
    if LIVE_CACHE_PATH.exists():
        LIVE_CACHE_PATH.unlink()
        cleared.append("实时数据缓存")

    return jsonify({
        "message": "缓存已清除",
        "cleared": cleared,
    })


if __name__ == "__main__":
    # 开发环境
    app.run(host="127.0.0.1", port=5000, debug=True)
