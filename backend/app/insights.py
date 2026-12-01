"""业务洞察引擎：内置规则引擎 + 可选 LLM 增强（失败自动降级）。

设计目标：
- 默认（未配置 LLM 或断网）使用本地规则引擎，不依赖外部 API Key，
  始终稳定返回 3 条中文异常诊断与运营建议；
- 配置 OpenAI 兼容接口后，优先使用 LLM 生成洞察；
- 网络超时 / HTTP 错误 / 返回非合法 JSON / 字段不符 / 任何异常时，
  自动降级为规则引擎，接口不抛出未处理异常；
- Prompt 只包含服务端聚合摘要，不发送明细表，控制 Token 成本。

可通过以下环境变量启用 LLM（API Key / Base URL / Model 全部齐全才生效）：
- SMARTCLEAN_LLM_API_KEY           API Key（仅内存使用，不写日志、不返回前端）
- SMARTCLEAN_LLM_BASE_URL          OpenAI 兼容地址，如 https://api.openai.com/v1
- SMARTCLEAN_LLM_MODEL             模型名，如 gpt-4o-mini / deepseek-chat
- SMARTCLEAN_LLM_ENABLED           可选：0/false/off 强制关闭；1/true/on 强制开启
- SMARTCLEAN_LLM_TIMEOUT_SECONDS   可选：默认 8.0 秒，范围 1~30
- SMARTCLEAN_LLM_MAX_TOKENS        可选：默认 900，范围 200~2000
"""

from __future__ import annotations

import copy
import http.client
import json
import logging
import math
import os
import re
import socket
import ssl
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional
from urllib import error as urlerror
from urllib import request as urlrequest

import pandas as pd

from .cleaner import REQUIRED_COLUMNS, json_safe

logger = logging.getLogger("smartclean.insights")

INSIGHT_LEVELS = ("critical", "warning", "opportunity", "success")

LLM_ENV_ENABLED = "SMARTCLEAN_LLM_ENABLED"
LLM_ENV_API_KEY = "SMARTCLEAN_LLM_API_KEY"
LLM_ENV_BASE_URL = "SMARTCLEAN_LLM_BASE_URL"
LLM_ENV_MODEL = "SMARTCLEAN_LLM_MODEL"
LLM_ENV_TIMEOUT = "SMARTCLEAN_LLM_TIMEOUT_SECONDS"
LLM_ENV_MAX_TOKENS = "SMARTCLEAN_LLM_MAX_TOKENS"

DEFAULT_LLM_TIMEOUT_SECONDS = 8.0
DEFAULT_LLM_MAX_TOKENS = 900
MIN_LLM_TIMEOUT_SECONDS = 1.0
MAX_LLM_TIMEOUT_SECONDS = 30.0
MIN_LLM_MAX_TOKENS = 200
MAX_LLM_MAX_TOKENS = 2000
LLM_TEMPERATURE = 0.2

MAX_PROMPT_CHARS = 6000
MAX_SAMPLE_ROWS = 3
TOP_GROUP_LIMIT = 5
MAX_SAMPLE_TEXT_CHARS = 60
MAX_WARNINGS = 3
MAX_WARNING_CHARS = 80
MAX_TITLE_CHARS = 40
MAX_FINDING_CHARS = 400
MAX_SUGGESTION_CHARS = 400
MAX_METRIC_LABEL_CHARS = 30
MAX_METRIC_VALUE_CHARS = 40

DISABLED_VALUES = {"0", "false", "off", "no"}

SYSTEM_PROMPT = (
    "你是一名资深海外休闲游戏运营数据分析师。"
    "你的任务是基于服务端提供的统计摘要，输出恰好 3 条中文业务洞察。\n"
    "硬性要求：\n"
    "1. 只输出一个合法 JSON 对象，不要输出 Markdown 代码块、注释或任何解释文字。\n"
    '2. 顶层结构必须是 {"insights": [ ... ]}，insights 数组必须恰好包含 3 个元素。\n'
    "3. 每条洞察必须包含且只包含以下字段：\n"
    "   - id: 字符串，建议使用 quality / market / payer / engagement 之一\n"
    "   - level: 只能是 critical、warning、opportunity、success 之一\n"
    "   - title: 中文字符串，不超过 20 字\n"
    "   - finding: 中文字符串，必须引用摘要中的具体数字，不超过 150 字\n"
    "   - suggestion: 中文字符串，给出可执行的运营建议，不超过 150 字\n"
    '   - metric: {"label": 不超过 12 字的指标名, "value": 不超过 16 字的指标值}\n'
    "4. 数字只能来自给定的统计摘要，禁止编造；摘要不足时给出保守结论。\n"
    "5. 3 条洞察应覆盖不同维度（数据质量、市场、付费、留存/体验），不要重复。"
)

