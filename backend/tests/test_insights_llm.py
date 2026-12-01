"""洞察模块 LLM 模式、结构化输出与规则引擎降级测试。

覆盖重点：
- 未配置 Key / Base URL / Model 时直接走规则引擎；
- LLM 返回非法 JSON、结构不符、超时、HTTP 错误时自动降级；
- 正常 JSON 的字段校验与规范化；
- Prompt 只包含聚合摘要，体积受控；
- /api/clean-data 响应保持向后兼容并携带 insight_meta。
"""

from __future__ import annotations

import json
import os
import socket
import unittest
from unittest.mock import patch
from urllib import error as urlerror

import pandas as pd

from app import insights, main
from app.cleaner import REQUIRED_COLUMNS, clean_dataframe
from app.insights import (
    DEFAULT_LLM_MAX_TOKENS,
    LLM_ENV_API_KEY,
    LLM_ENV_BASE_URL,
    LLM_ENV_ENABLED,
    LLM_ENV_MAX_TOKENS,
    LLM_ENV_MODEL,
    LLM_ENV_TIMEOUT,
    MAX_PROMPT_CHARS,
    MAX_SAMPLE_ROWS,
    MAX_SAMPLE_TEXT_CHARS,
    LLMConfig,
    LLMRequestError,
    build_insights,
    build_prompt_summary,
    generate_insights,
    resolve_llm_config,
)
from app.main import CleanRequest, clean_data

LLM_ENV_KEYS = (
    LLM_ENV_ENABLED,
    LLM_ENV_API_KEY,
    LLM_ENV_BASE_URL,
    LLM_ENV_MODEL,
    LLM_ENV_TIMEOUT,
    LLM_ENV_MAX_TOKENS,
)

FULL_LLM_ENV = {
    LLM_ENV_API_KEY: "sk-test-secret",
    LLM_ENV_BASE_URL: "https://llm.example.com/v1",
    LLM_ENV_MODEL: "test-model",
}


def llm_env(**overrides: str):
    """隔离 LLM 相关环境变量，未被覆盖的键统一置空。"""

    values = {key: "" for key in LLM_ENV_KEYS}
    values.update(overrides)
    return patch.dict(os.environ, values, clear=False)


def llm_config(**overrides) -> LLMConfig:
    data = dict(FULL_LLM_ENV)
    data["api_key"] = data.pop(LLM_ENV_API_KEY)
    data["base_url"] = data.pop(LLM_ENV_BASE_URL)
    data["model"] = data.pop(LLM_ENV_MODEL)
    data.update(overrides)
    return LLMConfig(**data)


def dirty_rows() -> list[dict]:
    return [
        {
            "player_id": "PLY-1",
            "country": None,
            "device_os": "   ",
            "level_reached": 25,
            "iap_amount": None,
            "session_duration": 40,
            "last_login": None,
        },
        {
            "player_id": "PLY-2",
            "country": " br ",
            "device_os": "ios",
            "level_reached": None,
            "iap_amount": -4.99,
            "session_duration": 1440,
            "last_login": "2024/03/06",
        },
        {
            "player_id": "PLY-3",
            "country": "US",
            "device_os": "Android",
            "level_reached": 12,
            "iap_amount": 9.99,
            "session_duration": 30,
            "last_login": "invalid-date",
        },
    ]


def build_clean_dataset() -> tuple[pd.DataFrame, dict]:
    dataframe = pd.DataFrame(dirty_rows(), columns=REQUIRED_COLUMNS)
    cleaned, payload = clean_dataframe(dataframe)
    return cleaned, payload


def sample_insights() -> list[dict]:
    return [
        {
            "id": "quality",
            "level": "critical",
            "title": "数据质量诊断",
            "finding": "本次共修复 12 处数据问题，剩余问题单元格 0 个。",
            "suggestion": "在数据接入层增加金额非负与日期格式校验。",
            "metric": {"label": "累计修复", "value": "12 处"},
        },
        {
            "id": "market",
            "level": "opportunity",
            "title": "核心市场流水洞察",
            "finding": "US 市场以 42.0% 的流水占比位列第一。",
            "suggestion": "围绕 US 市场做首充礼包与本地化活动 A/B 测试。",
            "metric": {"label": "Top 市场流水占比", "value": "US · 42.0%"},
        },
        {
            "id": "payer",
            "level": "warning",
            "title": "付费结构与鲸鱼玩家",
            "finding": "付费率 43.8%，ARPPU 16.69 美元，Top 20% 贡献 37.4%。",
            "suggestion": "扩大中间层付费人数，降低对少数鲸鱼玩家的依赖。",
            "metric": {"label": "付费率", "value": "43.8%"},
        },
    ]


