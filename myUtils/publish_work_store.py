"""作品库：按发布批次保存标题与各平台作品链接。

一次「发布」动作会给每个平台各发一次请求，前端为这批请求带上同一个
batchId；后端据此把多个平台的成功结果合并到一条记录。之后重新发布同一
标题会使用新的批次号，因此会新增一条记录而不是覆盖历史。

库里不存视频，只存标题和可点击的平台链接。
"""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from conf import BASE_DIR
from db.createTable import ensure_published_work_table

DB_PATH = Path(BASE_DIR / "db" / "database.db")

# 平台类型：1 小红书 2 视频号 3 抖音 4 快手
PLATFORM_URL_FIELDS = {
    1: "xhsUrl",
    2: "wechatUrl",
    3: "douyinUrl",
    4: "kuaishouUrl",
}

# 视频号没有单条作品的可直达地址，统一指向「互动管理 - 评论」页
WECHAT_COMMENT_URL = "https://channels.weixin.qq.com/platform/interaction/comment"
DOUYIN_WORK_URL = (
    "https://creator.douyin.com/creator-micro/work-management/work-detail/"
    "{work_id}?enter_from=content&tabKey=commentManagement"
)
KUAISHOU_COMMENT_URL = "https://cp.kuaishou.com/article/comment?photoId={work_id}"

EDITABLE_FIELDS = ("wechatUrl", "douyinUrl", "kuaishouUrl", "xhsUrl")


def _connect():
    return sqlite3.connect(DB_PATH, timeout=30)


def ensure_schema():
    """后端启动时确保作品库表存在，不依赖手动执行建库脚本。"""
    with closing(_connect()) as conn:
        ensure_published_work_table(conn.cursor())
        conn.commit()


def build_work_url(platform_type, work_id):
    """按平台把作品 ID 拼成可点击链接；缺少 ID 时返回空字符串。"""
    work_id = (work_id or "").strip()
    if platform_type == 2:
        return WECHAT_COMMENT_URL
    if platform_type == 3 and work_id:
        return DOUYIN_WORK_URL.format(work_id=work_id)
    if platform_type == 4 and work_id:
        return KUAISHOU_COMMENT_URL.format(work_id=work_id)
    return ""


def _upsert_work(title, batch_id, account_name, published_at, links):
    """按 batchId 幂等写入一条作品；链接为空时保留库里已有值。"""
    fields = {key: (value or "") for key, value in links.items() if key in EDITABLE_FIELDS}
    columns = ["batchId", "title", "accountName", "publishedAt", *fields]
    values = [batch_id, title, account_name, published_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")]
    values.extend(fields.values())

    assignments = [
        "title = excluded.title",
        "accountName = CASE WHEN excluded.accountName <> '' "
        "THEN excluded.accountName ELSE published_work.accountName END",
    ]
    for field in fields:
        assignments.append(
            f"{field} = CASE WHEN excluded.{field} <> '' THEN excluded.{field} ELSE published_work.{field} END"
        )
    assignments.append("updatedAt = datetime('now', 'localtime')")
    placeholders = ", ".join(["?"] * len(columns))

    sql = f'''
        INSERT INTO published_work ({", ".join(columns)})
        VALUES ({placeholders})
        ON CONFLICT(batchId) DO UPDATE SET {", ".join(assignments)}
    '''
    try:
        with closing(_connect()) as conn:
            conn.execute(sql, values)
            conn.commit()
        return True
    except Exception as exc:
        print(f"写入作品库失败: {exc}")
        return False


def record_publish_success(title, platform_type, batch_id, account_name, work_id=None):
    """发布成功后写入/合并作品库记录；失败只打印日志，不影响发布结果。"""
    field = PLATFORM_URL_FIELDS.get(platform_type)
    title = (title or "").strip()
    if not field or not title or not batch_id:
        return False
    url = build_work_url(platform_type, work_id)
    return _upsert_work(title, batch_id, (account_name or "").strip(), None, {field: url})


def record_imported_work(title, batch_id, published_at, account_name="", links=None):
    """回填平台上已有的作品：publishedAt 用真实发布时间，便于按时间还原顺序。"""
    title = (title or "").strip()
    if not title or not batch_id:
        return False
    return _upsert_work(title, batch_id, (account_name or "").strip(), published_at, links or {})


def list_works(page=1, page_size=20, keyword=""):
    """按 id 倒序分页返回作品；keyword 按标题模糊匹配。"""
    page = max(int(page or 1), 1)
    page_size = min(max(int(page_size or 20), 1), 100)
    keyword = (keyword or "").strip()

    where = ""
    params = []
    if keyword:
        where = "WHERE title LIKE ?"
        params.append(f"%{keyword}%")

    with closing(_connect()) as conn:
        conn.row_factory = sqlite3.Row
        total = conn.execute(f"SELECT COUNT(*) FROM published_work {where}", params).fetchone()[0]
        rows = conn.execute(
            f'''
            SELECT id, batchId, title, accountName, wechatUrl, douyinUrl,
                   kuaishouUrl, xhsUrl, publishedAt, updatedAt
            FROM published_work
            {where}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            ''',
            [*params, page_size, (page - 1) * page_size],
        ).fetchall()
    return [dict(row) for row in rows], total


def update_work_links(work_id, fields):
    """更新指定记录的链接字段，返回是否命中记录。"""
    updates = {key: value for key, value in fields.items() if key in EDITABLE_FIELDS}
    if not updates:
        return False

    assignments = ", ".join(f"{key} = ?" for key in updates)
    params = [*updates.values(), work_id]
    with closing(_connect()) as conn:
        cursor = conn.execute(
            f"UPDATE published_work SET {assignments}, updatedAt = datetime('now', 'localtime') WHERE id = ?",
            params,
        )
        conn.commit()
        return cursor.rowcount > 0


ensure_schema()
