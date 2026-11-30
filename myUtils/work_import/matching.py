# -*- coding: utf-8 -*-
"""把同一条作品在三个平台的记录串起来。

标题是首选依据，但用户在不同平台可能改标题（少写「习惯」「了」），所以用相似度
而不是全等；视频号还有作品没填标题，此时按发布时间兜底（晚于抖音、且在一天内）。
"""

from __future__ import annotations

import difflib
import re

# 发布时话题会追加到描述末尾，入库标题不要它们
_TRAILING_TAGS = re.compile(r"(?:\s*#[^#\s]+)+\s*$")
_PUNCTUATION = set("，。！？、：；·…—“”‘’（）《》【】,.!?:;\"'()[]<>-_/\\|~`")

TITLE_MIN_RATIO = 0.85
TIME_BEFORE_HOURS = 2
TIME_AFTER_HOURS = 36


def clean_title(title) -> str:
    """去掉末尾话题标签和首尾空白。"""
    return _TRAILING_TAGS.sub("", (title or "").strip()).strip()


def normalize(title) -> str:
    """比对用：去掉标点、空白并转小写，只留正文。"""
    return "".join(char for char in clean_title(title).lower() if char not in _PUNCTUATION and not char.isspace())


def similarity(left, right) -> float:
    left_text, right_text = normalize(left), normalize(right)
    if not left_text or not right_text:
        return 0.0
    return difflib.SequenceMatcher(None, left_text, right_text).ratio()


def pick_title(*titles) -> str:
    """多个平台标题里取最完整的一个（抖音偶尔比别的平台短几个字）。"""
    cleaned = [clean_title(title) for title in titles if clean_title(title)]
    return max(cleaned, key=len) if cleaned else ""


def bind_by_title(primary: list[dict], others: list[dict], min_ratio: float = TITLE_MIN_RATIO) -> dict[str, str]:
    """按标题相似度一一配对，返回 {主列表 work_id: 另一平台 work_id}。"""
    bound: dict[str, str] = {}
    taken: set[str] = set()
    for work in primary:
        best_id, best_score = None, min_ratio
        for other in others:
            if other["work_id"] in taken:
                continue
            score = similarity(work["title"], other["title"])
            if score > best_score:
                best_id, best_score = other["work_id"], score
        if best_id:
            bound[work["work_id"]] = best_id
            taken.add(best_id)
    return bound


def _in_window(work: dict, other: dict, before_hours: int, after_hours: int) -> bool:
    """另一平台的发布时间应落在主作品发布之后的一段时间内。"""
    gap = (other.get("published_ts") or 0) - (work.get("published_ts") or 0)
    return -before_hours * 3600 <= gap <= after_hours * 3600


def bind_by_time(primary: list[dict], others: list[dict], bound: dict[str, str]) -> dict[str, str]:
    """平台那边没填标题时按发布时间兜底；只有唯一候选才认，避免把两条不相干的作品凑一起。

    两边都有标题却比不上，说明确实是别的作品，不能靠时间硬配。
    """
    taken = set(bound.values())
    for work in primary:
        if work["work_id"] in bound:
            continue
        candidates = [
            other
            for other in others
            if other["work_id"] not in taken
            and not clean_title(other["title"])
            and _in_window(work, other, TIME_BEFORE_HOURS, TIME_AFTER_HOURS)
        ]
        if len(candidates) == 1:
            bound[work["work_id"]] = candidates[0]["work_id"]
            taken.add(candidates[0]["work_id"])
    return bound


def bind_platform(primary: list[dict], others: list[dict]) -> dict[str, str]:
    """标题优先、时间兜底的完整配对流程。"""
    return bind_by_time(primary, others, bind_by_title(primary, others))