def chat_response(content: str, usage: dict | None = None) -> dict:
    response: dict = {"choices": [{"message": {"content": content}}]}
    if usage is not None:
        response["usage"] = usage
    return response


def json_client(content: str, usage: dict | None = None):
    def _client(config: LLMConfig, messages: list[dict]) -> dict:
        return chat_response(content, usage)

    return _client


class _FakeHTTPResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args) -> bool:
        return False


class ConfigResolutionTest(unittest.TestCase):
    def test_missing_all_llm_env_falls_back_to_rule_without_calling_client(self) -> None:
        cleaned, payload = build_clean_dataset()
        calls: list[str] = []

        def client(config: LLMConfig, messages: list[dict]) -> dict:
            calls.append(config.model)
            raise AssertionError("未配置 LLM 时不应发起调用")

        with llm_env():
            bundle = generate_insights(
                cleaned, payload["metrics"], chat_client=client
            )

        self.assertEqual(bundle.source, "rule")
        self.assertEqual(bundle.reason, "llm_not_configured")
        self.assertIn(LLM_ENV_API_KEY, bundle.detail or "")
        self.assertEqual(calls, [])
        self.assertEqual(len(bundle.insights), 3)
        self.assertEqual(bundle.meta()["source"], "rule")
        self.assertIsNone(bundle.meta()["model"])

    def test_missing_base_url_reports_exact_variable(self) -> None:
        cleaned, payload = build_clean_dataset()
        env = {
            LLM_ENV_API_KEY: "sk-test",
            LLM_ENV_MODEL: "test-model",
        }
        with llm_env(**env):
            bundle = generate_insights(cleaned, payload["metrics"])

        self.assertEqual(bundle.source, "rule")
        self.assertIn(LLM_ENV_BASE_URL, bundle.detail or "")
        self.assertNotIn(LLM_ENV_API_KEY, bundle.detail or "")

    def test_missing_model_reports_exact_variable(self) -> None:
        cleaned, payload = build_clean_dataset()
        env = {
            LLM_ENV_API_KEY: "sk-test",
            LLM_ENV_BASE_URL: "https://llm.example.com/v1",
        }
        with llm_env(**env):
            bundle = generate_insights(cleaned, payload["metrics"])

        self.assertEqual(bundle.source, "rule")
        self.assertIn(LLM_ENV_MODEL, bundle.detail or "")

    def test_explicit_disable_wins_even_when_configured(self) -> None:
        cleaned, payload = build_clean_dataset()

        def client(config: LLMConfig, messages: list[dict]) -> dict:
            raise AssertionError("显式关闭 LLM 后不应发起调用")

        with llm_env(**{**FULL_LLM_ENV, LLM_ENV_ENABLED: "0"}):
            bundle = generate_insights(
                cleaned, payload["metrics"], chat_client=client
            )

        self.assertEqual(bundle.source, "rule")
        self.assertEqual(bundle.reason, "llm_disabled")
        self.assertEqual(bundle.log_entry()["level"], "info")

    def test_invalid_base_url_scheme_is_rejected(self) -> None:
        with llm_env(**{**FULL_LLM_ENV, LLM_ENV_BASE_URL: "ftp://llm.example.com"}):
            config, reason, detail = resolve_llm_config()

        self.assertIsNone(config)
        self.assertEqual(reason, "llm_not_configured")
        self.assertIn("http", detail or "")

    def test_config_reads_env_and_clamps_values(self) -> None:
        env = {
            **FULL_LLM_ENV,
            LLM_ENV_TIMEOUT: "0.2",
            LLM_ENV_MAX_TOKENS: "99999",
        }
        with llm_env(**env):
            config, reason, detail = resolve_llm_config()

        self.assertIsNone(reason)
        self.assertIsNone(detail)
        self.assertIsNotNone(config)
        self.assertEqual(config.timeout_seconds, 1.0)
        self.assertEqual(config.max_tokens, 2000)
        self.assertTrue(config.endpoint.endswith("/v1/chat/completions"))

    def test_endpoint_accepts_full_chat_completions_url(self) -> None:
        config = llm_config(base_url="https://llm.example.com/v1/chat/completions")
        self.assertEqual(
            config.endpoint, "https://llm.example.com/v1/chat/completions"
        )


