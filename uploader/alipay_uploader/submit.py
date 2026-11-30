# -*- coding: utf-8 -*-
"""支付宝「确认发布」提交：点击、拦截优化项弹窗、等结果，并留存提交阶段的网络事件做诊断。"""

from __future__ import annotations

import asyncio
import json as _json
import time

from playwright.async_api import Page

from uploader.alipay_uploader.common import _msg, alipay_logger

# 提交阶段诊断用：把「确认发布」按钮的状态、遮挡元素、可见弹窗与页面错误提示一次性抓出来
CLICK_DIAG_JS = """
() => {
  const btns = Array.from(document.querySelectorAll('button')).filter(b => (b.innerText || '').includes('确认发布'));
  const confirmButtons = btns.map((b, i) => {
    const r = b.getBoundingClientRect();
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height / 2;
    const topEl = document.elementFromPoint(cx, cy);
    return {
      i,
      text: (b.innerText || '').trim(),
      disabled: !!b.disabled,
      ariaDisabled: b.getAttribute('aria-disabled'),
      className: b.className,
      rect: { x: r.x, y: r.y, w: r.width, h: r.height },
      topElement: topEl ? `${topEl.tagName}.${topEl.className || ''}` : null,
    };
  });

  const visibleModals = Array.from(document.querySelectorAll('.antd5-modal-wrap, .antd5-message, .antd5-notification')).filter(el => {
    const st = window.getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return st.display !== 'none' && st.visibility !== 'hidden' && r.width > 0 && r.height > 0;
  }).slice(0, 5).map(el => ({
    cls: el.className,
    text: (el.textContent || '').trim().slice(0, 120),
  }));

  const errorHints = Array.from(document.querySelectorAll('.antd5-form-item-explain-error, .ant-form-item-explain-error, [class*="error"]')).map(el => (el.textContent || '').trim()).filter(Boolean).slice(0, 8);

  return {
    url: location.href,
    title: document.title,
    readyState: document.readyState,
    confirmButtons,
    visibleModals,
    errorHints,
    activeElement: document.activeElement ? `${document.activeElement.tagName}.${document.activeElement.className || ''}` : null,
  };
}
"""

SUCCESS_TOAST_SELECTOR = (
    '.antd5-message-notice-content:has-text("发布成功"), '
    '.antd5-message-notice-content:has-text("提交成功"), '
    '.antd5-message-notice-content:has-text("提交审核"), '
    '.antd5-message-notice-content:has-text("审核中")'
)
FAIL_TOAST_SELECTOR = (
    '.antd5-message-notice-content:has-text("发布失败"), '
    '.antd5-message-notice-content:has-text("提交失败"), '
    '.antd5-message-notice-content:has-text("请稍后重试")'
)
# 提交发布阶段的请求特征，用于判断"到底有没有真的提交出去"
WATCH_URL_KEYS = (
    "publish",
    "publishshortvideo",
    "content-creation",
    "posts",
    "submit",
    "short-video",
    "captcha.alipay.com/api/v1/captcha/verify",
)

PUBLISH_TIMEOUT_SECONDS = 90
RETRY_INTERVAL_SECONDS = 8
MAX_SUBMIT_RETRIES = 3


def _watch_url(url: str) -> bool:
    lowered = (url or "").lower()
    return any(key in lowered for key in WATCH_URL_KEYS)


