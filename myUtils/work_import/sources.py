# -*- coding: utf-8 -*-
"""三个平台的作品列表接口：地址、匹配特征与字段解析。

抖音、快手、视频号的创作者后台都是滚动加载，接口分别返回 aweme_list、
photo/list.list、post_list.list。这里只做字段归一，统一成：
{"work_id", "title", "published_ts", "plays"}。
"""

from __future__ import annotations

from myUtils.work_import.browser import WorkSource

DOUYIN_PLATFORM = 3
WECHAT_PLATFORM = 2
KUAISHOU_PLATFORM = 4


def parse_douyin(payload: dict) -> list[dict]:
    items = []
    for raw in payload.get("aweme_list") or []:
        items.append(
            {
                "work_id": str(raw.get("aweme_id") or ""),
                "title": (raw.get("desc") or "").strip(),
                "published_ts": int(raw.get("create_time") or 0),
                "plays": (raw.get("statistics") or {}).get("play_count"),
            }
        )
    return items


def total_douyin(payload: dict) -> int:
    return payload.get("total") or 0


def parse_kuaishou(payload: dict) -> list[dict]:
    data = payload.get("data") or {}
    items = []
    for raw in data.get("list") or []:
        upload_ms = int(raw.get("uploadTime") or 0)
        items.append(
            {
                "work_id": str(raw.get("workId") or ""),
                "title": (raw.get("title") or "").strip(),
                "published_ts": upload_ms // 1000,
                "plays": raw.get("playCount"),
            }
        )
    return items


def total_kuaishou(payload: dict) -> int:
    return (payload.get("data") or {}).get("total") or 0


def parse_wechat(payload: dict) -> list[dict]:
    data = payload.get("data") or {}
    items = []
    for raw in data.get("list") or []:
        desc = raw.get("desc") or {}
        items.append(
            {
                "work_id": str(raw.get("objectId") or ""),
                "title": (desc.get("description") or "").strip(),
                "published_ts": int(raw.get("createTime") or 0),
                "plays": raw.get("readCount"),
            }
        )
    return items


def total_wechat(payload: dict) -> int:
    return (payload.get("data") or {}).get("totalCount") or 0


DOUYIN_SOURCE = WorkSource(
    platform_type=DOUYIN_PLATFORM,
    name="抖音",
    url="https://creator.douyin.com/creator-micro/content/manage",
    url_marker="/janus/douyin/creator/pc/work_list",
    parse=parse_douyin,
    total=total_douyin,
)

KUAISHOU_SOURCE = WorkSource(
    platform_type=KUAISHOU_PLATFORM,
    name="快手",
    url="https://cp.kuaishou.com/article/manage/video",
    url_marker="/rest/cp/works/v2/video/pc/photo/list",
    parse=parse_kuaishou,
    total=total_kuaishou,
)

WECHAT_SOURCE = WorkSource(
    platform_type=WECHAT_PLATFORM,
    name="视频号",
    url="https://channels.weixin.qq.com/platform/post/list",
    url_marker="mmfinderassistant-bin/post/post_list",
    parse=parse_wechat,
    total=total_wechat,
)

# 抖音是主列表（作品库以它为准），另两个平台按标题/时间挂上去
SOURCES = (DOUYIN_SOURCE, KUAISHOU_SOURCE, WECHAT_SOURCE)