class RuleEngineCompatibilityTest(unittest.TestCase):
    def test_build_insights_still_returns_three_rule_items(self) -> None:
        cleaned, payload = build_clean_dataset()
        insights_list = build_insights(cleaned, payload["metrics"])

        self.assertEqual(len(insights_list), 3)
        for item in insights_list:
            self.assertEqual(
                set(item),
                {"id", "level", "title", "finding", "suggestion", "metric"},
            )
            self.assertIn(item["level"], insights.INSIGHT_LEVELS)


class LLMHappyPathTest(unittest.TestCase):
    def test_valid_json_returns_llm_bundle(self) -> None:
        cleaned, payload = build_clean_dataset()
        content = json.dumps({"insights": sample_insights()}, ensure_ascii=False)
        usage = {"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200}

        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client(content, usage),
        )

        self.assertEqual(bundle.source, "llm")
        self.assertIsNone(bundle.reason)
        self.assertIsNone(bundle.detail)
        self.assertEqual(bundle.model, "test-model")
        self.assertEqual(len(bundle.insights), 3)
        self.assertEqual(bundle.tokens, {"prompt": 120, "completion": 80, "total": 200})
        self.assertGreater(bundle.prompt_chars, 0)
        self.assertLessEqual(bundle.prompt_chars, MAX_PROMPT_CHARS)
        self.assertIsNotNone(bundle.latency_ms)
        self.assertEqual(bundle.log_entry()["level"], "success")

        for item in bundle.insights:
            self.assertEqual(
                set(item),
                {"id", "level", "title", "finding", "suggestion", "metric"},
            )
            self.assertIn(item["level"], insights.INSIGHT_LEVELS)
            self.assertTrue(item["title"])
            self.assertTrue(item["finding"])
            self.assertTrue(item["suggestion"])
            self.assertTrue(item["metric"]["label"])
            self.assertTrue(item["metric"]["value"])

    def test_client_receives_aggregated_summary_only(self) -> None:
        cleaned, payload = build_clean_dataset()
        captured: dict = {}

        def client(config: LLMConfig, messages: list[dict]) -> dict:
            captured["messages"] = messages
            return chat_response(json.dumps({"insights": sample_insights()}, ensure_ascii=False))

        generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=client,
        )

        messages = captured["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("JSON", messages[0]["content"])
        user_prompt = messages[1]["content"]
        self.assertNotIn("player_id", user_prompt)
        self.assertNotIn("PLY-", user_prompt)
        self.assertLessEqual(len(user_prompt), MAX_PROMPT_CHARS + 300)

    def test_fenced_json_is_accepted(self) -> None:
        cleaned, payload = build_clean_dataset()
        content = (
            "```json\n"
            + json.dumps({"insights": sample_insights()}, ensure_ascii=False)
            + "\n```"
        )

        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client(content),
        )

        self.assertEqual(bundle.source, "llm")
        self.assertEqual(len(bundle.insights), 3)

    def test_extra_fields_dropped_and_metric_value_normalized(self) -> None:
        cleaned, payload = build_clean_dataset()
        items = sample_insights()
        items[0]["metric"]["value"] = 12.5
        items[0]["title"] = "  数据质量诊断  "
        items[0]["extra"] = "应该被丢弃"
        content = json.dumps({"insights": items}, ensure_ascii=False)

        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client(content),
        )

        self.assertEqual(bundle.source, "llm")
        first = bundle.insights[0]
        self.assertEqual(first["title"], "数据质量诊断")
        self.assertEqual(first["metric"]["value"], "12.5")
        self.assertNotIn("extra", first)

    def test_more_than_three_insights_are_trimmed_and_ids_deduped(self) -> None:
        cleaned, payload = build_clean_dataset()
        items = sample_insights() + [dict(sample_insights()[0])]
        for item in items:
            item["id"] = "market"
        content = json.dumps({"insights": items}, ensure_ascii=False)

        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client(content),
        )

        self.assertEqual(bundle.source, "llm")
        self.assertEqual(len(bundle.insights), 3)
        self.assertEqual(
            [item["id"] for item in bundle.insights],
            ["market", "market-2", "market-3"],
        )


