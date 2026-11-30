import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from myUtils import db, publish_capture, publish_work_store


class PublishCaptureTests(unittest.TestCase):
    def test_looks_like_id_accepts_numeric_and_export_ids(self):
        self.assertTrue(publish_capture._looks_like_id("7345678901234567890"))
        self.assertTrue(publish_capture._looks_like_id("export/R2FzbV9leHBvcnRfaWQ"))
        self.assertFalse(publish_capture._looks_like_id("1"))
        self.assertFalse(publish_capture._looks_like_id(""))
        self.assertFalse(publish_capture._looks_like_id(None))

    def test_walk_normalizes_nested_keys(self):
        payload = {"data": {"aweme_id": "7345678901234567890", "list": [{"item_id": 123}]}}
        pairs = dict(publish_capture._walk(payload))
        self.assertEqual(pairs["awemeid"], "7345678901234567890")
        self.assertEqual(pairs["itemid"], 123)

    def test_begin_and_end_prefers_object_id(self):
        publish_capture.begin(2)
        capture = publish_capture._capture()
        capture["ids"].extend(
            [
                ("exportid", "export/abc123456789"),
                ("objectid", "14941130915890399732"),
            ]
        )
        self.assertEqual(publish_capture.end(), "14941130915890399732")

    def test_end_without_begin_returns_empty(self):
        publish_capture.begin(3)
        publish_capture.end()
        self.assertEqual(publish_capture.end(), "")

    def test_inactive_capture_ignores_attach(self):
        self.assertFalse(publish_capture.is_active())


class PublishedWorkStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.db"
        self.patch = patch.object(db, "database_path", lambda: self.db_path)
        self.patch.start()
        publish_work_store.ensure_schema()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_same_batch_merges_platforms_into_one_row(self):
        publish_work_store.record_publish_success("AI退潮的账", 3, "batch-a", "小号", "7345678901234567890")
        publish_work_store.record_publish_success("AI退潮的账", 4, "batch-a", "小号", "3xabcdefgh")
        publish_work_store.record_publish_success("AI退潮的账", 2, "batch-a", "小号")

        items, total = publish_work_store.list_works()
        self.assertEqual(total, 1)
        self.assertIn("work-detail/7345678901234567890", items[0]["douyinUrl"])
        self.assertIn("photoId=3xabcdefgh", items[0]["kuaishouUrl"])
        self.assertTrue(items[0]["wechatUrl"].startswith("https://channels.weixin.qq.com"))

    def test_new_batch_creates_new_row_and_newest_first(self):
        publish_work_store.record_publish_success("同一标题", 3, "batch-1", "小号", "7345678901234567890")
        publish_work_store.record_publish_success("同一标题", 3, "batch-2", "小号", "7345678901234567891")

        items, total = publish_work_store.list_works()
        self.assertEqual(total, 2)
        self.assertIn("7345678901234567891", items[0]["douyinUrl"])

    def test_list_works_paginates_and_filters_by_title(self):
        for index in range(3):
            publish_work_store.record_publish_success(
                f"标题{index}", 3, f"batch-{index}", "小号", f"734567890123456789{index}"
            )
        items, total = publish_work_store.list_works(page=1, page_size=2)
        self.assertEqual(total, 3)
        self.assertEqual(len(items), 2)

        filtered, filtered_total = publish_work_store.list_works(keyword="标题1")
        self.assertEqual(filtered_total, 1)
        self.assertEqual(filtered[0]["title"], "标题1")

    def test_update_links_only_touches_allowed_fields(self):
        publish_work_store.record_publish_success("标题", 3, "batch-x", "小号", "7345678901234567890")
        items, _ = publish_work_store.list_works()
        work_id = items[0]["id"]

        self.assertTrue(
            publish_work_store.update_work_links(
                work_id, {"xhsUrl": "https://www.xiaohongshu.com/explore/abc", "title": "不该改"}
            )
        )
        items, _ = publish_work_store.list_works()
        self.assertEqual(items[0]["xhsUrl"], "https://www.xiaohongshu.com/explore/abc")
        self.assertEqual(items[0]["title"], "标题")

    def test_record_imported_work_keeps_publish_time_and_rejects_blank(self):
        self.assertTrue(
            publish_work_store.record_imported_work(
                "旧作品",
                "import-douyin-1",
                "2026-01-02 03:04:05",
                "小号",
                {"douyinUrl": "https://creator.douyin.com/work-detail/1"},
            )
        )
        self.assertFalse(publish_work_store.record_imported_work("", "batch-x", None))
        self.assertFalse(publish_work_store.record_imported_work("标题", "", None))

        items, total = publish_work_store.list_works()
        self.assertEqual(total, 1)
        self.assertEqual(items[0]["publishedAt"], "2026-01-02 03:04:05")
        self.assertIn("work-detail/1", items[0]["douyinUrl"])

    def test_build_work_url(self):
        self.assertIn("/article/comment?photoId=", publish_work_store.build_work_url(4, "abc12345"))
        self.assertEqual(publish_work_store.build_work_url(3, ""), "")
        self.assertEqual(publish_work_store.build_work_url(1, "abc"), "")


if __name__ == "__main__":
    unittest.main()
