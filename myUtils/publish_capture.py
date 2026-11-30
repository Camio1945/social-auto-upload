"""发布结果捕获：从发布页的接口响应里提取新作品的 ID。

发布流程只在浏览器里点点点，前端接口拿不到作品链接；这里在发布页上挂一个
响应监听，从平台自己提交作品的接口返回中取出作品 ID，再由
publish_work_store 拼成可点击的链接。

设计约束：
- 只在发布请求线程里生效。publish_api 调用 begin() 之前，attach() 是空操作，
  CLI 等直接调用发布器的场景完全不受影响。
- 捕获失败不影响发布本身，拿不到 ID 时链接留空，可在作品库里手动补。
"""

import asyncio
import json
import threading

# 各平台作品 ID 可能在响应里的字段名（统一转小写、去下划线后比较）
CAPTURE_KEYS = {
    2: ("objectid", "exportid"),
    3: ("awemeid", "itemid"),
    4: ("photoid",),
}

# 只有这些接口才可能是「提交作品」的响应，避免误抓页面上的其他 ID
URL_MARKERS = {
    2: ("channels.weixin.qq.com", ("post_create", "post/publish", "publish")),
    3: ("creator.douyin.com", ("create", "publish", "commit", "submit")),
    4: ("cp.kuaishou.com", ("publish", "photo")),
}

# 同一平台有多个候选字段时优先取前面的（视频号的 exportId 会过期）
PREFERRED_KEYS = {
    2: ("objectid", "exportid"),
    3: ("awemeid", "itemid"),
    4: ("photoid",),
}

MAX_DEPTH = 8
FLUSH_TIMEOUT = 2.0

_state = threading.local()


def _capture():
    return getattr(_state, "capture", None)


def _normalize_key(key):
    return str(key).replace("_", "").replace("-", "").lower()


def _looks_like_id(value):
    """作品 ID 通常是 8~64 位的数字或十六进制串；视频号 exportId 带 export/ 前缀。"""
    if isinstance(value, bool) or value is None:
        return False
    text = str(value).strip()
    if text.startswith("export/"):
        return len(text) > 10
    if not 8 <= len(text) <= 64:
        return False
    return text.isalnum()


def _walk(payload, depth=0):
    """深度遍历响应 JSON，产出 (规范化字段名, 值)。"""
    if depth > MAX_DEPTH:
        return
    if isinstance(payload, dict):
        for key, value in payload.items():
            if isinstance(value, (dict, list)):
                yield from _walk(value, depth + 1)
            else:
                yield _normalize_key(key), value
    elif isinstance(payload, list):
        for item in payload[:50]:
            yield from _walk(item, depth + 1)


def begin(platform_type):
    """发布开始前调用，开启当前线程的捕获。"""
    _state.capture = {
        "type": int(platform_type),
        "ids": [],
        "tasks": set(),
    }


def is_active():
    return _capture() is not None


def _matches(response, marker):
    """只看该平台「提交作品」的接口，避免误抓页面上的其他 ID。"""
    host, needles = marker
    url = response.url or ""
    return host in url and any(needle in url for needle in needles)


async def _read_payload(response):
    """读响应体：少数平台把 JSON 当纯文本返回，两种都兜住；读不出来返回 None。"""
    try:
        content_type = (response.headers or {}).get("content-type", "")
        if "json" in content_type.lower():
            return await response.json()
        return json.loads(await response.text())
    except Exception:
        return None


def _collect_ids(capture, platform_type, payload):
    for key, value in _walk(payload):
        if key in CAPTURE_KEYS[platform_type] and _looks_like_id(value):
            capture["ids"].append((key, str(value).strip()))


async def _consume(response):
    capture = _capture()
    if not capture:
        return
    platform_type = capture["type"]
    marker = URL_MARKERS.get(platform_type)
    if not marker or not _matches(response, marker):
        return

    payload = await _read_payload(response)
    if payload is None or _capture() is not capture:  # 读取期间发布可能已结束
        return
    _collect_ids(capture, platform_type, payload)


def attach(page):
    """在发布页上监听响应；未开启捕获时直接返回。"""
    capture = _capture()
    if not capture:
        return

    def on_response(response):
        if not is_active():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # 没有事件循环时直接放弃：先建协程再失败会留下未 await 的告警
            return
        task = loop.create_task(_consume(response))
        capture["tasks"].add(task)
        task.add_done_callback(capture["tasks"].discard)

    page.on("response", on_response)


async def flush(timeout=FLUSH_TIMEOUT):
    """发布成功后等响应体读完，避免浏览器关闭时丢数据。"""
    capture = _capture()
    if not capture or not capture["tasks"]:
        return
    pending = list(capture["tasks"])
    await asyncio.wait(pending, timeout=timeout)


def end():
    """结束捕获并返回优先的作品 ID；没有可用 ID 时返回空字符串。"""
    capture = _capture()
    _state.capture = None
    if not capture or not capture["ids"]:
        return ""

    order = PREFERRED_KEYS.get(capture["type"], ())
    for key in order:
        for captured_key, value in capture["ids"]:
            if captured_key == key:
                return value
    return capture["ids"][0][1]