ChatClient = Callable[["LLMConfig", list[dict]], dict]


def _pct(part: float, total: float) -> float:
    return (part / total * 100.0) if total else 0.0


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _quality_insight(metrics: dict) -> Optional[dict]:
    repaired = int(metrics.get("repaired_count", 0))
    if repaired <= 0:
        return None

    missing_filled = int(metrics.get("missing_filled", 0))
    anomalies_fixed = int(metrics.get("anomalies_fixed", 0))
    format_normalized = int(metrics.get("format_normalized", 0))
    duplicate_removed = int(metrics.get("duplicate_removed", 0))
    remaining = int(metrics.get("remaining_issue_cells", 0))

    level = "critical" if anomalies_fixed >= 5 else "warning"
    return {
        "id": "quality",
        "level": level,
        "title": "数据质量诊断",
        "finding": (
            f"本次共处理 {repaired} 处数据问题：缺失填充 {missing_filled} 处、"
            f"异常修正 {anomalies_fixed} 处、格式标准化 {format_normalized} 处，"
            f"并移除 {duplicate_removed} 条完全重复记录；清洗后剩余问题单元格 {remaining} 个。"
        ),
        "suggestion": (
            "建议在数据接入层增加字段级校验（金额非负、在线时长上限、日期格式），"
            "并对因缺失被填充为 Unknown / UNKNOWN / 中位数的记录做二次复核，避免污染后续 BI 指标。"
        ),
        "metric": {"label": "累计修复", "value": f"{repaired} 处"},
    }


def _market_insight(dataframe: pd.DataFrame) -> dict:
    total_revenue = float(dataframe["iap_amount"].sum())
    grouped = (
        dataframe.groupby("country")
        .agg(
            players=("player_id", "size"),
            revenue=("iap_amount", "sum"),
            avg_session=("session_duration", "mean"),
        )
        .sort_values("revenue", ascending=False)
    )
    top_country = str(grouped.index[0]) if len(grouped) else "Unknown"
    top_players = int(grouped.iloc[0]["players"]) if len(grouped) else 0
    top_avg_session = float(grouped.iloc[0]["avg_session"]) if len(grouped) else 0.0

    if total_revenue > 0:
        top_revenue = float(grouped.iloc[0]["revenue"])
        share = _pct(top_revenue, total_revenue)
        concentration = "偏高" if share >= 55 else "相对分散"
        level = "critical" if share >= 65 else "opportunity"
        finding = (
            f"流水最高的市场为 {top_country}：{top_players} 名玩家贡献 {_money(top_revenue)}，"
            f"占样本总流水 {share:.1f}%，市场集中度{concentration}；"
            f"该市场人均在线 {top_avg_session:.0f} 分钟。"
        )
        suggestion = (
            f"建议围绕 {top_country} 做首充礼包与本地化活动的 A/B 测试，同时监控头部市场收入占比，"
            "提前孵化第二增长市场以分散单一市场波动风险。"
        )
        metric = {"label": "Top 市场流水占比", "value": f"{top_country} · {share:.1f}%"}
    else:
        level = "warning"
        finding = (
            f"当前 {len(dataframe)} 名样本玩家暂无内购流水，活跃度最高的市场为 {top_country}"
            f"（{top_players} 人，人均在线 {top_avg_session:.0f} 分钟）。"
        )
        suggestion = (
            "建议先上线低价首充礼包与限时新手活动验证付费意愿，再按国家拆分测试不同定价档位，"
            "同时补齐付费埋点以定位转化漏斗断点。"
        )
        metric = {"label": "样本总流水", "value": "$0.00"}

    return {
        "id": "market",
        "level": level,
        "title": "核心市场流水洞察",
        "finding": finding,
        "suggestion": suggestion,
        "metric": metric,
    }


