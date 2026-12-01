"""接口异常处理与缓存边界测试。"""

from __future__ import annotations

import io
import json
import time
import unittest

import pandas as pd
from starlette.datastructures import Headers, UploadFile

from app import main
from app.cleaner import REQUIRED_COLUMNS
from app.main import (
    MAX_UPLOAD_BYTES,
    ApiError,
    CleanRequest,
    ConfirmUploadRequest,
    api_error_handler,
    clean_data,
    confirm_upload_dataset,
    export_cleaned_csv,
    inspect_upload_dataset,
    pending_cache,
)


def make_upload(filename: str, content: bytes = b"", size: int | None = None) -> UploadFile:
    return UploadFile(
        file=io.BytesIO(content),
        filename=filename,
        size=len(content) if size is None else size,
        headers=Headers({}),
    )


def standard_csv() -> bytes:
    return (
        "uid,country,os,level,iap,session,last_login\n"
        "PLY-API-1,BR,iOS,10,4.99,30,2024-03-05 10:00\n"
        "PLY-API-2,id,android,20,0,45,2024-03-06 11:30\n"
    ).encode("utf-8")


class ApiErrorTest(unittest.IsolatedAsyncioTestCase):
    async def test_unsupported_file_type(self) -> None:
        with self.assertRaises(ApiError) as context:
            await inspect_upload_dataset(make_upload("players.txt", b"data"))
        self.assertEqual(context.exception.status_code, 415)
        self.assertEqual(context.exception.code, "UNSUPPORTED_FILE_TYPE")

    async def test_empty_file(self) -> None:
        with self.assertRaises(ApiError) as context:
            await inspect_upload_dataset(make_upload("players.csv"))
        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(context.exception.code, "EMPTY_FILE")

    async def test_file_too_large(self) -> None:
        upload = make_upload("players.csv", b"x", size=MAX_UPLOAD_BYTES + 1)
        with self.assertRaises(ApiError) as context:
            await inspect_upload_dataset(upload)
        self.assertEqual(context.exception.status_code, 413)
        self.assertEqual(context.exception.code, "FILE_TOO_LARGE")

    async def test_invalid_csv_parse_error(self) -> None:
        with self.assertRaises(ApiError) as context:
            await inspect_upload_dataset(make_upload("broken.csv", b"\n\n"))
        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(context.exception.code, "FILE_PARSE_ERROR")

    async def test_confirm_with_invalid_pending_id(self) -> None:
        with self.assertRaises(ApiError) as context:
            confirm_upload_dataset(
                ConfirmUploadRequest(pending_id="missing-pending", mapping={})
            )
        self.assertEqual(context.exception.status_code, 404)
        self.assertEqual(context.exception.code, "UPLOAD_SESSION_NOT_FOUND")

    async def test_mapping_incomplete(self) -> None:
        inspection = await inspect_upload_dataset(
            make_upload("partial.csv", b"account,geo\nP1,BR\n")
        )
        try:
            with self.assertRaises(ApiError) as context:
                confirm_upload_dataset(
                    ConfirmUploadRequest(
                        pending_id=inspection["pending_id"],
                        mapping={"country": "geo"},
                    )
                )
            self.assertEqual(context.exception.status_code, 400)
            self.assertEqual(context.exception.code, "MAPPING_INCOMPLETE")
        finally:
            pending_cache.pop(inspection["pending_id"])

    async def test_duplicate_source_column(self) -> None:
        inspection = await inspect_upload_dataset(make_upload("standard.csv", standard_csv()))
        mapping = dict(inspection["suggested_mapping"])
        mapping["country"] = mapping["player_id"]
        try:
            with self.assertRaises(ApiError) as context:
                confirm_upload_dataset(
                    ConfirmUploadRequest(pending_id=inspection["pending_id"], mapping=mapping)
                )
            self.assertEqual(context.exception.status_code, 400)
            self.assertEqual(context.exception.code, "DUPLICATE_SOURCE_COLUMN")
        finally:
            pending_cache.pop(inspection["pending_id"])

    async def test_source_column_not_found(self) -> None:
        inspection = await inspect_upload_dataset(make_upload("standard.csv", standard_csv()))
        mapping = dict(inspection["suggested_mapping"])
        mapping["country"] = "no_such_column"
        try:
            with self.assertRaises(ApiError) as context:
                confirm_upload_dataset(
                    ConfirmUploadRequest(pending_id=inspection["pending_id"], mapping=mapping)
                )
            self.assertEqual(context.exception.status_code, 400)
            self.assertEqual(context.exception.code, "SOURCE_COLUMN_NOT_FOUND")
        finally:
            pending_cache.pop(inspection["pending_id"])

    async def test_confirm_success_shape_is_unchanged(self) -> None:
        inspection = await inspect_upload_dataset(make_upload("standard.csv", standard_csv()))
        preview = confirm_upload_dataset(
            ConfirmUploadRequest(
                pending_id=inspection["pending_id"],
                mapping=dict(inspection["suggested_mapping"]),
            )
        )
        self.assertIn("dataset_id", preview)
        self.assertEqual(preview["raw"]["total"], 2)
        self.assertEqual(preview["columns"], REQUIRED_COLUMNS)
        self.assertEqual(preview["mapping_summary"]["default_fields"], [])
        self.assertTrue(preview["logs"])

    async def test_api_error_handler_shape(self) -> None:
        response = await api_error_handler(
            None,
            ApiError(413, "FILE_TOO_LARGE", "文件太大", hint="请拆分文件"),
        )
        body = json.loads(response.body)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(body["detail"], "文件太大")
        self.assertEqual(body["code"], "FILE_TOO_LARGE")
        self.assertEqual(body["hint"], "请拆分文件")

    def test_clean_data_invalid_dataset(self) -> None:
        with self.assertRaises(ApiError) as context:
            clean_data(CleanRequest(dataset_id="missing-dataset"))
        self.assertEqual(context.exception.status_code, 404)
        self.assertEqual(context.exception.code, "DATASET_NOT_FOUND")

    def test_clean_data_empty_dataset(self) -> None:
        empty_id = main.cache.put(
            pd.DataFrame(columns=REQUIRED_COLUMNS),
            source="upload",
            filename="empty.csv",
            logs=[],
        )
        with self.assertRaises(ApiError) as context:
            clean_data(CleanRequest(dataset_id=empty_id))
        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(context.exception.code, "EMPTY_DATASET")

    def test_export_invalid_dataset(self) -> None:
        with self.assertRaises(ApiError) as context:
            export_cleaned_csv("missing-dataset")
        self.assertEqual(context.exception.status_code, 404)
        self.assertEqual(context.exception.code, "DATASET_NOT_FOUND")

    def test_export_not_ready(self) -> None:
        dataset_id = main.cache.put(
            pd.DataFrame(
                [
                    {
                        "player_id": "PLY-EXPORT",
                        "country": "BR",
                        "device_os": "iOS",
                        "level_reached": 10,
                        "iap_amount": 4.99,
                        "session_duration": 30,
                        "last_login": "2024-03-05 10:00",
                    }
                ],
                columns=REQUIRED_COLUMNS,
            ),
            source="upload",
            filename="export.csv",
            logs=[],
        )
        with self.assertRaises(ApiError) as context:
            export_cleaned_csv(dataset_id)
        self.assertEqual(context.exception.status_code, 400)
        self.assertEqual(context.exception.code, "EXPORT_NOT_READY")

    def test_dataset_cache_limit_is_still_30_by_default(self) -> None:
        limited_cache = main.DatasetCache(limit=2)
        dataframe = pd.DataFrame(columns=REQUIRED_COLUMNS)
        first = limited_cache.put(dataframe, source="upload", logs=[])
        second = limited_cache.put(dataframe, source="upload", logs=[])
        third = limited_cache.put(dataframe, source="upload", logs=[])

        self.assertIsNone(limited_cache.get(first))
        self.assertIsNotNone(limited_cache.get(second))
        self.assertIsNotNone(limited_cache.get(third))
        self.assertEqual(limited_cache.count(), 2)

    def test_pending_cache_limit(self) -> None:
        limited_cache = main.PendingUploadCache(limit=1, ttl=60)
        dataframe = pd.DataFrame(columns=REQUIRED_COLUMNS)
        first = limited_cache.put(dataframe, "a.csv", 1.0)
        second = limited_cache.put(dataframe, "b.csv", 1.0)

        self.assertIsNone(limited_cache.get(first))
        self.assertIsNotNone(limited_cache.get(second))
        self.assertEqual(limited_cache.count(), 1)

    def test_pending_cache_ttl(self) -> None:
        expiring_cache = main.PendingUploadCache(limit=2, ttl=0.01)
        pending_id = expiring_cache.put(pd.DataFrame(columns=REQUIRED_COLUMNS), "ttl.csv", 1.0)
        time.sleep(0.02)

        self.assertIsNone(expiring_cache.get(pending_id))
        self.assertEqual(expiring_cache.count(), 0)


if __name__ == "__main__":
    unittest.main()
