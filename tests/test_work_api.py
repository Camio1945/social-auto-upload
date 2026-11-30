"""作品库接口：分页查询、链接修正、用账号 Cookie 打开链接。"""

import pytest

from myUtils import browser_open, work_api
from myUtils.work_import.accounts import AccountNotFound


def _seed(sql, count=2):
    for index in range(count):
        sql(
            "INSERT INTO published_work (batchId, title, douyinUrl) VALUES (?, ?, ?)",
            (f"batch-{index}", f"标题{index}", f"https://example.com/{index}"),
        )


def test_get_works_pages_and_clamps_arguments(client, sql):
    _seed(sql, 3)

    body = client.get("/getPublishedWorks?page=0&pageSize=999").get_json()

    assert body["code"] == 200
    assert body["data"]["page"] == 1
    assert body["data"]["pageSize"] == work_api.MAX_PAGE_SIZE
    assert body["data"]["total"] == 3


def test_get_works_filters_by_keyword(client, sql):
    _seed(sql, 3)

    body = client.get("/getPublishedWorks?keyword=标题1").get_json()

    assert body["data"]["total"] == 1
    assert body["data"]["items"][0]["title"] == "标题1"


def test_get_works_reports_failure(client, monkeypatch):
    monkeypatch.setattr(work_api, "list_works", lambda *_: 1 / 0)

    assert client.get("/getPublishedWorks").status_code == 500


@pytest.mark.parametrize(
    ("payload", "msg"),
    [
        ({"id": "x", "wechatUrl": ""}, "作品 id 无效"),
        ({"id": 1, "wechatUrl": "ftp://a"}, "链接必须以 http:// 或 https:// 开头"),
        ({"id": 1, "wechatUrl": "https://" + "a" * 600}, "链接不能超过 500 个字符"),
        ({"id": 1}, "没有需要更新的链接"),
    ],
)
def test_update_work_rejects_bad_payload(client, sql, payload, msg):
    _seed(sql)

    response = client.post("/updatePublishedWork", json=payload)

    assert response.status_code == 400
    assert response.get_json()["msg"] == msg


def test_update_work_saves_links_and_reports_missing_row(client, sql):
    _seed(sql)

    saved = client.post(
        "/updatePublishedWork",
        json={"id": 1, "wechatUrl": " https://channels.weixin.qq.com/x ", "xhsUrl": ""},
    )
    missing = client.post("/updatePublishedWork", json={"id": 99, "wechatUrl": "https://a.com"})

    assert saved.status_code == 200
    assert saved.get_json()["data"]["wechatUrl"] == "https://channels.weixin.qq.com/x"
    assert sql("SELECT wechatUrl FROM published_work WHERE id = 1")[0]["wechatUrl"] == (
        "https://channels.weixin.qq.com/x"
    )
    assert missing.status_code == 404


def test_update_work_reports_database_failure(client, monkeypatch):
    monkeypatch.setattr(work_api, "update_work_links", lambda *_: 1 / 0)

    assert client.post("/updatePublishedWork", json={"id": 1, "wechatUrl": ""}).status_code == 500


@pytest.mark.parametrize(
    ("payload", "msg"),
    [
        ({"platformType": "x", "url": "https://a.com"}, "平台类型无效"),
        ({"platformType": 3, "url": "   "}, "缺少链接地址"),
    ],
)
def test_open_link_rejects_bad_payload(client, payload, msg):
    response = client.post("/openWorkLink", json=payload)

    assert response.status_code == 400
    assert response.get_json()["msg"] == msg


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (browser_open.LinkNotSupported("平台不支持"), 400),
        (AccountNotFound("没账号"), 404),
        (browser_open.BrowserAlreadyOpen("已打开"), 409),
        (browser_open.BrowserLaunchError("起不来"), 500),
    ],
)
def test_open_link_maps_domain_errors(client, monkeypatch, error, status):
    def boom(*_args):
        raise error

    monkeypatch.setattr(work_api, "open_link", boom)
    response = client.post("/openWorkLink", json={"platformType": 3, "url": "https://a.com"})

    assert response.status_code == status


def test_open_link_reports_used_account(client, monkeypatch):
    monkeypatch.setattr(work_api, "open_link", lambda *_: "小号")
    with_account = client.post(
        "/openWorkLink", json={"platformType": 3, "accountName": "小号", "url": "https://a.com"}
    )

    monkeypatch.setattr(work_api, "open_link", lambda *_: "")
    without_account = client.post("/openWorkLink", json={"platformType": 3, "url": "https://a.com"})

    assert with_account.get_json()["msg"] == "已用「小号」的 Cookie 打开浏览器"
    assert with_account.get_json()["data"] == {"accountName": "小号"}
    assert without_account.get_json()["msg"] == "已打开浏览器"


def test_normalize_url_accepts_empty_and_http():
    assert work_api._normalize_url(None) == ("", None)
    assert work_api._normalize_url("https://a.com") == ("https://a.com", None)
    assert work_api._normalize_url("http://a.com")[0] == "http://a.com"