def _payer_insight(dataframe: pd.DataFrame) -> dict:
    paying = dataframe[dataframe["iap_amount"] > 0]
    total_players = len(dataframe)
    if paying.empty:
        return {
            "id": "payer",
            "level": "critical",
            "title": "付费转化预警",
            "finding": f"本次 {total_players} 名样本玩家中付费玩家为 0，内购转化率 0.0%，暂无鲸鱼玩家沉淀。",
            "suggestion": "建议检查支付 SDK 与埋点是否正常上报，并上线 0.99 美元首充档位降低首付门槛，观察 7 日复购率。",
            "metric": {"label": "付费玩家", "value": "0 人"},
        }

    paying_revenue = float(paying["iap_amount"].sum())
    payer_ratio = _pct(len(paying), total_players)
    arppu = paying_revenue / len(paying)
    top_count = max(1, int(round(len(paying) * 0.2)))
    top_revenue = float(paying["iap_amount"].sort_values(ascending=False).head(top_count).sum())
    top_share = _pct(top_revenue, paying_revenue)
    level = "warning" if top_share >= 70 else "opportunity"

    finding = (
        f"付费玩家 {len(paying)} 人（占比 {payer_ratio:.1f}%），ARPPU 为 {_money(arppu)}；"
        f"金额最高的 Top {top_count} 名玩家贡献 {top_share:.1f}% 的付费流水，"
        f"鲸鱼依赖度{'偏高' if top_share >= 70 else '健康'}。"
    )
    suggestion = (
        "建议为高价值玩家设计专属礼包与客服通道稳住 ARPPU，同时用 6 元档限时礼包扩大中间层付费人数，"
        "降低对少数鲸鱼玩家的收入依赖。"
    )
    return {
        "id": "payer",
        "level": level,
        "title": "付费结构与鲸鱼玩家",
        "finding": finding,
        "suggestion": suggestion,
        "metric": {"label": f"Top {top_count} 玩家流水贡献", "value": f"{top_share:.1f}%"},
    }


def _engagement_insight(dataframe: pd.DataFrame) -> dict:
    low_level_share = _pct(int((dataframe["level_reached"] <= 10).sum()), len(dataframe))
    stuck_players = int(
        ((dataframe["level_reached"] <= 10) & (dataframe["session_duration"] >= 30)).sum()
    )
    os_stats = dataframe.groupby("device_os")["session_duration"].mean().sort_values()

    if len(os_stats) >= 2:
        weak_os = str(os_stats.index[0])
        strong_os = str(os_stats.index[-1])
        weak_value = float(os_stats.iloc[0])
        strong_value = float(os_stats.iloc[-1])
        finding = (
            f"新手玩家（等级≤10）占比 {low_level_share:.1f}%，其中 {stuck_players} 人单次在线超过 30 分钟"
            f"但等级仍停留在 10 级以内；{weak_os} 端平均在线 {weak_value:.0f} 分钟，"
            f"低于 {strong_os} 端的 {strong_value:.0f} 分钟。"
        )
        suggestion = (
            f"建议优先排查 {weak_os} 端的加载耗时与卡顿，并在等级 5 前后加入「首胜奖励 + 引导加速」，"
            "结合关卡漏斗埋点定位新手流失节点。"
        )
        metric = {
            "label": "端间在线时长差",
            "value": f"{abs(strong_value - weak_value):.0f} 分钟",
        }
    else:
        platform = str(os_stats.index[0]) if len(os_stats) else "单一"
        finding = (
            f"当前样本仅覆盖 {platform} 平台，新手玩家（等级≤10）占比 {low_level_share:.1f}%，"
            f"其中 {stuck_players} 人长时间停留低等级。"
        )
        suggestion = "建议补充双端数据对比，并在等级 5 前后加入首胜奖励与新手引导加速，降低前期流失。"
        metric = {"label": "低等级玩家占比", "value": f"{low_level_share:.1f}%"}

    return {
        "id": "engagement",
        "level": "warning" if stuck_players > 0 else "success",
        "title": "平台体验与新手引导",
        "finding": finding,
        "suggestion": suggestion,
        "metric": metric,
    }


def build_rule_insights(dataframe: pd.DataFrame, metrics: dict) -> list[dict]:
    """始终返回 3 条规则洞察：数据质量（有修复时）+ 市场 + 付费 / 新手体验。"""

    candidates: list[Optional[dict]] = [
        _quality_insight(metrics),
        _market_insight(dataframe),
        _payer_insight(dataframe),
        _engagement_insight(dataframe),
    ]
    insights = [item for item in candidates if item is not None]
    return insights[:3]


def build_insights(dataframe: pd.DataFrame, metrics: dict) -> list[dict]:
    """兼容旧调用：只使用规则引擎，始终返回 3 条洞察。

    新增调用请使用 :func:`generate_insights`，它会在配置 LLM 时优先走大模型，
    并在任意异常时自动降级回本函数的结果。
    """

    return build_rule_insights(dataframe, metrics)


BAND_RANGES = (
    ("1-10", 1, 10),
    ("11-20", 11, 20),
    ("21-40", 21, 40),
    ("41+", 41, None),
)


def _safe_number(value: Any, default: float = 0.0) -> float:
    """把任意值安全转成有限浮点数，失败或 NaN / Inf 时返回默认值。"""

    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def _round_number(value: Any, digits: int = 2) -> float:
    return round(_safe_number(value), digits)