class LLMFallbackTest(unittest.TestCase):
    def assert_rule_fallback(
        self,
        bundle,
        reason: str,
        cleaned: pd.DataFrame,
        payload: dict,
    ) -> None:
        self.assertEqual(bundle.source, "rule")
        self.assertEqual(bundle.reason, reason)
        self.assertEqual(len(bundle.insights), 3)
        self.assertEqual(
            bundle.insights, build_insights(cleaned, payload["metrics"])
        )
        self.assertEqual(bundle.log_entry()["level"], "warn")

    def test_invalid_json_text_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()
        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client("抱歉，我无法基于这些数据生成洞察。"),
        )

        self.assert_rule_fallback(bundle, "llm_invalid_json", cleaned, payload)

    def test_fewer_than_three_insights_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()
        content = json.dumps({"insights": sample_insights()[:2]}, ensure_ascii=False)
        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client(content),
        )

        self.assert_rule_fallback(bundle, "llm_schema_mismatch", cleaned, payload)

    def test_missing_suggestion_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()
        items = sample_insights()
        items[1]["suggestion"] = ""
        content = json.dumps({"insights": items}, ensure_ascii=False)
        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client(content),
        )

        self.assert_rule_fallback(bundle, "llm_schema_mismatch", cleaned, payload)

    def test_invalid_level_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()
        items = sample_insights()
        items[0]["level"] = "high"
        content = json.dumps({"insights": items}, ensure_ascii=False)
        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client(content),
        )

        self.assert_rule_fallback(bundle, "llm_schema_mismatch", cleaned, payload)

    def test_missing_metric_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()
        items = sample_insights()
        items[2].pop("metric")
        content = json.dumps({"insights": items}, ensure_ascii=False)
        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=json_client(content),
        )

        self.assert_rule_fallback(bundle, "llm_schema_mismatch", cleaned, payload)

    def test_empty_choices_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()
        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=lambda config, messages: {"choices": []},
        )

        self.assert_rule_fallback(bundle, "llm_empty_response", cleaned, payload)

    def test_client_timeout_error_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()

        def client(config: LLMConfig, messages: list[dict]) -> dict:
            raise LLMRequestError("llm_timeout", "LLM 请求超时（8.0s）")

        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=client,
        )

        self.assert_rule_fallback(bundle, "llm_timeout", cleaned, payload)
        self.assertIn("超时", bundle.detail or "")

    def test_client_http_error_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()

        def client(config: LLMConfig, messages: list[dict]) -> dict:
            raise LLMRequestError("llm_http_error", "LLM 接口返回 HTTP 500", status=500)

        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=client,
        )

        self.assert_rule_fallback(bundle, "llm_http_error", cleaned, payload)

    def test_unexpected_exception_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()

        def client(config: LLMConfig, messages: list[dict]) -> dict:
            raise RuntimeError("boom")

        bundle = generate_insights(
            cleaned,
            payload["metrics"],
            config=llm_config(),
            chat_client=client,
        )

        self.assert_rule_fallback(bundle, "llm_exception", cleaned, payload)
        self.assertIn("RuntimeError", bundle.detail or "")

    def test_real_transport_timeout_is_mapped(self) -> None:
        cleaned, payload = build_clean_dataset()
        with patch.object(
            insights.urlrequest, "urlopen", side_effect=socket.timeout("timed out")
        ):
            bundle = generate_insights(
                cleaned, payload["metrics"], config=llm_config()
            )

        self.assert_rule_fallback(bundle, "llm_timeout", cleaned, payload)

    def test_real_transport_http_error_is_mapped(self) -> None:
        cleaned, payload = build_clean_dataset()
        http_error = urlerror.HTTPError(
            "https://llm.example.com/v1/chat/completions",
            500,
            "Server Error",
            {},
            None,
        )
        with patch.object(insights.urlrequest, "urlopen", side_effect=http_error):
            bundle = generate_insights(
                cleaned, payload["metrics"], config=llm_config()
            )

        self.assert_rule_fallback(bundle, "llm_http_error", cleaned, payload)
        self.assertIn("500", bundle.detail or "")

    def test_real_transport_network_error_is_mapped(self) -> None:
        cleaned, payload = build_clean_dataset()
        network_error = urlerror.URLError(ConnectionRefusedError("refused"))
        with patch.object(insights.urlrequest, "urlopen", side_effect=network_error):
            bundle = generate_insights(
                cleaned, payload["metrics"], config=llm_config()
            )

        self.assert_rule_fallback(bundle, "llm_network_error", cleaned, payload)

    def test_invalid_response_body_falls_back(self) -> None:
        cleaned, payload = build_clean_dataset()
        with patch.object(
            insights.urlrequest,
            "urlopen",
            return_value=_FakeHTTPResponse(b"<html>upstream error</html>"),
        ):
            bundle = generate_insights(
                cleaned, payload["metrics"], config=llm_config()
            )

        self.assert_rule_fallback(bundle, "llm_invalid_json", cleaned, payload)


