"""三个平台作品列表的字段归一。"""

from myUtils.work_import import sources


def test_parse_douyin_normalizes_fields():
    payload = {
        "aweme_list": [
            {
                "aweme_id": 7345678901234567890,
                "desc": "  标题  ",
                "create_time": 1700000000,
                "statistics": {"play_count": 12},
            },
            {},
        ]
    }

    items = sources.parse_douyin(payload)

    assert items[0] == {
        "work_id": "7345678901234567890",
        "title": "标题",
        "published_ts": 1700000000,
        "plays": 12,
    }
    assert items[1] == {"work_id": "", "title": "", "published_ts": 0, "plays": None}
    assert sources.total_douyin(payload) == 0
    assert sources.total_douyin({"total": 7}) == 7


def test_parse_kuaishou_converts_milliseconds():
    payload = {
        "data": {
            "list": [{"workId": "3xabc", "title": "快手", "uploadTime": 1700000000000, "playCount": 5}],
            "total": 1,
        }
    }

    items = sources.parse_kuaishou(payload)

    assert items[0]["published_ts"] == 1700000000
    assert sources.total_kuaishou(payload) == 1
    assert sources.total_kuaishou({}) == 0


def test_parse_wechat_reads_nested_desc():
    payload = {
        "data": {
            "list": [
                {"objectId": "14941130915890399732", "desc": {"description": "视频号"}, "createTime": 1700000000}
            ],
            "totalCount": 3,
        }
    }

    items = sources.parse_wechat(payload)

    assert items[0]["work_id"] == "14941130915890399732"
    assert items[0]["title"] == "视频号"
    assert sources.total_wechat(payload) == 3
    assert sources.total_wechat({}) == 0


def test_sources_cover_three_platforms():
    assert [source.platform_type for source in sources.SOURCES] == [3, 4, 2]
    assert [source.name for source in sources.SOURCES] == ["抖音", "快手", "视频号"]
