"""WebUI 的发布入口：把「一个视频发给多个账号」的循环与日志收成一处。

各平台的发布器构造参数不同，所以这里只统一循环与打印，构造留给各平台的
factory 函数。顺序与拆分前一致：文件在外层、账号在内层。
"""

import asyncio
from pathlib import Path
from typing import Callable

from conf import BASE_DIR
from uploader.douyin_uploader.main import DouYinVideo
from uploader.ks_uploader.main import KSVideo
from uploader.tencent_uploader.main import TencentVideo
from uploader.xiaohongshu_uploader.main import XiaoHongShuVideo
from utils.constant import TencentZoneTypes

PublisherFactory = Callable[[str, Path, list[str], Path], None]


def _resolve(names, folder) -> list[Path]:
    """把前端传来的文件名拼成绝对路径；账号在 cookiesFile、素材在 videoFile。"""
    return [Path(BASE_DIR / folder / name) for name in names]


def _log_target(file, title, tags) -> None:
    print(f"文件路径{file}")
    print(f"视频文件名：{file}")
    print(f"标题：{title}")
    print(f"Hashtag：{tags}")


def _publish_each(title, files, tags, account_file, factory: PublisherFactory) -> None:
    for file in _resolve(files, "videoFile"):
        for cookie in _resolve(account_file, "cookiesFile"):
            _log_target(file, title, tags)
            factory(title, file, tags, cookie)


# 视频号
def post_video_tencent(title, files, tags, account_file, category=TencentZoneTypes.LIFESTYLE.value,
                       is_draft=False):

    def factory(name, file, hashtags, cookie):
        app = TencentVideo(name, str(file), hashtags, 0, cookie, category, is_draft)
        asyncio.run(app.main(), debug=False)

    _publish_each(title, files, tags, account_file, factory)


# 抖音
def post_video_DouYin(title, files, tags, account_file, category=TencentZoneTypes.LIFESTYLE.value,
                      thumbnail_path='', productLink='', productTitle=''):

    def factory(name, file, hashtags, cookie):
        app = DouYinVideo(name, str(file), hashtags, 0, cookie, thumbnail_path, productLink, productTitle)
        asyncio.run(app.douyin_upload_video(), debug=False)

    _publish_each(title, files, tags, account_file, factory)


# 快手
def post_video_ks(title, files, tags, account_file, category=TencentZoneTypes.LIFESTYLE.value):
    def factory(name, file, hashtags, cookie):
        app = KSVideo(name, str(file), hashtags, 0, cookie)
        asyncio.run(app.main(), debug=False)

    _publish_each(title, files, tags, account_file, factory)


# 小红书
def post_video_xhs(title, files, tags, account_file, category=TencentZoneTypes.LIFESTYLE.value):
    def factory(name, file, hashtags, cookie):
        app = XiaoHongShuVideo(name, file, hashtags, 0, cookie)
        asyncio.run(app.main(), debug=False)

    _publish_each(title, files, tags, account_file, factory)
