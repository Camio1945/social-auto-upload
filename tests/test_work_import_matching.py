import unittest

from myUtils.work_import import matching
from myUtils.work_import.runner import build_records
from myUtils.work_import.sources import DOUYIN_PLATFORM, KUAISHOU_PLATFORM, WECHAT_PLATFORM


def _work(work_id, title, published_ts):
    return {"work_id": work_id, "title": title, "published_ts": published_ts, "plays": 0}


class CleanTitleTests(unittest.TestCase):
    def test_trailing_hashtags_are_removed(self):
        self.assertEqual(
            matching.clean_title("只看一件事，就知道你有没有落后于AI时代 #AI"), "只看一件事，就知道你有没有落后于AI时代"
        )

    def test_multiple_hashtags_and_whitespace(self):
        self.assertEqual(matching.clean_title("  标题一  #AI #科技  "), "标题一")

    def test_empty_input(self):
        self.assertEqual(matching.clean_title(None), "")


class PickTitleTests(unittest.TestCase):
    def test_prefers_the_most_complete_title(self):
        self.assertEqual(matching.pick_title("差的真不是用眼", "差的真不是用眼习惯"), "差的真不是用眼习惯")

    def test_ignores_blank_titles(self):
        self.assertEqual(matching.pick_title("", None, "有标题"), "有标题")


class BindTests(unittest.TestCase):
    def test_truncated_title_still_matches(self):
        douyin = [_work("dy1", "差的真不是用眼", 1000)]
        kuaishou = [_work("ks1", "差的真不是用眼习惯", 1100)]
        self.assertTrue(matching.similarity(douyin[0]["title"], kuaishou[0]["title"]) > matching.TITLE_MIN_RATIO)
        self.assertEqual(matching.bind_platform(douyin, kuaishou), {"dy1": "ks1"})

    def test_unrelated_titles_are_not_bound(self):
        douyin = [_work("dy1", "iPhone 18 买了降级版", 1000)]
        wechat = [_work("wx1", "给老婆冲藕粉又挨骂", 1100)]
        self.assertEqual(matching.bind_platform(douyin, wechat), {})

    def test_untitled_post_falls_back_to_publish_time(self):
        douyin = [_work("dy1", "只看一件事", 1000), _work("dy2", "第二天的作品", 90000)]
        wechat = [_work("wx1", "", 10800)]
        self.assertEqual(matching.bind_platform(douyin, wechat), {"dy1": "wx1"})

    def test_ambiguous_candidates_are_left_unbound(self):
        douyin = [_work("dy1", "", 1000)]
        wechat = [_work("wx1", "", 1100), _work("wx2", "", 1200)]
        self.assertEqual(matching.bind_platform(douyin, wechat), {})


class BuildRecordsTests(unittest.TestCase):
    def _works(self):
        return {
            DOUYIN_PLATFORM: [
                _work("dy2", "第二条 #话题", 2000),
                _work("dy1", "第一条", 1000),
            ],
            KUAISHOU_PLATFORM: [_work("ks1", "第一条", 1100)],
            WECHAT_PLATFORM: [_work("wx1", "第一条", 1900)],
        }

    def test_records_are_sorted_by_publish_time(self):
        records = build_records(self._works())
        self.assertEqual([record["batch_id"] for record in records], ["import-douyin-dy1", "import-douyin-dy2"])

    def test_links_are_filled_per_platform(self):
        records = build_records(self._works())
        first, second = records
        self.assertIn("dy1", first["links"]["douyinUrl"])
        self.assertIn("photoId=ks1", first["links"]["kuaishouUrl"])
        self.assertTrue(first["links"]["wechatUrl"].startswith("https://channels.weixin.qq.com/"))

    def test_missing_platform_is_reported(self):
        records = build_records(self._works())
        second = records[1]
        self.assertEqual(second["title"], "第二条")
        self.assertEqual(second["missing"], ["kuaishouUrl", "wechatUrl"])


if __name__ == "__main__":
    unittest.main()
