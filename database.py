# -*- coding: utf-8 -*-
"""SQLite 数据库模块：管理视频、标签、收藏、合集与设置。"""
import os
import sqlite3
import threading
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT UNIQUE NOT NULL,
    filename TEXT NOT NULL,
    extension TEXT,
    size INTEGER DEFAULT 0,
    duration REAL DEFAULT 0,
    width INTEGER DEFAULT 0,
    height INTEGER DEFAULT 0,
    modified TEXT,
    scanned_at TEXT,
    thumbnail_path TEXT,
    is_favorite INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    color TEXT DEFAULT '#6ea8fe'
);
CREATE TABLE IF NOT EXISTS video_tags (
    video_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,
    PRIMARY KEY (video_id, tag_id),
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS collection_items (
    collection_id INTEGER NOT NULL,
    video_id INTEGER NOT NULL,
    added_at TEXT,
    PRIMARY KEY (collection_id, video_id),
    FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE,
    FOREIGN KEY (video_id) REFERENCES videos(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE INDEX IF NOT EXISTS idx_videos_filename ON videos(filename);
CREATE INDEX IF NOT EXISTS idx_videos_favorite ON videos(is_favorite);
"""


def _row_to_dict(row):
    return {k: row[k] for k in row.keys()} if row else None


class Database:
    def __init__(self, db_path):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self._lock = threading.Lock()

    def _execute(self, sql, params=()):
        with self._lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur

    # ---------------- 视频 ----------------
    def upsert_video(self, path, filename, extension, size, duration,
                     width, height, modified, thumbnail_path=None):
        with self._lock:
            existing = self.conn.execute(
                "SELECT id, thumbnail_path FROM videos WHERE path=?", (path,)
            ).fetchone()
            now = datetime.now().isoformat(timespec="seconds")
            if existing:
                keep_thumb = thumbnail_path or existing["thumbnail_path"]
                self.conn.execute(
                    """UPDATE videos SET filename=?, extension=?, size=?, duration=?,
                       width=?, height=?, modified=?, scanned_at=?, thumbnail_path=?
                       WHERE path=?""",
                    (filename, extension, size, duration, width, height,
                     modified, now, keep_thumb, path))
                self.conn.commit()
                return existing["id"]
            cur = self.conn.execute(
                """INSERT INTO videos (path, filename, extension, size, duration,
                   width, height, modified, scanned_at, thumbnail_path, is_favorite)
                   VALUES (?,?,?,?,?,?,?,?,?,?,0)""",
                (path, filename, extension, size, duration, width, height,
                 modified, now, thumbnail_path))
            self.conn.commit()
            return cur.lastrowid

    def set_thumbnail(self, video_id, thumb_path):
        self._execute(
            "UPDATE videos SET thumbnail_path=? WHERE id=?",
            (thumb_path, video_id))

    def get_video(self, video_id):
        row = self.conn.execute(
            "SELECT * FROM videos WHERE id=?", (video_id,)).fetchone()
        return _row_to_dict(row)

    def get_video_by_path(self, path):
        row = self.conn.execute(
            "SELECT * FROM videos WHERE path=?", (path,)).fetchone()
        return _row_to_dict(row)

    def get_all_paths(self):
        rows = self.conn.execute("SELECT path FROM videos").fetchall()
        return [r["path"] for r in rows]

    def remove_missing(self, existing_paths):
        """删除数据库中文件已不存在的记录，返回被删除的视频 id 列表。"""
        existing_set = set(existing_paths)
        all_rows = self.conn.execute(
            "SELECT id, path, thumbnail_path FROM videos").fetchall()
        deleted = []
        with self._lock:
            for r in all_rows:
                if r["path"] not in existing_set:
                    self.conn.execute("DELETE FROM videos WHERE id=?", (r["id"],))
                    deleted.append((r["id"], r["thumbnail_path"]))
            self.conn.commit()
        return deleted

    def toggle_favorite(self, video_id):
        with self._lock:
            self.conn.execute(
                "UPDATE videos SET is_favorite = 1 - is_favorite WHERE id=?",
                (video_id,))
            self.conn.commit()
            row = self.conn.execute(
                "SELECT is_favorite FROM videos WHERE id=?", (video_id,)).fetchone()
            return bool(row["is_favorite"]) if row else False

    def set_favorite(self, video_id, value):
        self._execute(
            "UPDATE videos SET is_favorite=? WHERE id=?",
            (1 if value else 0, video_id))

    def delete_video(self, video_id):
        self._execute("DELETE FROM videos WHERE id=?", (video_id,))

    def update_video_path(self, video_id, new_path, filename):
        self._execute(
            "UPDATE videos SET path=?, filename=? WHERE id=?",
            (new_path, filename, video_id))

    # ---------------- 查询（搜索/筛选/排序）----------------
    def query_videos(self, search="", favorite_only=False, tag_id=None,
                     collection_id=None, sort="name", order="asc"):
        joins = []
        where = []
        params = []
        if tag_id is not None:
            joins.append("JOIN video_tags vt ON vt.video_id = v.id")
            where.append("vt.tag_id = ?")
            params.append(tag_id)
        if collection_id is not None:
            joins.append("JOIN collection_items ci ON ci.video_id = v.id")
            where.append("ci.collection_id = ?")
            params.append(collection_id)
        sql = "SELECT DISTINCT v.* FROM videos v"
        if joins:
            sql += " " + " ".join(joins)
        if search:
            where.append("(v.filename LIKE ? OR v.path LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])
        if favorite_only:
            where.append("v.is_favorite = 1")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sort_map = {
            "name": "v.filename", "size": "v.size", "duration": "v.duration",
            "modified": "v.modified", "scanned": "v.scanned_at",
        }
        sql += " ORDER BY " + sort_map.get(sort, "v.filename")
        sql += " ASC" if order == "asc" else " DESC"
        rows = self.conn.execute(sql, params).fetchall()
        return [_row_to_dict(r) for r in rows]

    def count_videos(self):
        return self.conn.execute("SELECT COUNT(*) c FROM videos").fetchone()["c"]

    # ---------------- 标签 ----------------
    def add_tag(self, name, color="#6ea8fe"):
        try:
            with self._lock:
                cur = self.conn.execute(
                    "INSERT INTO tags (name, color) VALUES (?,?)",
                    (name, color))
                self.conn.commit()
                return cur.lastrowid
        except sqlite3.IntegrityError:
            row = self.conn.execute(
                "SELECT id FROM tags WHERE name=?", (name,)).fetchone()
            return row["id"] if row else None

    def get_tags(self):
        rows = self.conn.execute(
            """SELECT t.*, COUNT(vt.video_id) AS count FROM tags t
               LEFT JOIN video_tags vt ON vt.tag_id = t.id
               GROUP BY t.id ORDER BY t.name""").fetchall()
        return [_row_to_dict(r) for r in rows]

    def rename_tag(self, tag_id, new_name):
        self._execute("UPDATE tags SET name=? WHERE id=?", (new_name, tag_id))

    def set_tag_color(self, tag_id, color):
        self._execute("UPDATE tags SET color=? WHERE id=?", (color, tag_id))

    def delete_tag(self, tag_id):
        self._execute("DELETE FROM tags WHERE id=?", (tag_id,))

    def add_tag_to_video(self, video_id, tag_id):
        try:
            self._execute(
                "INSERT OR IGNORE INTO video_tags (video_id, tag_id) VALUES (?,?)",
                (video_id, tag_id))
        except sqlite3.IntegrityError:
            pass

    def remove_tag_from_video(self, video_id, tag_id):
        self._execute(
            "DELETE FROM video_tags WHERE video_id=? AND tag_id=?",
            (video_id, tag_id))

    def get_video_tags(self, video_id):
        rows = self.conn.execute(
            """SELECT t.* FROM tags t JOIN video_tags vt ON vt.tag_id=t.id
               WHERE vt.video_id=? ORDER BY t.name""", (video_id,)).fetchall()
        return [_row_to_dict(r) for r in rows]

    # ---------------- 合集 ----------------
    def add_collection(self, name):
        try:
            now = datetime.now().isoformat(timespec="seconds")
            with self._lock:
                cur = self.conn.execute(
                    "INSERT INTO collections (name, created_at) VALUES (?,?)",
                    (name, now))
                self.conn.commit()
                return cur.lastrowid
        except sqlite3.IntegrityError:
            row = self.conn.execute(
                "SELECT id FROM collections WHERE name=?", (name,)).fetchone()
            return row["id"] if row else None

    def get_collections(self):
        rows = self.conn.execute(
            """SELECT c.*, COUNT(ci.video_id) AS count FROM collections c
               LEFT JOIN collection_items ci ON ci.collection_id = c.id
               GROUP BY c.id ORDER BY c.name""").fetchall()
        return [_row_to_dict(r) for r in rows]

    def rename_collection(self, collection_id, new_name):
        self._execute(
            "UPDATE collections SET name=? WHERE id=?", (new_name, collection_id))

    def delete_collection(self, collection_id):
        self._execute("DELETE FROM collections WHERE id=?", (collection_id,))

    def add_to_collection(self, collection_id, video_id):
        now = datetime.now().isoformat(timespec="seconds")
        self._execute(
            "INSERT OR IGNORE INTO collection_items (collection_id, video_id, added_at) VALUES (?,?,?)",
            (collection_id, video_id, now))

    def remove_from_collection(self, collection_id, video_id):
        self._execute(
            "DELETE FROM collection_items WHERE collection_id=? AND video_id=?",
            (collection_id, video_id))

    def get_video_collections(self, video_id):
        rows = self.conn.execute(
            """SELECT c.* FROM collections c
               JOIN collection_items ci ON ci.collection_id=c.id
               WHERE ci.video_id=? ORDER BY c.name""", (video_id,)).fetchall()
        return [_row_to_dict(r) for r in rows]

    # ---------------- 设置 ----------------
    def get_setting(self, key, default=None):
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        self._execute(
            "INSERT INTO settings (key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)))

    def close(self):
        self.conn.close()
