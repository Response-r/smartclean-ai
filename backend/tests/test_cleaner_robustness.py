"""清洗引擎健壮性回归测试。"""

from __future__ import annotations

import json
import math
import unittest

import pandas as pd

from app.cleaner import REQUIRED_COLUMNS, clean_dataframe, json_safe


def build_frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=REQUIRED_COLUMNS)


class CleanerRobustnessTest(unittest.TestCase):
    def test_empty_dataframe_returns_structured_empty_payload(self) -> None:
        cleaned, payload = clean_dataframe(build_frame([]))

        self.assertTrue(cleaned.empty)
        self.assertEqual(payload["rows"], [])
        self.assertEqual(payload["flags"], [])
        self.assertEqual(payload["total"], 0)
        self.assertEqual(payload["metrics"]["raw_health"], 100.0)
        self.assertEqual(payload["metrics"]["clean_health"], 100.0)
        self.assertEqual(payload["metrics"]["repaired_count"], 0)
        self.assertIn("输入数据为空", payload["summary"]["warnings"][0])
        self.assertTrue(any(log["step"] == "空数据" for log in payload["logs"]))

    def test_empty_dataframe_without_columns_is_safe(self) -> None:
        cleaned, payload = clean_dataframe(pd.DataFrame())

        self.assertTrue(cleaned.empty)
        self.assertEqual(payload["metrics"]["clean_health"], 100.0)
        self.assertEqual(payload["summary"]["warnings"], ["输入数据为空，未执行清洗"])

    def test_extreme_negative_iap_is_finite_and_bounded(self) -> None:
        rows = [
            {
                "player_id": f"PLY-{index}",
                "country": "BR",
                "device_os": "iOS",
                "level_reached": 10,
                "iap_amount": value,
                "session_duration": 30,
                "last_login": "2024-03-05 10:00",
            }
            for index, value in enumerate([-1e9, float("-inf"), "-1e309", None])
        ]
        cleaned, payload = clean_dataframe(build_frame(rows))

        self.assertEqual(payload["metrics"]["remaining_issue_cells"], 0)
        self.assertEqual(payload["metrics"]["clean_health"], 100.0)
        for value in cleaned["iap_amount"].tolist():
            self.assertTrue(math.isfinite(float(value)))
            self.assertGreaterEqual(float(value), 0.0)
            self.assertLessEqual(float(value), 499.99)

        json.dumps(payload, ensure_ascii=False, allow_nan=False)
        self.assertTrue(
            any("内购金额" in warning and "兜底" in warning for warning in payload["summary"]["warnings"])
        )

    def test_all_invalid_columns_use_fallbacks_and_warn(self) -> None:
        rows = [
            {
                "player_id": "PLY-ONLY",
                "country": None,
                "device_os": "",
                "level_reached": "bad-level",
                "iap_amount": "bad-iap",
                "session_duration": "bad-session",
                "last_login": "bad-date",
            }
        ]
        cleaned, payload = clean_dataframe(build_frame(rows))
        row = cleaned.iloc[0]

        self.assertEqual(row["country"], "UNKNOWN")
        self.assertEqual(row["device_os"], "Unknown")
        self.assertEqual(int(row["level_reached"]), 1)
        self.assertEqual(float(row["iap_amount"]), 0.0)
        self.assertEqual(int(row["session_duration"]), 1)
        self.assertEqual(row["last_login"], "2024-01-01 00:00")
        self.assertEqual(payload["metrics"]["remaining_issue_cells"], 0)
        self.assertEqual(payload["metrics"]["clean_health"], 100.0)

        warnings = payload["summary"]["warnings"]
        self.assertTrue(any("等级" in item for item in warnings))
        self.assertTrue(any("内购金额" in item for item in warnings))
        self.assertTrue(any("在线时长" in item for item in warnings))
        self.assertTrue(any("登录时间" in item for item in warnings))
        self.assertTrue(any(log["step"] == "兜底提示" for log in payload["logs"]))

    def test_json_safe_handles_non_finite_values(self) -> None:
        self.assertIsNone(json_safe(float("inf")))
        self.assertIsNone(json_safe(float("-inf")))
        self.assertIsNone(json_safe(float("nan")))

    def test_mixed_timezone_dates_are_normalized(self) -> None:
        rows = [
            {
                "player_id": f"PLY-TZ-{index}",
                "country": "US",
                "device_os": "Android",
                "level_reached": 8,
                "iap_amount": 0.0,
                "session_duration": 20,
                "last_login": value,
            }
            for index, value in enumerate(
                [
                    "2024-03-05T10:00:00Z",
                    "2024-03-06 10:00",
                    "2024-03-07T10:00:00+08:00",
                    "invalid-date",
                    None,
                ]
            )
        ]
        cleaned, payload = clean_dataframe(build_frame(rows))

        self.assertEqual(len(cleaned), len(rows))
        self.assertEqual(payload["metrics"]["remaining_issue_cells"], 0)
        for value in cleaned["last_login"].tolist():
            self.assertRegex(value, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")

    def test_clean_summary_is_backward_compatible(self) -> None:
        rows = [
            {
                "player_id": "PLY-SUMMARY-1",
                "country": " br ",
                "device_os": "ios",
                "level_reached": None,
                "iap_amount": -4.99,
                "session_duration": 1440,
                "last_login": "invalid-date",
            },
            {
                "player_id": "PLY-SUMMARY-2",
                "country": "US",
                "device_os": "Android",
                "level_reached": 12,
                "iap_amount": 9.99,
                "session_duration": 30,
                "last_login": "2024-03-06 10:00",
            },
        ]
        cleaned, payload = clean_dataframe(build_frame(rows))
        metrics = payload["metrics"]
        summary = payload["summary"]

        for key in (
            "raw_total",
            "clean_total",
            "duplicate_removed",
            "missing_filled",
            "anomalies_fixed",
            "format_normalized",
            "repaired_count",
            "raw_issue_cells",
            "remaining_issue_cells",
            "raw_health",
            "clean_health",
            "health_delta",
            "duration_ms",
        ):
            self.assertIn(key, metrics)
        for key in ("duration_ms", "step_count", "warnings"):
            self.assertIn(key, summary)
        for key in ("duplicate_removed", "missing_filled", "anomalies_fixed", "repaired_count"):
            self.assertEqual(summary[key], metrics[key])
        self.assertGreaterEqual(summary["step_count"], 1)

        cleaned_again, second = clean_dataframe(cleaned)
        self.assertEqual(second["metrics"]["repaired_count"], 0)
        self.assertEqual(second["summary"]["warnings"], [])
        self.assertEqual(second["metrics"]["clean_health"], 100.0)

    def test_all_null_numeric_columns_are_filled(self) -> None:
        rows = [
            {
                "player_id": "PLY-NULL-1",
                "country": "BR",
                "device_os": "iOS",
                "level_reached": None,
                "iap_amount": None,
                "session_duration": None,
                "last_login": "2024-03-05 10:00",
            }
        ]
        cleaned, payload = clean_dataframe(build_frame(rows))
        row = cleaned.iloc[0]

        self.assertEqual(int(row["level_reached"]), 1)
        self.assertEqual(float(row["iap_amount"]), 0.0)
        self.assertEqual(int(row["session_duration"]), 1)
        self.assertEqual(payload["metrics"]["clean_health"], 100.0)
        self.assertTrue(any("无有效值" in warning for warning in payload["summary"]["warnings"]))


    def test_missing_required_columns_raise_clear_error(self) -> None:
        with self.assertRaises(ValueError) as context:
            clean_dataframe(pd.DataFrame({"player_id": ["PLY-1"]}))
        self.assertIn("缺少标准字段", str(context.exception))

    def test_none_input_is_treated_as_empty(self) -> None:
        cleaned, payload = clean_dataframe(None)  # type: ignore[arg-type]

        self.assertTrue(cleaned.empty)
        self.assertEqual(payload["metrics"]["clean_health"], 100.0)
        self.assertIn("输入数据为空", payload["summary"]["warnings"][0])


if __name__ == "__main__":
    unittest.main()
