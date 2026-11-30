import sqlite3
from pathlib import Path

# 数据库文件路径（与脚本同目录，如果不存在会自动创建）
db_file = Path(__file__).parent / "database.db"

# 名称表：账号名称的唯一来源，user_info.userName 外键引用此表
CREATE_USER_NAME_SQL = '''
CREATE TABLE IF NOT EXISTS user_name (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    userName TEXT NOT NULL UNIQUE
)
'''

# 账号记录表（新建库时直接带外键）
CREATE_USER_INFO_SQL = '''
CREATE TABLE IF NOT EXISTS user_info (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type INTEGER NOT NULL,
    filePath TEXT NOT NULL,
    userName TEXT NOT NULL,
    status INTEGER DEFAULT 0,
    lastCheckedAt TEXT,
    FOREIGN KEY (userName) REFERENCES user_name (userName)
        ON UPDATE CASCADE ON DELETE RESTRICT
)
'''

# 旧库升级：SQLite 不支持 ALTER TABLE 加外键，需重建表
CREATE_USER_INFO_NEW_SQL = '''
CREATE TABLE user_info_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type INTEGER NOT NULL,
    filePath TEXT NOT NULL,
    userName TEXT NOT NULL,
    status INTEGER DEFAULT 0,
    lastCheckedAt TEXT,
    FOREIGN KEY (userName) REFERENCES user_name (userName)
        ON UPDATE CASCADE ON DELETE RESTRICT
)
'''

# 同一名称在同一平台只能有一个账号
CREATE_USER_INFO_UNIQUE_INDEX_SQL = '''
CREATE UNIQUE INDEX IF NOT EXISTS idx_user_info_user_name_type
    ON user_info (userName, type)
'''

# 文件记录表
CREATE_FILE_RECORDS_SQL = '''
CREATE TABLE IF NOT EXISTS file_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    filesize REAL,
    upload_time DATETIME DEFAULT CURRENT_TIMESTAMP,
    file_path TEXT
)
'''

# 发布记录表：每次发布到某个平台写入一条记录
# status: 0 发布中 1 成功 2 失败
CREATE_PUBLISH_LOG_SQL = '''
CREATE TABLE IF NOT EXISTS publish_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    userName TEXT NOT NULL,
    type INTEGER NOT NULL,
    title TEXT NOT NULL,
    fileList TEXT NOT NULL,
    accountList TEXT NOT NULL,
    status INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    publishTime DATETIME DEFAULT (datetime('now', 'localtime'))
)
'''


# 平台作品表：一条记录对应某账号在某平台的一个作品，评论挂在作品下
CREATE_PLATFORM_POST_SQL = '''
CREATE TABLE IF NOT EXISTS platform_post (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    accountId INTEGER NOT NULL,
    type INTEGER NOT NULL,
    platformPostId TEXT NOT NULL,
    title TEXT,
    coverUrl TEXT,
    shareUrl TEXT,
    commentCount INTEGER DEFAULT 0,
    publishedAt TEXT,
    lastSyncedAt TEXT
)
'''

# 同一平台内作品 ID 唯一，作为同步时的幂等键
CREATE_PLATFORM_POST_UNIQUE_INDEX_SQL = '''
CREATE UNIQUE INDEX IF NOT EXISTS idx_platform_post_type_post
    ON platform_post (type, platformPostId)
'''

# 评论表：远端字段可被同步覆盖，isHandled / handledAt 只由本地操作写入
CREATE_COMMENT_SQL = '''
CREATE TABLE IF NOT EXISTS comment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    postId INTEGER NOT NULL,
    type INTEGER NOT NULL,
    platformCommentId TEXT NOT NULL,
    authorId TEXT,
    authorName TEXT,
    authorAvatar TEXT,
    content TEXT,
    likeCount INTEGER DEFAULT 0,
    replyCount INTEGER DEFAULT 0,
    ipLabel TEXT,
    platformCreatedAt TEXT,
    fetchedAt TEXT,
    userDigged INTEGER NOT NULL DEFAULT 0,
    isHandled INTEGER NOT NULL DEFAULT 0,
    handledAt TEXT,
    FOREIGN KEY (postId) REFERENCES platform_post (id)
)
'''

CREATE_COMMENT_UNIQUE_INDEX_SQL = '''
CREATE UNIQUE INDEX IF NOT EXISTS idx_comment_type_platform_id
    ON comment (type, platformCommentId)
'''

CREATE_COMMENT_POST_INDEX_SQL = '''
CREATE INDEX IF NOT EXISTS idx_comment_post_id ON comment (postId)
'''

CREATE_COMMENT_HANDLED_INDEX_SQL = '''
CREATE INDEX IF NOT EXISTS idx_comment_handled ON comment (isHandled)
'''


# 作品库：一次发布动作（同一批标题发往多个平台）只保留一条记录。
# 每个平台一列链接，点击可直接进入该平台的作品/评论页；小红书只保留链接位。
CREATE_PUBLISHED_WORK_SQL = '''
CREATE TABLE IF NOT EXISTS published_work (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batchId TEXT NOT NULL,
    title TEXT NOT NULL,
    accountName TEXT,
    wechatUrl TEXT,
    douyinUrl TEXT,
    kuaishouUrl TEXT,
    xhsUrl TEXT,
    publishedAt DATETIME DEFAULT (datetime('now', 'localtime')),
    updatedAt TEXT
)
'''