class PublishSubmitter:
    """点「确认发布」并等结果，期间把相关网络事件留存下来用于失败定位。"""

    def __init__(self, page: Page):
        self.page = page
        self.net_events: list[tuple[str, str, int | None, str]] = []
        self.req_events: list[tuple[str, str, str]] = []
        self.net_tasks: list[asyncio.Task] = []
        self.aigc_retried = False
        self.submit_click_retries = 0
        self.last_click_ts = time.monotonic()

    async def submit(self) -> None:
        publish_btn = self.page.get_by_role("button", name="确认发布").first
        await publish_btn.wait_for(state="visible", timeout=30000)
        # 某些账号下点击后不会立即跳 posts，需同时观察成功提示文案
        if await publish_btn.is_disabled():
            raise RuntimeError("确认发布按钮仍不可点击，无法提交")

        self._attach_listeners()
        try:
            await self._click_publish(publish_btn)
            await self._wait_publish_result(publish_btn)
        finally:
            await self._detach_listeners()

    async def _click_publish(self, publish_btn) -> None:
        """点击前/后各采一次诊断，并放行可能立即弹出的优化项拦截弹窗。"""
        await self._collect_click_diag("点击前")
        await publish_btn.click()
        await self.page.wait_for_timeout(600)
        await self._collect_click_diag("首次点击后")
        # 首次点击后可能立即弹出优化项拦截弹窗，先放行一次
        await self._dismiss_quality_modal()

    async def _wait_publish_result(self, publish_btn) -> None:
        """轮询等发布结果：跳转 posts / 成功 toast / 失败 toast，超时抛错。"""
        page = self.page
        start = time.monotonic()
        self.last_click_ts = start
        success_toast = page.locator(SUCCESS_TOAST_SELECTOR).first
        fail_toast = page.locator(FAIL_TOAST_SELECTOR).first

        while time.monotonic() - start <= PUBLISH_TIMEOUT_SECONDS:
            if "/content-creation/posts" in page.url:
                alipay_logger.success(_msg("🥳", "视频发布成功"))
                return

            # 优化项弹窗可能延迟出现，随时拦截提交，随见随点「继续发布」放行
            await self._dismiss_quality_modal()
            await self._retry_after_aigc(publish_btn)
            await self._retry_without_signal(publish_btn)

            if await self._hit_toast(success_toast):
                return
            self._raise_on_fail_toast(await self._toast_visible(fail_toast))
            await page.wait_for_timeout(1000)

        raise RuntimeError(f"发布后未检测到成功信号（90s），当前地址: {page.url}")

    async def _retry_after_aigc(self, publish_btn) -> None:
        """命中 AIGC 预处理链路后页面通常仍停在发布页，需要再点一次确认发布才真正提交。"""
        if self.aigc_retried or not self._saw_aigc_done():
            return
        try:
            if await publish_btn.count() and not await publish_btn.is_disabled():
                await publish_btn.click()
                self.aigc_retried = True
                alipay_logger.info(_msg("🔁", "检测到 AIGC 预处理完成，已二次点击确认发布"))
                await self.page.wait_for_timeout(500)
                await self._collect_click_diag("AIGC后二次点击后")
        except Exception:
            pass

    async def _retry_without_signal(self, publish_btn) -> None:
        """一直没看到提交请求信号时补点确认发布（最多 3 次，间隔 8s）。"""
        if self._saw_captcha_verify() or self._saw_publish_submit():
            return
        if self.submit_click_retries >= MAX_SUBMIT_RETRIES:
            return
        if time.monotonic() - self.last_click_ts < RETRY_INTERVAL_SECONDS:
            return
        try:
            if await publish_btn.count() and not await publish_btn.is_disabled():
                await publish_btn.click()
                self.submit_click_retries += 1
                self.last_click_ts = time.monotonic()
                alipay_logger.info(
                    _msg("🔁", f"未检测到提交请求信号，重试点击确认发布（{self.submit_click_retries}/3）")
                )
                await self.page.wait_for_timeout(500)
                await self._collect_click_diag(f"重试点击后#{self.submit_click_retries}")
        except Exception:
            pass

    async def _dismiss_quality_modal(self) -> bool:
        """点"确认发布"后支付宝可能弹「发现N个优化项」质量提示弹窗（封面断字/标题断字等），
        拦截真正提交导致 90s 超时。弹窗里「继续发布」才是放行，「返回更换」虽是主按钮样式
        却会退回修改，必须按文案点「继续发布」。返回是否点到了。"""
        try:
            btn = self.page.locator(
                '.antd5-modal-wrap button:has-text("继续发布"), .antd5-modal button:has-text("继续发布")'
            ).first
            if await btn.count() and await btn.is_visible():
                await btn.click(timeout=3000)
                alipay_logger.info(_msg("✅", "已点击优化项弹窗「继续发布」放行提交"))
                await self.page.wait_for_timeout(500)
                return True
        except Exception as exc:
            alipay_logger.warning(_msg("😵", f"点击「继续发布」失败: {exc}"))
        return False

    async def _collect_click_diag(self, tag: str) -> None:
        try:
            diag = await self.page.evaluate(CLICK_DIAG_JS)
            alipay_logger.info(_msg("🔍", f"{tag}: {_json.dumps(diag, ensure_ascii=False)[:1000]}"))
        except Exception as exc:
            alipay_logger.warning(_msg("🔍", f"{tag}: 诊断采集失败: {exc}"))

    async def _toast_visible(self, toast) -> bool:
        try:
            return bool(await toast.count()) and await toast.is_visible()
        except Exception:
            return False

    async def _hit_toast(self, toast) -> bool:
        if not await self._toast_visible(toast):
            return False
        alipay_logger.success(_msg("🥳", "视频发布成功（toast 命中）"))
        return True

    @staticmethod
    def _raise_on_fail_toast(visible: bool) -> None:
        if visible:
            raise RuntimeError("发布失败（页面返回失败提示）")

    def _saw_aigc_done(self) -> bool:
        return any(
            "querylooptask" in url.lower() and '"done":true' in (body or "").lower()
            for _, url, _, body in self.net_events
        )

    def _saw_captcha_verify(self) -> bool:
        return any("captcha.alipay.com/api/v1/captcha/verify" in url.lower() for _, url, _, _ in self.net_events)

    def _saw_publish_submit(self) -> bool:
        return any("publishshortvideo.json" in url.lower() for _, url, _, _ in self.net_events)

    def _attach_listeners(self) -> None:
        self.page.on("response", self._on_response)
        self.page.on("request", self._on_request)

    async def _detach_listeners(self) -> None:
        self.page.remove_listener("response", self._on_response)
        self.page.remove_listener("request", self._on_request)
        if self.net_tasks:
            try:
                await asyncio.wait(self.net_tasks, timeout=3)
            except Exception:
                pass
        self._log_events()

    def _log_events(self) -> None:
        if self.req_events:
            alipay_logger.info(_msg("🧾", f"提交阶段请求事件 {len(self.req_events)} 条（最近10条）"))
            for method, url, body in self.req_events[-10:]:
                alipay_logger.info(_msg("🧾", f"REQ {method} {url} | {body}"))
        if self.net_events:
            alipay_logger.info(_msg("🧾", f"提交阶段网络事件 {len(self.net_events)} 条（最近10条）"))
            for method, url, status, body in self.net_events[-10:]:
                alipay_logger.info(_msg("🧾", f"{method} {status} {url} | {body}"))

    def _on_response(self, resp) -> None:
        try:
            self.net_tasks.append(asyncio.create_task(self._collect_response(resp)))
        except Exception:
            pass

    def _on_request(self, req) -> None:
        try:
            if not _watch_url(req.url):
                return
            body = (req.post_data or "").strip().replace("\n", " ")
            self.req_events.append((req.method, req.url, body[:220]))
        except Exception:
            pass

    async def _collect_response(self, resp) -> None:
        try:
            if not _watch_url(resp.url):
                return
            merged = f"req={await self._read_request_body(resp)} resp={await self._read_response_text(resp)}"
            self.net_events.append((resp.request.method, resp.url, resp.status, merged.strip()[:380]))
        except Exception:
            pass

    @staticmethod
    async def _read_request_body(resp) -> str:
        try:
            return (resp.request.post_data or "").strip().replace("\n", " ")[:180]
        except Exception:
            return ""

    @staticmethod
    async def _read_response_text(resp) -> str:
        content_type = (resp.headers or {}).get("content-type", "").lower()
        if "json" not in content_type and "text" not in content_type:
            return ""
        try:
            return (await resp.text() or "").strip().replace("\n", " ")[:180]
        except Exception:
            return ""