def _int_number(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _clip_text(value: Any, limit: int) -> str:
    """裁掉首尾空白并按字符数截断，避免 Prompt 被超长文本放大。"""

    text = "" if value is None else str(value)
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: max(limit - 1, 0)] + "…"


def build_prompt_summary(
    dataframe: pd.DataFrame,
    metrics: dict,
    warnings: Optional[list[str]] = None,
) -> dict:
    """把清洗结果压缩成可直接放进 Prompt 的统计摘要（不含明细表）。

    - 只输出聚合值、Top 分组与最多 3 行脱敏样本（不含 player_id）；
    - 序列化后控制在 ``MAX_PROMPT_CHARS`` 字符以内，降低 Token 成本；
    - 对空数据 / 缺列保持宽容，永不抛出异常。
    """

    metrics = metrics if isinstance(metrics, dict) else {}
    frame = dataframe if isinstance(dataframe, pd.DataFrame) else pd.DataFrame()
    columns = set(frame.columns)
    row_count = int(len(frame))

    summary: dict[str, Any] = {
        "dataset": {
            "raw_rows": _int_number(metrics.get("raw_total"), row_count),
            "clean_rows": _int_number(metrics.get("clean_total"), row_count),
            "raw_health": _round_number(metrics.get("raw_health"), 1),
            "clean_health": _round_number(metrics.get("clean_health"), 1),
            "health_delta": _round_number(metrics.get("health_delta"), 1),
        },
        "repairs": {
            "repaired_count": _int_number(metrics.get("repaired_count")),
            "missing_filled": _int_number(metrics.get("missing_filled")),
            "anomalies_fixed": _int_number(metrics.get("anomalies_fixed")),
            "format_normalized": _int_number(metrics.get("format_normalized")),
            "duplicate_removed": _int_number(metrics.get("duplicate_removed")),
            "remaining_issue_cells": _int_number(metrics.get("remaining_issue_cells")),
        },
    }

    warning_list = [
        _clip_text(item, MAX_WARNING_CHARS)
        for item in (warnings or [])
        if str(item).strip()
    ][:MAX_WARNINGS]
    if warning_list:
        summary["warnings"] = warning_list

    if row_count == 0 or not {"country", "iap_amount"} <= columns:
        summary["note"] = "样本为空或聚合字段不足，仅提供修复统计"
        return _trim_summary_for_prompt(summary)

    total_revenue = _round_number(frame["iap_amount"].sum())

    paying = frame[frame["iap_amount"] > 0]
    paying_revenue = _safe_number(paying["iap_amount"].sum())
    paying_count = int(len(paying))
    top_payer_count = max(1, int(round(paying_count * 0.2))) if paying_count else 0
    top_payer_share = 0.0
    if paying_count and paying_revenue > 0:
        top_payer_revenue = _safe_number(
            paying["iap_amount"].sort_values(ascending=False).head(top_payer_count).sum()
        )
        top_payer_share = _pct(top_payer_revenue, paying_revenue)
    summary["payer"] = {
        "paying_players": paying_count,
        "payer_ratio_pct": _round_number(_pct(paying_count, row_count), 1),
        "arppu": _round_number(paying_revenue / paying_count if paying_count else 0.0),
        "total_revenue": total_revenue,
        "top20_share_pct": _round_number(top_payer_share, 1),
    }

    revenue_by_country = (
        frame.groupby("country")["iap_amount"].sum().sort_values(ascending=False)
    )
    players_by_country = frame.groupby("country").size()
    session_by_country = (
        frame.groupby("country")["session_duration"].mean()
        if "session_duration" in columns
        else None
    )
    top_revenue_rows = []
    for country, revenue in revenue_by_country.head(TOP_GROUP_LIMIT).items():
        top_revenue_rows.append(
            {
                "country": _clip_text(country, 24),
                "players": _int_number(players_by_country.get(country, 0)),
                "revenue": _round_number(revenue),
                "avg_session_minutes": _round_number(
                    session_by_country.get(country, 0.0)
                    if session_by_country is not None
                    else 0.0,
                    1,
                ),
                "revenue_share_pct": _round_number(
                    _pct(_safe_number(revenue), total_revenue), 1
                ),
            }
        )
    top_player_rows = [
        {"country": _clip_text(country, 24), "players": _int_number(count)}
        for country, count in players_by_country.sort_values(ascending=False)
        .head(TOP_GROUP_LIMIT)
        .items()
    ]
    summary["country"] = {
        "count": _int_number(frame["country"].nunique(dropna=True)),
        "top_by_revenue": top_revenue_rows,
        "top_by_players": top_player_rows,
    }

    engagement: dict[str, Any] = {}
    if "session_duration" in columns:
        sessions = pd.to_numeric(frame["session_duration"], errors="coerce").dropna()
        engagement["avg_session_minutes"] = (
            _round_number(sessions.mean(), 1) if not sessions.empty else 0.0
        )
        engagement["median_session_minutes"] = (
            _round_number(sessions.median(), 1) if not sessions.empty else 0.0
        )
    if {"level_reached", "session_duration"} <= columns:
        levels = pd.to_numeric(frame["level_reached"], errors="coerce").fillna(0)
        sessions = pd.to_numeric(frame["session_duration"], errors="coerce").fillna(0)
        low_level_mask = levels <= 10
        engagement["low_level_player_pct"] = _round_number(
            _pct(int(low_level_mask.sum()), row_count), 1
        )
        engagement["stuck_players"] = int((low_level_mask & (sessions >= 30)).sum())
    if {"device_os", "session_duration"} <= columns:
        os_group = (
            frame.groupby("device_os")
            .agg(
                players=("session_duration", "size"),
                avg_session=("session_duration", "mean"),
            )
            .sort_values("avg_session", ascending=False)
            .head(TOP_GROUP_LIMIT)
        )
        engagement["by_os"] = [
            {
                "os": _clip_text(index, 24),
                "players": _int_number(values["players"]),
                "avg_session_minutes": _round_number(values["avg_session"], 1),
            }
            for index, values in os_group.iterrows()
        ]
    if engagement:
        summary["engagement"] = engagement

    if "level_reached" in columns and row_count:
        levels = pd.to_numeric(frame["level_reached"], errors="coerce")
        bands: dict[str, Any] = {}
        for label, lower, upper in BAND_RANGES:
            mask = levels >= lower
            if upper is not None:
                mask = mask & (levels <= upper)
            count = int(mask.sum())
            bands[label] = {
                "count": count,
                "pct": _round_number(_pct(count, row_count), 1),
            }
        summary["levels"] = bands

    if "last_login" in columns:
        parsed = pd.to_datetime(frame["last_login"], errors="coerce")
        valid = parsed.dropna()
        if not valid.empty:
            summary["login_window"] = {
                "min": valid.min().strftime("%Y-%m-%d %H:%M"),
                "max": valid.max().strftime("%Y-%m-%d %H:%M"),
            }

    sample_rows = []
    for record in frame.head(MAX_SAMPLE_ROWS).to_dict(orient="records"):
        row: dict[str, Any] = {}
        for field_name in REQUIRED_COLUMNS:
            if field_name == "player_id" or field_name not in record:
                continue
            value = json_safe(record[field_name])
            row[field_name] = (
                _clip_text(value, MAX_SAMPLE_TEXT_CHARS)
                if isinstance(value, str)
                else value
            )
        sample_rows.append(row)
    if sample_rows:
        summary["sample_rows"] = sample_rows

    return _trim_summary_for_prompt(summary)


