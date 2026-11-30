# -*- coding: utf-8 -*-
"""回填流程：抓三个平台的作品列表 → 串成同一条作品 → 按发布时间从早到晚入库。

作品库按 id 倒序分页（最新在第一页），所以必须让最早发布的作品拿到最小的 id，
这也是这里坚持「先按发布时间排序，再逐条 INSERT」的原因。
"""

from __future__ import annotations

import asyncio
from datetime import datetime

from myUtils.publish_work_store import build_work_url, record_imported_work
from myUtils.work_import.accounts import load_account
from myUtils.work_import.browser import collect_works
from myUtils.work_import.matching import bind_platform, pick_title
from myUtils.work_import.sources import DOUYIN_PLATFORM, KUAISHOU_PLATFORM, SOURCES, WECHAT_PLATFORM


def format_time(ts: int) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _platform_url(platform_type: int, work) -> str:
    """作品在另一平台没找到时留空，避免给出一个点进去对不上的链接。"""
    if not work:
        return ""
    return build_work_url(platform_type, work["work_id"])


def _build_record(work: dict, kuaishou, wechat) -> dict:
    links = {
        "douyinUrl": build_work_url(DOUYIN_PLATFORM, work["work_id"]),
        "kuaishouUrl": _platform_url(KUAISHOU_PLATFORM, kuaishou),
        "wechatUrl": _platform_url(WECHAT_PLATFORM, wechat),
    }
    return {
        "batch_id": f"import-douyin-{work['work_id']}",
        "title": pick_title(work["title"], (kuaishou or {}).get("title"), (wechat or {}).get("title")),
        "published_ts": work["published_ts"],
        "published_at": format_time(work["published_ts"]),
        "links": links,
        "missing": [name for name, url in links.items() if not url],
    }


def build_records(works: dict[int, list[dict]]) -> list[dict]:
    """抖音为主线，快手/视频号按标题（必要时按时间）挂上去；返回按时间正序。"""
    douyin = works.get(DOUYIN_PLATFORM) or []
    kuaishou = works.get(KUAISHOU_PLATFORM) or []
    wechat = works.get(WECHAT_PLATFORM) or []

    kuaishou_index = {item["work_id"]: item for item in kuaishou}
    wechat_index = {item["work_id"]: item for item in wechat}
    kuaishou_bound = bind_platform(douyin, kuaishou)
    wechat_bound = bind_platform(douyin, wechat)

    records = []
    for work in douyin:
        kuaishou_hit = kuaishou_index.get(kuaishou_bound.get(work["work_id"]))
        wechat_hit = wechat_index.get(wechat_bound.get(work["work_id"]))
        records.append(_build_record(work, kuaishou_hit, wechat_hit))
    return sorted(records, key=lambda record: record["published_ts"])


async def fetch_all(account_name: str = "", headless: bool = False) -> tuple[dict[int, list[dict]], dict[int, str]]:
    """依次打开三个平台的作品列表，返回 (各平台作品, 各平台账号名)。"""
    works: dict[int, list[dict]] = {}
    owners: dict[int, str] = {}
    for source in SOURCES:
        account_file, user_name = load_account(source.platform_type, account_name)
        print(f"打开{source.name}作品列表（账号：{user_name}，cookie：{account_file.name}）")
        works[source.platform_type] = await collect_works(source, account_file, headless=headless)
        owners[source.platform_type] = user_name
        print(f"{source.name}：{len(works[source.platform_type])} 条作品")
    return works, owners


def describe_records(records: list[dict]) -> list[str]:
    lines = []
    for index, record in enumerate(records, 1):
        kuaishou = "快手有" if record["links"]["kuaishouUrl"] else "快手缺"
        wechat = "视频号有" if record["links"]["wechatUrl"] else "视频号缺"
        lines.append(f"{index:>2}. {record['published_at']} | {record['title']} | {kuaishou} / {wechat}")
    return lines


def save_records(records: list[dict], account_name: str) -> int:
    """按顺序逐条写入，保证 id 自增顺序与发布时间一致。"""
    saved = 0
    for record in records:
        if record_imported_work(
            record["title"],
            record["batch_id"],
            record["published_at"],
            account_name,
            record["links"],
        ):
            saved += 1
    return saved


def run_import(account_name: str = "", headless: bool = False, apply: bool = False) -> list[dict]:
    works, owners = asyncio.run(fetch_all(account_name, headless=headless))
    records = build_records(works)

    print(f"\n共配对出 {len(records)} 条作品（从早到晚）：")
    for line in describe_records(records):
        print(line)

    missing = [record for record in records if record["missing"]]
    if missing:
        print(f"\n有 {len(missing)} 条作品缺少部分平台链接，入库后可在作品库里手工补：")
        for record in missing:
            print(f"  - {record['published_at']} {record['title']} 缺 {'、'.join(record['missing'])}")

    if not apply:
        print("\n预演模式：确认无误后加 --apply 才会写库")
        return records

    owner = owners.get(DOUYIN_PLATFORM) or account_name
    saved = save_records(records, owner)
    print(f"\n已入库 {saved}/{len(records)} 条（账号：{owner}）")
    return records
