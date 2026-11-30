"""发布与登录接口：参数校验、发布执行、Cookie 上传下载、SSE 通道。"""

import io
import json
from queue import Queue

import pytest
from flask import Flask

from myUtils import publish_api, publish_capture


@pytest.fixture
def base_dir(tmp_path, monkeypatch):
    """把 cookiesFile 等落盘位置指到临时目录。"""
    monkeypatch.setattr(publish_api, "BASE_DIR", tmp_path)
    (tmp_path / "cookiesFile").mkdir()
    return tmp_path


@pytest.fixture
def sse_client(base_dir, monkeypatch):
    """登录路由只验证分支，SSE 响应换成普通响应，避免流式读取卡住。"""
    from flask import Response

    monkeypatch.setattr(publish_api, "build_sse_response", lambda _queue: Response("ok"))
    monkeypatch.setattr(publish_api, "run_async_function", lambda *_args: None)
    app = Flask(__name__)
    app.register_blueprint(publish_api.publish_bp)
    return app.test_client()


def _insert_account(sql, platform_type=3, name="小号", cookie="douyin.json"):
    sql("INSERT INTO user_name (userName) VALUES (?)", (name,))
    sql(
        "INSERT INTO user_info (type, filePath, userName) VALUES (?, ?, ?)",
        (platform_type, cookie, name),
    )


def _publish_payload(**overrides):
    payload = {
        "fileList": ["a.mp4"],
        "accountList": ["小号"],
        "type": 3,
        "title": "标题",
        "userName": "小号",
        "publishBatchId": "batch-1",
    }
    payload.update(overrides)
    return payload


def test_convert_cookie_export_normalizes_fields():
    converted = publish_api._convert_cookie_export(
        [
            {"name": "sid", "value": "1", "domain": ".douyin.com", "expirationDate": 1700000000.5},
            {"name": "tmp", "session": True, "sameSite": "no_restriction"},
        ]
    )

    first, second = converted["cookies"]
    assert converted["origins"] == []
    assert (first["path"], first["expires"], first["sameSite"]) == ("/", 1700000000, "Lax")
    assert second["expires"] == -1
    assert second["sameSite"] == "None"
    assert second["httpOnly"] is False


def test_load_uploaded_cookie_accepts_both_shapes():
    exported = json.dumps([{"name": "sid", "value": "1"}])
    state = json.dumps({"cookies": [{"name": "sid"}], "origins": []})

    assert publish_api._load_uploaded_cookie(io.BytesIO(exported.encode()))["cookies"][0]["name"] == "sid"
    assert publish_api._load_uploaded_cookie(io.BytesIO(state.encode()))["origins"] == []

    with pytest.raises(ValueError):
        publish_api._load_uploaded_cookie(io.BytesIO(b'{"foo": 1}'))


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("", 400),
        ("?type=abc&id=x", 400),
        ("?type=3", 400),
        ("?type=3&id=不存在的名称", 400),
        ("?type=3&id=小号&accountId=9", 404),
    ],
)
def test_parse_login_request_rejects_bad_input(client, sql, query, status):
    _insert_account(sql)

    with client.application.test_request_context(f"/login{query}"):
        assert publish_api.parse_login_request()[3][1] == status


def test_parse_login_request_accepts_existing_account(client, sql):
    _insert_account(sql)

    with client.application.test_request_context("/login?type=3&id=小号&accountId=1"):
        platform_type, name, account_id, error = publish_api.parse_login_request()

    assert (platform_type, name, account_id, error) == (3, "小号", 1, None)


def test_parse_login_request_rejects_duplicate_new_account(client, sql):
    _insert_account(sql)

    with client.application.test_request_context("/login?type=3&id=小号"):
        _t, _n, _a, error = publish_api.parse_login_request()

    assert error[1] == 409