def _summary_chars(summary: dict) -> int:
    return len(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))


def _trim_summary_for_prompt(summary: dict) -> dict:
    """按重要性逐级裁剪摘要，确保序列化后不超过 Prompt 字符上限。"""

    trimmed = copy.deepcopy(summary)
    if _summary_chars(trimmed) <= MAX_PROMPT_CHARS:
        return trimmed

    if "sample_rows" in trimmed:
        trimmed["sample_rows"] = trimmed["sample_rows"][:1]
    if _summary_chars(trimmed) <= MAX_PROMPT_CHARS:
        return trimmed

    trimmed.pop("sample_rows", None)
    if _summary_chars(trimmed) <= MAX_PROMPT_CHARS:
        return trimmed

    country = trimmed.get("country")
    if isinstance(country, dict):
        country["top_by_revenue"] = country.get("top_by_revenue", [])[:3]
        country["top_by_players"] = country.get("top_by_players", [])[:3]
    if _summary_chars(trimmed) <= MAX_PROMPT_CHARS:
        return trimmed

    if "warnings" in trimmed:
        trimmed["warnings"] = trimmed["warnings"][:1]
    if _summary_chars(trimmed) <= MAX_PROMPT_CHARS:
        return trimmed

    # 最后一次兜底：只保留核心统计，保证 Prompt 体积始终可控
    trimmed.pop("country", None)
    trimmed.pop("sample_rows", None)
    trimmed["note"] = "统计摘要已裁剪以控制 Token 成本"
    return trimmed