class TransportRequestTest(unittest.TestCase):
    def test_request_uses_openai_compatible_endpoint_and_bearer_header(self) -> None:
        config = llm_config()
        response_body = json.dumps(
            {"choices": [{"message": {"content": "{}"}}]}
        ).encode("utf-8")

        with patch.object(
            insights.urlrequest,
            "urlopen",
            return_value=_FakeHTTPResponse(response_body),
        ) as fake_urlopen:
            result = insights._post_chat_completion(
                config, [{"role": "user", "content": "hi"}]
            )

        self.assertEqual(result["choices"][0]["message"]["content"], "{}")
        request = fake_urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url, "https://llm.example.com/v1/chat/completions"
        )
        self.assertEqual(request.get_header("Authorization"), "Bearer sk-test-secret")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["max_tokens"], DEFAULT_LLM_MAX_TOKENS)
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["messages"], [{"role": "user", "content": "hi"}])


class PromptSummaryTest(unittest.TestCase):
    @staticmethod
    def build_large_frame() -> pd.DataFrame:
        countries = ["BR", "ID", "VN", "US", "PH", "TH", "MX", "DE"]
        rows = []
        for index in range(200):
            rows.append(
                {
                    "player_id": f"PLY-{index:05d}",
                    "country": countries[index % len(countries)],
                    "device_os": "iOS" if index % 2 == 0 else "Android",
                    "level_reached": (index % 45) + 1,
                    "iap_amount": round((index % 7) * 4.99, 2),
                    "session_duration": (index % 60) + 1,
                    "last_login": f"2024-03-{(index % 28) + 1:02d} 10:00",
                }
            )
        return pd.DataFrame(rows, columns=REQUIRED_COLUMNS)

    @staticmethod
    def build_metrics() -> dict:
        return {
            "raw_total": 210,
            "clean_total": 200,
            "missing_filled": 5,
            "anomalies_fixed": 3,
            "format_normalized": 7,
            "duplicate_removed": 10,
            "repaired_count": 25,
            "remaining_issue_cells": 0,
            "raw_health": 70.0,
            "clean_health": 100.0,
            "health_delta": 30.0,
        }

    def test_summary_is_compact_and_omits_player_ids(self) -> None:
        frame = self.build_large_frame()
        summary = build_prompt_summary(
            frame,
            self.build_metrics(),
            warnings=["a" * 200, "b", "c", "d"],
        )
        serialized = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))

        self.assertLessEqual(len(serialized), MAX_PROMPT_CHARS)
        self.assertLessEqual(len(summary["country"]["top_by_revenue"]), 5)
        self.assertLessEqual(len(summary["country"]["top_by_players"]), 5)
        self.assertLessEqual(len(summary["sample_rows"]), MAX_SAMPLE_ROWS)
        self.assertEqual(len(summary["warnings"]), 3)
        self.assertNotIn("player_id", serialized)
        self.assertNotIn("PLY-", serialized)

        for row in summary["sample_rows"]:
            for value in row.values():
                if isinstance(value, str):
                    self.assertLessEqual(len(value), MAX_SAMPLE_TEXT_CHARS)
        for warning in summary["warnings"]:
            self.assertLessEqual(len(warning), 80)

    def test_empty_dataframe_summary_is_safe(self) -> None:
        summary = build_prompt_summary(
            pd.DataFrame(columns=REQUIRED_COLUMNS),
            {"raw_total": 0, "clean_total": 0},
        )
        serialized = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))

        self.assertEqual(summary["dataset"]["raw_rows"], 0)
        self.assertEqual(summary["dataset"]["clean_rows"], 0)
        self.assertIn("note", summary)
        self.assertLessEqual(len(serialized), MAX_PROMPT_CHARS)

    def test_non_dataframe_and_missing_metrics_are_tolerated(self) -> None:
        summary = build_prompt_summary(None, None)  # type: ignore[arg-type]
        serialized = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
        self.assertLessEqual(len(serialized), MAX_PROMPT_CHARS)
        self.assertEqual(summary["repairs"]["repaired_count"], 0)