def test_login_route_starts_stream(sse_client, sql):
    sql("INSERT INTO user_name (userName) VALUES ('小号')")

    response = sse_client.get("/login?type=3&id=小号")

    assert response.status_code == 200
    assert publish_api.active_queues.get("小号") is not None


def test_invalid_publish_args_reports_first_problem():
    cases = [
        ({"file_list": [], "account_list": [1], "type": 3, "title": "t"}, "文件列表不能为空"),
        ({"file_list": [1], "account_list": [], "type": 3, "title": "t"}, "账号列表不能为空"),
        ({"file_list": [1], "account_list": [1], "type": 0, "title": "t"}, "平台类型不能为空"),
        ({"file_list": [1], "account_list": [1], "type": 3, "title": ""}, "标题不能为空"),
        ({"file_list": [1], "account_list": [1], "type": 3, "title": "t"}, None),
    ]
    for args, expected in cases:
        assert publish_api._invalid_publish_args(args) == expected


def test_post_video_publishes_and_records_work(client, sql, monkeypatch):
    _insert_account(sql)
    monkeypatch.setattr(publish_api, "dispatch_publish", lambda _args: True)
    monkeypatch.setattr(publish_capture, "end", lambda: "7345678901234567890")

    response = client.post("/postVideo", json=_publish_payload())

    assert response.status_code == 200
    assert response.get_json()["msg"] == "发布任务已提交"
    log = sql("SELECT status FROM publish_log")[0]
    assert log["status"] == publish_api.PUBLISH_LOG_SUCCESS
    work_url = sql("SELECT douyinUrl FROM published_work")[0]["douyinUrl"]
    assert "work-detail/7345678901234567890" in work_url


def test_post_video_rejects_empty_body_and_bad_fields(client, sql):
    assert client.post("/postVideo", json={}).status_code == 400
    assert client.post("/postVideo", json=_publish_payload(fileList=[])).status_code == 400


def test_post_video_marks_unsupported_platform(client, sql, monkeypatch):
    _insert_account(sql, 9, "未知平台")
    response = client.post("/postVideo", json=_publish_payload(type=9))

    assert response.status_code == 400
    assert "不支持的平台类型" in response.get_json()["msg"]
    assert sql("SELECT status FROM publish_log")[0]["status"] == publish_api.PUBLISH_LOG_FAILED


def test_post_video_reports_uploader_failure(client, sql, monkeypatch):
    _insert_account(sql)

    def boom(_args):
        raise RuntimeError("选择器没找到")

    monkeypatch.setattr(publish_api, "dispatch_publish", boom)
    response = client.post("/postVideo", json=_publish_payload())

    assert response.status_code == 500
    assert "选择器没找到" in response.get_json()["msg"]


def test_post_video_batch_requires_array(client):
    assert client.post("/postVideoBatch", json={"a": 1}).status_code == 400


def test_post_video_batch_publishes_each_item(client, sql, monkeypatch):
    _insert_account(sql)
    calls = []
    monkeypatch.setattr(publish_api, "dispatch_publish", lambda args: calls.append(args["title"]) or True)

    response = client.post("/postVideoBatch", json=[_publish_payload(title="甲"), _publish_payload(title="乙")])

    assert response.status_code == 200
    assert calls == ["甲", "乙"]


def test_draft_publish_skips_work_record():
    publish_api.record_work_after_publish({"is_draft": True}, "123")
    publish_api.record_work_after_publish(
        {"is_draft": False, "title": "", "type": 3, "batch_id": "", "user_name": ""}
    )


def test_get_publish_logs_deserializes_json_fields(client, sql, monkeypatch):
    sql(
        "INSERT INTO publish_log (userName, type, title, fileList, accountList, status) "
        "VALUES ('小号', 3, '标题', '[\"a.mp4\"]', 'oops', 1)"
    )

    body = client.get("/getPublishLogs").get_json()

    assert body["data"][0]["fileList"] == ["a.mp4"]
    assert body["data"][0]["accountList"] == []

    monkeypatch.setattr(publish_api.db, "connect", lambda **_: 1 / 0)
    assert client.get("/getPublishLogs").status_code == 500


