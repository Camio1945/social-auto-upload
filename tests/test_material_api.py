"""素材接口：上传落盘、列表、下载与删除。"""

import io

import pytest

from myUtils import material_api


@pytest.fixture
def video_dir(tmp_path, monkeypatch):
    """把素材目录与 BASE_DIR 都指到临时目录。"""
    monkeypatch.setattr(material_api, "BASE_DIR", tmp_path)
    target = tmp_path / "videoFile"
    monkeypatch.setattr(material_api, "VIDEO_DIR", target)
    return target


def _upload(client, name="demo.mp4", data=b"binary", endpoint="/upload", **extra):
    payload = {"file": (io.BytesIO(data), name), **extra}
    return client.post(endpoint, data=payload, content_type="multipart/form-data")


def test_safe_filename_keeps_chinese_and_strips_path(tmp_path):
    assert material_api.safe_filename("../../视频 01.mp4") == "视频 01.mp4"
    assert material_api.safe_filename('a<b>:c|d?.mp4') == "a_b__c_d_.mp4"


def test_upload_writes_prefixed_file(client, video_dir):
    response = _upload(client)

    body = response.get_json()
    assert response.status_code == 200
    saved = video_dir / body["data"]
    assert saved.is_file()
    assert saved.read_bytes() == b"binary"


@pytest.mark.parametrize(
    ("form", "status"),
    [
        ({}, 400),
        ({"file": (io.BytesIO(b"x"), "")}, 400),
        ({"file": (io.BytesIO(b"x"), "///")}, 400),
    ],
)
def test_upload_rejects_bad_payload(client, video_dir, form, status):
    response = client.post("/upload", data=form, content_type="multipart/form-data")

    assert response.status_code == status


def test_upload_reports_write_failure(client, video_dir, monkeypatch):
    def boom():
        raise OSError("磁盘满了")

    monkeypatch.setattr(material_api, "ensure_video_dir", boom)
    response = _upload(client)

    assert response.status_code == 500
    assert "磁盘满了" in response.get_json()["msg"]


def test_upload_save_uses_custom_name_and_records_row(client, video_dir, sql):
    response = _upload(client, name="原始.mp4", filename="自定义标题", endpoint="/uploadSave")

    body = response.get_json()
    assert response.status_code == 200
    assert body["data"]["filename"] == "自定义标题.mp4"
    assert "自定义标题.mp4" in body["data"]["filepath"]

    rows = sql("SELECT filename, filesize, file_path FROM file_records")
    assert rows[0]["filename"] == "自定义标题.mp4"
    assert rows[0]["filesize"] == 0.0
    assert rows[0]["file_path"] == body["data"]["filepath"]


def test_upload_save_rejects_missing_file(client, video_dir):
    assert client.post("/uploadSave", data={}, content_type="multipart/form-data").status_code == 400
    empty = client.post(
        "/uploadSave",
        data={"file": (io.BytesIO(b"x"), "")},
        content_type="multipart/form-data",
    )
    assert empty.status_code == 400


def test_upload_save_reports_failure(client, video_dir, monkeypatch):
    monkeypatch.setattr(material_api, "save_upload_record", lambda *_: 1 / 0)

    response = _upload(client, endpoint="/uploadSave")

    assert response.status_code == 500
    assert "upload failed" in response.get_json()["msg"]


def test_get_file_serves_bytes_and_blocks_traversal(client, video_dir):
    video_dir.mkdir()
    (video_dir / "ok.mp4").write_bytes(b"data")

    assert client.get("/getFile?filename=ok.mp4").data == b"data"
    assert client.get("/getFile").status_code == 400
    assert client.get("/getFile?filename=../secret").status_code == 400
    assert client.get("/getFile?filename=/etc/passwd").status_code == 400


def test_get_files_extracts_uuid_and_reports_failure(client, sql, monkeypatch):
    sql(
        "INSERT INTO file_records (filename, filesize, file_path) VALUES (?, ?, ?)",
        ("a.mp4", 1.0, "uuid-1_a.mp4"),
    )
    sql("INSERT INTO file_records (filename, filesize, file_path) VALUES ('b.mp4', 1.0, NULL)")

    body = client.get("/getFiles").get_json()

    assert [row["uuid"] for row in body["data"]] == ["uuid-1", ""]

    monkeypatch.setattr(material_api.db, "connect", lambda **_: 1 / 0)
    assert client.get("/getFiles").status_code == 500


def test_delete_file_removes_row_and_media(client, sql, video_dir):
    video_dir.mkdir()
    (video_dir / "uuid-1_a.mp4").write_bytes(b"data")
    sql(
        "INSERT INTO file_records (filename, filesize, file_path) VALUES (?, ?, ?)",
        ("a.mp4", 1.0, "uuid-1_a.mp4"),
    )

    response = client.get("/deleteFile?id=1")

    assert response.status_code == 200
    assert response.get_json()["data"] == {"id": 1, "filename": "a.mp4"}
    assert sql("SELECT id FROM file_records") == []
    assert not (video_dir / "uuid-1_a.mp4").exists()


@pytest.mark.parametrize(("query", "status"), [("", 400), ("?id=x", 400), ("?id=7", 404)])
def test_delete_file_rejects_bad_input(client, query, status):
    assert client.get(f"/deleteFile{query}").status_code == status


def test_delete_file_reports_failure(client, sql, monkeypatch):
    sql("INSERT INTO file_records (filename, filesize, file_path) VALUES ('a.mp4', 1.0, NULL)")
    monkeypatch.setattr(material_api, "remove_stored_file", lambda *_: 1 / 0)

    assert client.get("/deleteFile?id=1").status_code == 500