class CleanDataInsightIntegrationTest(unittest.TestCase):
    @staticmethod
    def register_dataset() -> str:
        dataframe = pd.DataFrame(dirty_rows(), columns=REQUIRED_COLUMNS)
        return main.cache.put(
            dataframe,
            source="upload",
            filename="insight-test.csv",
            logs=[],
        )

    def test_clean_data_without_llm_keeps_contract_and_reports_rule_source(self) -> None:
        dataset_id = self.register_dataset()

        with llm_env():
            result = clean_data(CleanRequest(dataset_id=dataset_id))

        self.assertEqual(len(result["insights"]), 3)
        self.assertEqual(result["insight_meta"]["source"], "rule")
        self.assertEqual(result["insight_meta"]["reason"], "llm_not_configured")
        self.assertIsNone(result["insight_meta"]["model"])
        self.assertTrue(
            any(log.get("step") == "AI 洞察" for log in result["logs"])
        )
        for key in (
            "dataset_id",
            "source",
            "filename",
            "rows",
            "flags",
            "total",
            "columns",
            "metrics",
            "logs",
            "summary",
            "insights",
            "insight_meta",
            "total_duration_ms",
        ):
            self.assertIn(key, result)
        for item in result["insights"]:
            self.assertTrue(
                {"id", "level", "title", "finding", "suggestion", "metric"}
                <= set(item)
            )
            self.assertIn(item["level"], insights.INSIGHT_LEVELS)

    def test_clean_data_uses_llm_when_configured(self) -> None:
        dataset_id = self.register_dataset()
        content = json.dumps({"insights": sample_insights()}, ensure_ascii=False)
        usage = {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}

        with llm_env(**FULL_LLM_ENV):
            with patch.object(
                insights,
                "_post_chat_completion",
                return_value=chat_response(content, usage),
            ):
                result = clean_data(CleanRequest(dataset_id=dataset_id))

        self.assertEqual(result["insight_meta"]["source"], "llm")
        self.assertEqual(result["insight_meta"]["model"], "test-model")
        self.assertEqual(result["insight_meta"]["tokens"]["total"], 150)
        self.assertEqual(
            [item["id"] for item in result["insights"]],
            ["quality", "market", "payer"],
        )
        insight_logs = [
            log for log in result["logs"] if log.get("step") == "AI 洞察"
        ]
        self.assertTrue(insight_logs)
        self.assertEqual(insight_logs[-1]["level"], "success")
        self.assertIn("LLM", insight_logs[-1]["message"])

    def test_clean_data_degrades_when_llm_raises(self) -> None:
        dataset_id = self.register_dataset()

        with llm_env(**FULL_LLM_ENV):
            with patch.object(
                insights,
                "_post_chat_completion",
                side_effect=LLMRequestError("llm_timeout", "LLM 请求超时（8.0s）"),
            ):
                result = clean_data(CleanRequest(dataset_id=dataset_id))

        self.assertEqual(result["insight_meta"]["source"], "rule")
        self.assertEqual(result["insight_meta"]["reason"], "llm_timeout")
        self.assertEqual(result["insight_meta"]["model"], "test-model")
        self.assertEqual(len(result["insights"]), 3)
        insight_logs = [
            log for log in result["logs"] if log.get("step") == "AI 洞察"
        ]
        self.assertEqual(insight_logs[-1]["level"], "warn")
        self.assertIn("降级", insight_logs[-1]["message"])

    def test_api_key_is_never_returned_in_response(self) -> None:
        dataset_id = self.register_dataset()
        content = json.dumps({"insights": sample_insights()}, ensure_ascii=False)

        with llm_env(**FULL_LLM_ENV):
            with patch.object(
                insights,
                "_post_chat_completion",
                return_value=chat_response(content),
            ):
                result = clean_data(CleanRequest(dataset_id=dataset_id))

        serialized = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("sk-test-secret", serialized)
        self.assertNotIn("api_key", serialized)


if __name__ == "__main__":
    unittest.main()