def test_upload_cookie_validation(client, sql, base_dir):
    no_file = client.post("/uploadCookie", data={}, content_type="multipart/form-data")
    assert no_file.status_code == 400

    bad_ext = client.post(
        "/uploadCookie",
        data={"file": (io.BytesIO(b"{}"), "a.txt")},
        content_type="multipart/form-data",
    )
    assert bad_ext.status_code == 400

    missing_form = client.post(
        "/uploadCookie",
        data={"file": (io.BytesIO(b"[]"), "a.json")},
        content_type="multipart/form-data",
    )
    assert missing_form.status_code == 400

    unknown_account = client.post(
        "/uploadCookie",
        data={"file": (io.BytesIO(b"[]"), "a.json"), "id": "9", "platform": "3"},
        content_type="multipart/form-data",
    )
    assert unknown_account.status_code == 404


def test_upload_cookie_writes_storage_state(client, sql, base_dir):
    _insert_account(sql)

    response = client.post(
        "/uploadCookie",
        data={"file": (io.BytesIO(json.dumps([{"name": "sid", "value": "1"}]).encode()), "a.json"),
              "id": "1", "platform": "3"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    saved = json.loads((base_dir / "cookiesFile" / "douyin.json").read_text(encoding="utf-8"))
    assert saved["cookies"][0]["name"] == "sid"


def test_upload_cookie_rejects_broken_json(client, sql, base_dir):
    _insert_account(sql)

    response = client.post(
        "/uploadCookie",
        data={"file": (io.BytesIO(b"{oops"), "a.json"), "id": "1", "platform": "3"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert "解析失败" in response.get_json()["msg"]


def test_download_cookie_guards_paths(client, base_dir):
    assert client.get("/downloadCookie").status_code == 400
    assert client.get("/downloadCookie?filePath=../secret.json").status_code == 400
    assert client.get("/downloadCookie?filePath=missing.json").status_code == 404

    (base_dir / "cookiesFile" / "ok.json").write_text("{}", encoding="utf-8")
    response = client.get("/downloadCookie?filePath=ok.json")
    assert response.status_code == 200
    assert response.data == b"{}"


def test_run_async_function_reports_unknown_platform(monkeypatch):
    queue = Queue()
    publish_api.run_async_function("9", "小号", queue)

    assert queue.get() == "500"


def test_run_async_function_runs_handler(monkeypatch):
    seen = []

    async def handler(id, queue, account_id):
        seen.append((id, account_id))

    monkeypatch.setitem(publish_api.LOGIN_HANDLERS, "3", handler)
    publish_api.run_async_function("3", "小号", Queue(), 7)

    assert seen == [("小号", 7)]


class _EmptyOnceQueue:
    """第一次报告空队列，第二次打断生成器，避免死循环。"""

    def __init__(self):
        self.calls = 0

    def empty(self):
        self.calls += 1
        if self.calls > 1:
            raise RuntimeError("测试打断")
        return True


def test_sse_stream_yields_messages(monkeypatch):
    queue = Queue()
    queue.put("200")
    stream = publish_api.sse_stream(queue)
    assert next(stream) == "data: 200\n\n"

    sleeps = []
    monkeypatch.setattr(publish_api.time, "sleep", sleeps.append)
    with pytest.raises(RuntimeError, match="测试打断"):
        next(publish_api.sse_stream(_EmptyOnceQueue()))
    assert sleeps == [0.1]


def test_build_sse_response_sets_headers():
    response = publish_api.build_sse_response(Queue())

    assert response.headers["Cache-Control"] == "no-cache"
    assert response.headers["X-Accel-Buffering"] == "no"
    response.close()


def test_find_cookie_path_returns_none_for_unknown_account(sql):
    assert publish_api.find_cookie_path(9) is None