def _build_messages(summary: dict) -> list[dict]:
    """构造 OpenAI 兼容的 chat messages，输入只有聚合摘要。"""

    summary_text = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
    user_prompt = (
        "以下是服务端聚合后的统计摘要（已脱敏，不含明细表），请据此生成 3 条洞察：\n"
        f"{summary_text}\n\n"
        "再次强调：只输出严格 JSON 对象，不要 Markdown 代码块，不要任何解释文字。"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def _read_float_env(name: str, default: float, minimum: float, maximum: float) -> float:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    value = _safe_number(raw, default)
    return min(max(value, minimum), maximum)


def _read_int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    value = _int_number(raw, default)
    return min(max(value, minimum), maximum)


@dataclass(frozen=True)
class LLMConfig:
    """OpenAI 兼容 Chat Completions 配置。"""

    api_key: str
    base_url: str
    model: str
    timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS
    max_tokens: int = DEFAULT_LLM_MAX_TOKENS
    temperature: float = LLM_TEMPERATURE

    @property
    def endpoint(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"


def resolve_llm_config() -> tuple[Optional[LLMConfig], Optional[str], Optional[str]]:
    """读取环境变量并返回 (配置, 降级原因码, 中文说明)。

    - 返回 ``(config, None, None)`` 表示可以调用 LLM；
    - 返回 ``(None, "llm_disabled" | "llm_not_configured", 说明)`` 表示应直接走规则引擎。
    """

    enabled_raw = (os.getenv(LLM_ENV_ENABLED) or "").strip().lower()
    if enabled_raw in DISABLED_VALUES:
        return None, "llm_disabled", f"{LLM_ENV_ENABLED} 已关闭"

    api_key = (os.getenv(LLM_ENV_API_KEY) or "").strip()
    base_url = (os.getenv(LLM_ENV_BASE_URL) or "").strip()
    model = (os.getenv(LLM_ENV_MODEL) or "").strip()

    missing = []
    if not api_key:
        missing.append(LLM_ENV_API_KEY)
    if not base_url:
        missing.append(LLM_ENV_BASE_URL)
    if not model:
        missing.append(LLM_ENV_MODEL)
    if missing:
        return None, "llm_not_configured", f"缺少 {'、'.join(missing)}"

    if not base_url.startswith(("http://", "https://")):
        return (
            None,
            "llm_not_configured",
            f"{LLM_ENV_BASE_URL} 必须以 http:// 或 https:// 开头",
        )

    config = LLMConfig(
        api_key=api_key,
        base_url=base_url,
        model=model,
        timeout_seconds=_read_float_env(
            LLM_ENV_TIMEOUT,
            DEFAULT_LLM_TIMEOUT_SECONDS,
            MIN_LLM_TIMEOUT_SECONDS,
            MAX_LLM_TIMEOUT_SECONDS,
        ),
        max_tokens=_read_int_env(
            LLM_ENV_MAX_TOKENS,
            DEFAULT_LLM_MAX_TOKENS,
            MIN_LLM_MAX_TOKENS,
            MAX_LLM_MAX_TOKENS,
        ),
    )
    return config, None, None


class LLMRequestError(Exception):
    """LLM 调用/解析失败的统一异常，携带稳定的原因码。"""

    def __init__(self, code: str, detail: str, status: Optional[int] = None) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status = status


def _post_chat_completion(config: LLMConfig, messages: list[dict]) -> dict:
    """用标准库 urllib 调用 OpenAI 兼容接口，并把底层异常映射成稳定原因码。"""

    body = {
        "model": config.model,
        "messages": messages,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "stream": False,
    }
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urlrequest.Request(
        config.endpoint,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {config.api_key}",
            "User-Agent": "SmartClean-AI/1.0",
        },
        method="POST",
    )

    try:
        context = ssl.create_default_context()
        with urlrequest.urlopen(
            request,
            timeout=config.timeout_seconds,
            context=context,
        ) as response:
            raw = response.read()
    except (socket.timeout, TimeoutError) as exc:
        raise LLMRequestError(
            "llm_timeout",
            f"LLM 请求超时（{config.timeout_seconds:.1f}s）",
        ) from exc
    except urlerror.HTTPError as exc:
        raise LLMRequestError(
            "llm_http_error",
            f"LLM 接口返回 HTTP {exc.code}",
            status=exc.code,
        ) from exc
    except urlerror.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise LLMRequestError(
                "llm_timeout",
                f"LLM 请求超时（{config.timeout_seconds:.1f}s）",
            ) from exc
        raise LLMRequestError("llm_network_error", f"LLM 网络请求失败：{reason}") from exc
    except (ssl.SSLError, http.client.HTTPException, OSError) as exc:
        raise LLMRequestError("llm_network_error", f"LLM 网络请求异常：{exc}") from exc

    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LLMRequestError("llm_invalid_json", "LLM 接口响应不是合法 JSON") from exc


def _extract_content(response: Any) -> str:
    """从 Chat Completions 响应中取出文本内容，兼容 content 为分段数组的返回。"""

    if not isinstance(response, dict):
        raise LLMRequestError("llm_empty_response", "LLM 接口响应结构不是 JSON 对象")
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise LLMRequestError("llm_empty_response", "LLM 响应缺少 choices")
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None

    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                text = part.get("text") or part.get("content")
                if isinstance(text, str):
                    parts.append(text)
            elif isinstance(part, str):
                parts.append(part)
        content = "".join(parts)

    if not isinstance(content, str) or not content.strip():
        raise LLMRequestError("llm_empty_response", "LLM 返回内容为空")
    return content


def _extract_usage(response: Any) -> Optional[dict]:
    """尽量提取 token 用量，缺失时返回 None（不影响洞察生成）。"""

    if not isinstance(response, dict):
        return None
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return None
    tokens = {
        "prompt": _int_number(usage.get("prompt_tokens")),
        "completion": _int_number(usage.get("completion_tokens")),
        "total": _int_number(usage.get("total_tokens")),
    }
    return tokens if any(tokens.values()) else None


def _parse_json_content(text: str) -> Any:
    """解析 LLM 输出：兼容 ```json 围栏与前后寒暄文本。"""

    stripped = (text or "").strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", stripped)
        if stripped.endswith("```"):
            stripped = stripped[:-3].rstrip()

    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        pass

    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end <= start:
        raise LLMRequestError("llm_invalid_json", "LLM 返回内容不是合法 JSON")
    try:
        return json.loads(stripped[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMRequestError("llm_invalid_json", "LLM 返回内容不是合法 JSON") from exc


def _require_text(item: dict, key: str, index: int) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise LLMRequestError(
            "llm_schema_mismatch",
            f"第 {index + 1} 条洞察缺少有效字段 {key}",
        )
    return value.strip()


def _slug_id(value: Any, fallback: str) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^a-z0-9_-]+", "-", text).strip("-_")
    return text or fallback


def _normalize_insights(payload: Any) -> list[dict]:
    """校验并规范化 LLM 洞察：字段不符时抛出 schema mismatch，由调用方降级。"""

    items = payload.get("insights") if isinstance(payload, dict) else payload
    if not isinstance(items, list) or len(items) < 3:
        raise LLMRequestError("llm_schema_mismatch", "LLM 未返回 3 条洞察")

    normalized: list[dict] = []
    used_ids: set[str] = set()
    for index, item in enumerate(items[:3]):
        if not isinstance(item, dict):
            raise LLMRequestError(
                "llm_schema_mismatch",
                f"第 {index + 1} 条洞察不是 JSON 对象",
            )

        title = _require_text(item, "title", index)
        finding = _require_text(item, "finding", index)
        suggestion = _require_text(item, "suggestion", index)

        level = str(item.get("level") or "").strip().lower()
        if level not in INSIGHT_LEVELS:
            raise LLMRequestError(
                "llm_schema_mismatch",
                f"第 {index + 1} 条洞察 level 不在允许范围",
            )

        metric = item.get("metric")
        if not isinstance(metric, dict):
            raise LLMRequestError(
                "llm_schema_mismatch",
                f"第 {index + 1} 条洞察缺少 metric 对象",
            )
        label = metric.get("label")
        if not isinstance(label, str) or not label.strip():
            raise LLMRequestError(
                "llm_schema_mismatch",
                f"第 {index + 1} 条洞察 metric.label 无效",
            )
        raw_value = metric.get("value")
        if isinstance(raw_value, str):
            value_text = raw_value.strip()
        elif raw_value is None:
            value_text = ""
        else:
            value_text = str(raw_value).strip()
        if not value_text:
            raise LLMRequestError(
                "llm_schema_mismatch",
                f"第 {index + 1} 条洞察 metric.value 无效",
            )

        base_id = _slug_id(item.get("id"), f"insight-{index + 1}")
        unique_id = base_id
        suffix = 2
        while unique_id in used_ids:
            unique_id = f"{base_id}-{suffix}"
            suffix += 1
        used_ids.add(unique_id)

        normalized.append(
            {
                "id": unique_id,
                "level": level,
                "title": _clip_text(title, MAX_TITLE_CHARS),
                "finding": _clip_text(finding, MAX_FINDING_CHARS),
                "suggestion": _clip_text(suggestion, MAX_SUGGESTION_CHARS),
                "metric": {
                    "label": _clip_text(label, MAX_METRIC_LABEL_CHARS),
                    "value": _clip_text(value_text, MAX_METRIC_VALUE_CHARS),
                },
            }
        )
    return normalized


@dataclass
class InsightBundle:
    """一次洞察生成的结果与来源元数据（API 响应只追加元数据，不破坏契约）。"""

    insights: list[dict]
    source: str
    reason: Optional[str] = None
    detail: Optional[str] = None
    model: Optional[str] = None
    latency_ms: Optional[float] = None
    prompt_chars: int = 0
    tokens: Optional[dict] = None

    def meta(self) -> dict:
        return {
            "source": self.source,
            "reason": self.reason,
            "detail": self.detail,
            "model": self.model,
            "latency_ms": (
                round(self.latency_ms, 1) if self.latency_ms is not None else None
            ),
            "prompt_chars": self.prompt_chars,
            "tokens": self.tokens,
        }

    def log_entry(self) -> dict:
        latency = round(self.latency_ms or 0.0, 1)
        if self.source == "llm":
            message = (
                f"LLM 洞察生成成功（模型 {self.model}，摘要 {self.prompt_chars} 字符，"
                f"耗时 {latency:.0f} ms）"
            )
            level = "success"
        elif self.reason == "llm_not_configured":
            message = f"未配置 LLM（{self.detail}），使用内置规则引擎生成 3 条洞察"
            level = "info"
        elif self.reason == "llm_disabled":
            message = "LLM 已关闭，使用内置规则引擎生成 3 条洞察"
            level = "info"
        elif self.reason:
            message = (
                f"LLM 洞察失败（{self.reason}：{self.detail}），"
                "已降级为内置规则引擎生成 3 条洞察"
            )
            level = "warn"
        else:
            message = "使用内置规则引擎生成 3 条洞察"
            level = "info"
        return {"step": "AI 洞察", "message": message, "ms": latency, "level": level}


def generate_insights(
    dataframe: pd.DataFrame,
    metrics: dict,
    *,
    warnings: Optional[list[str]] = None,
    config: Optional[LLMConfig] = None,
    chat_client: Optional[ChatClient] = None,
) -> InsightBundle:
    """生成 3 条业务洞察：优先 LLM，任何异常自动降级为规则引擎。

    参数说明：
    - ``config`` / ``chat_client`` 仅用于测试注入；生产环境从环境变量读取配置；
    - 无论 LLM 是否可用，返回值中的 ``insights`` 始终是结构一致的 3 条洞察；
    - ``meta()`` 与 ``log_entry()`` 用于把来源与降级原因暴露给调用方。
    """

    rule_insights = build_rule_insights(dataframe, metrics)
    fallback = InsightBundle(insights=rule_insights, source="rule")

    resolved = config
    if resolved is None:
        resolved, reason, detail = resolve_llm_config()
        if resolved is None:
            fallback.reason = reason
            fallback.detail = detail
            return fallback

    client = chat_client or _post_chat_completion
    latency_ms: Optional[float] = None
    prompt_chars = 0
    try:
        summary = build_prompt_summary(dataframe, metrics, warnings=warnings)
        messages = _build_messages(summary)
        prompt_chars = _summary_chars(summary)

        started = time.perf_counter()
        try:
            response = client(resolved, messages)
        finally:
            latency_ms = round((time.perf_counter() - started) * 1000, 1)

        content = _extract_content(response)
        payload = _parse_json_content(content)
        insights = _normalize_insights(payload)
        return InsightBundle(
            insights=insights,
            source="llm",
            model=resolved.model,
            latency_ms=latency_ms,
            prompt_chars=prompt_chars,
            tokens=_extract_usage(response),
        )
    except LLMRequestError as exc:
        logger.warning(
            "LLM insight degraded (%s) model=%s: %s",
            exc.code,
            resolved.model,
            exc.detail,
        )
        return InsightBundle(
            insights=rule_insights,
            source="rule",
            reason=exc.code,
            detail=exc.detail,
            model=resolved.model,
            latency_ms=latency_ms,
            prompt_chars=prompt_chars,
        )
    except Exception as exc:  # pragma: no cover - 防御性兜底，保证接口稳定
        logger.exception("Unexpected LLM insight failure, fallback to rule engine")
        return InsightBundle(
            insights=rule_insights,
            source="rule",
            reason="llm_exception",
            detail=f"{type(exc).__name__}: {exc}",
            model=resolved.model,
            latency_ms=latency_ms,
            prompt_chars=prompt_chars,
        )