# 同一批次只写一条；批次号由前端一次发布动作生成
CREATE_PUBLISHED_WORK_BATCH_INDEX_SQL = '''
CREATE UNIQUE INDEX IF NOT EXISTS idx_published_work_batch
    ON published_work (batchId)
'''

CREATE_PUBLISHED_WORK_TITLE_INDEX_SQL = '''
CREATE INDEX IF NOT EXISTS idx_published_work_title ON published_work (title)
'''

CREATE_PUBLISHED_WORK_TIME_INDEX_SQL = '''
CREATE INDEX IF NOT EXISTS idx_published_work_published_at
    ON published_work (publishedAt)
'''


def ensure_comment_tables(cursor):
    """创建评论相关表与索引（幂等），建库脚本与后端启动时都会调用。"""
    cursor.execute(CREATE_PLATFORM_POST_SQL)
    cursor.execute(CREATE_PLATFORM_POST_UNIQUE_INDEX_SQL)
    cursor.execute(CREATE_COMMENT_SQL)
    cursor.execute(CREATE_COMMENT_UNIQUE_INDEX_SQL)
    cursor.execute(CREATE_COMMENT_POST_INDEX_SQL)
    cursor.execute(CREATE_COMMENT_HANDLED_INDEX_SQL)
    ensure_comment_columns(cursor)


def ensure_comment_columns(cursor):
    """为旧库补上新增字段（幂等）。"""
    cursor.execute("PRAGMA table_info(comment)")
    columns = [row[1] for row in cursor.fetchall()]
    if columns and "userDigged" not in columns:
        cursor.execute("ALTER TABLE comment ADD COLUMN userDigged INTEGER NOT NULL DEFAULT 0")
        print("✅ comment 已添加 userDigged 字段")


def ensure_published_work_table(cursor):
    """创建作品库表与索引（幂等），建库脚本与后端启动时都会调用。"""
    cursor.execute(CREATE_PUBLISHED_WORK_SQL)
    cursor.execute(CREATE_PUBLISHED_WORK_BATCH_INDEX_SQL)
    cursor.execute(CREATE_PUBLISHED_WORK_TITLE_INDEX_SQL)
    cursor.execute(CREATE_PUBLISHED_WORK_TIME_INDEX_SQL)


def table_exists(cursor, table_name):
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    )
    return cursor.fetchone() is not None


def backfill_user_names(cursor):
    """把已存在的账号名称回填到 user_name，避免升级后外键校验失败。"""
    cursor.execute("SELECT DISTINCT userName FROM user_info")
    for (user_name,) in cursor.fetchall():
        cursor.execute("INSERT OR IGNORE INTO user_name (userName) VALUES (?)", (user_name,))


def has_user_info_foreign_key(cursor):
    cursor.execute("PRAGMA foreign_key_list(user_info)")
    return any(row[2] == "user_name" for row in cursor.fetchall())


def ensure_user_info(cursor):
    if not table_exists(cursor, "user_info"):
        cursor.execute(CREATE_USER_INFO_SQL)
        return
    # 已存在旧表：先回填名称，再按需补上外键
    backfill_user_names(cursor)
    if not has_user_info_foreign_key(cursor):
        rebuild_user_info(cursor)
        print("✅ user_info 已升级并添加 user_name 外键")


def ensure_user_info_unique_index(cursor):
    """为 (userName, type) 建唯一索引；历史重复数据会导致建索引失败。"""
    try:
        cursor.execute(CREATE_USER_INFO_UNIQUE_INDEX_SQL)
    except sqlite3.IntegrityError:
        print("⚠️ 存在同一名称同一平台的重复账号，未能创建唯一索引，请先清理重复数据")


def ensure_last_checked_column(cursor):
    """为旧库补上 lastCheckedAt 字段（幂等）。"""
    cursor.execute("PRAGMA table_info(user_info)")
    columns = [row[1] for row in cursor.fetchall()]
    if columns and "lastCheckedAt" not in columns:
        cursor.execute("ALTER TABLE user_info ADD COLUMN lastCheckedAt TEXT")
        print("✅ user_info 已添加 lastCheckedAt 字段")


def rebuild_user_info(cursor):
    """重建 user_info 并保留原有数据，为其添加指向 user_name 的外键。"""
    cursor.execute("DROP TABLE IF EXISTS user_info_new")
    cursor.execute(CREATE_USER_INFO_NEW_SQL)
    columns = "id, type, filePath, userName, status"
    if _has_last_checked_column(cursor):
        columns += ", lastCheckedAt"
    cursor.execute(f'''
        INSERT INTO user_info_new ({columns})
        SELECT {columns} FROM user_info
    ''')
    cursor.execute("DROP TABLE user_info")
    cursor.execute("ALTER TABLE user_info_new RENAME TO user_info")


def _has_last_checked_column(cursor):
    cursor.execute("PRAGMA table_info(user_info)")
    return "lastCheckedAt" in [row[1] for row in cursor.fetchall()]


def main():
    conn = sqlite3.connect(db_file)
    cursor = conn.cursor()

    cursor.execute(CREATE_USER_NAME_SQL)
    ensure_user_info(cursor)
    ensure_user_info_unique_index(cursor)
    ensure_last_checked_column(cursor)
    cursor.execute(CREATE_FILE_RECORDS_SQL)
    cursor.execute(CREATE_PUBLISH_LOG_SQL)
    ensure_comment_tables(cursor)
    ensure_published_work_table(cursor)

    conn.commit()
    conn.close()
    print("✅ 表创建成功")


if __name__ == "__main__":
    main()
