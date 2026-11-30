"""作品库接口：分页查看发布过的作品，维护各平台链接。"""

from flask import Blueprint, jsonify, request

from myUtils.browser_open import (
    BrowserAlreadyOpen,
    BrowserLaunchError,
    LinkNotSupported,
    open_link,
)
from myUtils.publish_work_store import (
    EDITABLE_FIELDS,
    ensure_schema,
    list_works,
    update_work_links,
)
from myUtils.work_import.accounts import AccountNotFound

work_bp = Blueprint("work", __name__)

MAX_PAGE_SIZE = 100
MAX_URL_LENGTH = 500


def _normalize_url(value):
    """只接受空值或 http(s) 链接，返回 (值, 错误信息)。"""
    value = (value or "").strip()
    if not value:
        return "", None
    if len(value) > MAX_URL_LENGTH:
        return None, f"链接不能超过 {MAX_URL_LENGTH} 个字符"
    if not value.startswith(("http://", "https://")):
        return None, "链接必须以 http:// 或 https:// 开头"
    return value, None


@work_bp.route('/getPublishedWorks', methods=['GET'])
def get_published_works():
    """按发布时间倒序分页返回作品，最新的一页在最前。"""
    page = request.args.get('page', default=1, type=int) or 1
    page_size = request.args.get('pageSize', default=20, type=int) or 20
    page = max(page, 1)
    page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
    keyword = (request.args.get('keyword') or '').strip()

    try:
        items, total = list_works(page, page_size, keyword)
        return jsonify(
            {
                "code": 200,
                "msg": None,
                "data": {
                    "items": items,
                    "total": total,
                    "page": page,
                    "pageSize": page_size,
                },
            }
        ), 200
    except Exception as exc:
        print(f"获取作品库失败: {exc}")
        return jsonify({"code": 500, "msg": f"获取作品库失败: {exc}", "data": None}), 500


@work_bp.route('/updatePublishedWork', methods=['POST'])
def update_published_work():
    """手动补全或修正作品链接（发布时抓不到链接时使用）。"""
    data = request.get_json(silent=True) or {}
    work_id = data.get('id')
    if not isinstance(work_id, int):
        return jsonify({"code": 400, "msg": "作品 id 无效", "data": None}), 400

    fields = {}
    for key in EDITABLE_FIELDS:
        if key not in data:
            continue
        value, error = _normalize_url(data.get(key))
        if error:
            return jsonify({"code": 400, "msg": error, "data": None}), 400
        fields[key] = value

    if not fields:
        return jsonify({"code": 400, "msg": "没有需要更新的链接", "data": None}), 400

    try:
        if not update_work_links(work_id, fields):
            return jsonify({"code": 404, "msg": "作品不存在", "data": None}), 404
        return jsonify(
            {
                "code": 200,
                "msg": "保存成功",
                "data": {"id": work_id, **fields},
            }
        ), 200
    except Exception as exc:
        print(f"更新作品链接失败: {exc}")
        return jsonify({"code": 500, "msg": f"更新作品链接失败: {exc}", "data": None}), 500


# 打开链接时各异常对应的 HTTP 状态；没列出的一律当 500 由上层兜底
OPEN_LINK_ERROR_STATUS = (
    (LinkNotSupported, 400),
    (AccountNotFound, 404),
    (BrowserAlreadyOpen, 409),
    (BrowserLaunchError, 500),
)


def _status_for(error):
    for error_type, status in OPEN_LINK_ERROR_STATUS:
        if isinstance(error, error_type):
            return status
    raise error


def _launch_browser(platform_type, account_name, url):
    """调浏览器封装；把领域异常换成状态码，返回 (账号名, 错误响应)。"""
    try:
        return open_link(platform_type, account_name, url), None
    except Exception as error:  # noqa: BLE001 状态码由 OPEN_LINK_ERROR_STATUS 决定
        status = _status_for(error)
        return None, (jsonify({"code": status, "msg": str(error), "data": None}), status)


@work_bp.route('/openWorkLink', methods=['POST'])
def open_work_link():
    """用发布账号已保存的 Cookie 打开作品链接。

    默认浏览器里没有平台登录态，直接打开会跳到登录页，所以统一由后端拉起浏览器。
    """
    data = request.get_json(silent=True) or {}
    try:
        platform_type = int(data.get('platformType'))
    except (TypeError, ValueError):
        return jsonify({"code": 400, "msg": "平台类型无效", "data": None}), 400

    url = (data.get('url') or '').strip()
    if not url:
        return jsonify({"code": 400, "msg": "缺少链接地址", "data": None}), 400

    used_account, error = _launch_browser(
        platform_type, (data.get('accountName') or '').strip(), url
    )
    if error:
        return error

    message = f"已用「{used_account}」的 Cookie 打开浏览器" if used_account else "已打开浏览器"
    return jsonify({"code": 200, "msg": message, "data": {"accountName": used_account}}), 200


ensure_schema()
