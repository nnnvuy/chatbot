"""
记忆存储模块 - 持久化对话记忆

功能：
1. 重要记忆（用户手动添加的关键事件/偏好）
2. 对话历史持久化（跨重启保留）
3. 记忆检索
"""

import sqlite3
import time
import json
from pathlib import Path
from typing import Optional


class MemoryStore:
    """持久化记忆存储"""

    def __init__(self, db_path: str = "data/memory.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        """初始化数据库表"""
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sender TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp REAL NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS important_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    category TEXT DEFAULT 'general',
                    created_at REAL NOT NULL,
                    last_referenced REAL
                )
            """)
            conn.commit()

    # ========== 对话历史 ==========

    def add_conversation(self, sender: str, content: str):
        """添加一条对话记录"""
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                "INSERT INTO conversations (sender, content, timestamp) VALUES (?, ?, ?)",
                (sender, content, time.time())
            )
            conn.commit()

    def get_recent_conversations(self, limit: int = 50) -> list:
        """获取最近对话"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.execute(
                "SELECT sender, content, timestamp FROM conversations ORDER BY timestamp DESC LIMIT ?",
                (limit,)
            )
            rows = cursor.fetchall()
            # 转为正序
            rows.reverse()
            return [
                {"sender": r[0], "content": r[1], "timestamp": r[2]}
                for r in rows
            ]

    def get_conversation_count(self) -> int:
        """对话总数"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM conversations")
            return cursor.fetchone()[0]

    def clear_conversations(self):
        """清空对话历史"""
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("DELETE FROM conversations")
            conn.commit()

    # ========== 重要记忆 ==========

    def add_memory(self, content: str, category: str = "general") -> int:
        """
        添加一条重要记忆
        返回新记忆的ID
        """
        now = time.time()
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.execute(
                "INSERT INTO important_memories (content, category, created_at, last_referenced) VALUES (?, ?, ?, ?)",
                (content, category, now, now)
            )
            conn.commit()
            return cursor.lastrowid

    def get_all_memories(self) -> list:
        """获取所有重要记忆"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.execute(
                "SELECT id, content, category, created_at, last_referenced FROM important_memories ORDER BY created_at DESC"
            )
            return [
                {
                    "id": r[0],
                    "content": r[1],
                    "category": r[2],
                    "created_at": r[3],
                    "last_referenced": r[4],
                    "created_str": time.strftime("%m/%d %H:%M", time.localtime(r[3]))
                }
                for r in cursor.fetchall()
            ]

    def delete_memory(self, memory_id: int):
        """删除一条记忆"""
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute("DELETE FROM important_memories WHERE id = ?", (memory_id,))
            conn.commit()

    def update_memory(self, memory_id: int, content: str, category: str = "general"):
        """更新一条记忆"""
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                "UPDATE important_memories SET content = ?, category = ? WHERE id = ?",
                (content, category, memory_id)
            )
            conn.commit()

    def search_memories(self, query: str) -> list:
        """搜索记忆（模糊匹配）"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.execute(
                "SELECT id, content, category, created_at FROM important_memories WHERE content LIKE ? ORDER BY created_at DESC",
                (f"%{query}%",)
            )
            return [
                {"id": r[0], "content": r[1], "category": r[2], "created_at": r[3]}
                for r in cursor.fetchall()
            ]

    def get_memory_count(self) -> int:
        """记忆总数"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM important_memories")
            return cursor.fetchone()[0]

    def touch_memory(self, memory_id: int):
        """更新记忆的最后引用时间"""
        with sqlite3.connect(str(self.db_path)) as conn:
            conn.execute(
                "UPDATE important_memories SET last_referenced = ? WHERE id = ?",
                (time.time(), memory_id)
            )
            conn.commit()

    def get_memories_formatted(self, max_memories: int = 30) -> str:
        """
        获取用于注入 Prompt 的记忆文本
        """
        memories = self.get_all_memories()
        if not memories:
            return "（暂无重要记忆）"

        recent = memories[:max_memories]
        lines = ["## 你应该记住关于B的重要事情"]
        for m in recent:
            lines.append(f"- {m['content']} (分类: {m['category']})")
        return "\n".join(lines)

    # ========== 统计 ==========

    def get_stats(self) -> dict:
        """获取统计信息"""
        conv_count = self.get_conversation_count()
        mem_count = self.get_memory_count()

        with sqlite3.connect(str(self.db_path)) as conn:
            # 各个发送者的消息数
            cursor = conn.execute(
                "SELECT sender, COUNT(*) FROM conversations GROUP BY sender"
            )
            by_sender = {r[0]: r[1] for r in cursor.fetchall()}

            # 各个分类的记忆数
            cursor = conn.execute(
                "SELECT category, COUNT(*) FROM important_memories GROUP BY category"
            )
            by_category = {r[0]: r[1] for r in cursor.fetchall()}

        return {
            "total_conversations": conv_count,
            "total_memories": mem_count,
            "conversations_by_sender": by_sender,
            "memories_by_category": by_category,
        }


if __name__ == "__main__":
    # 测试
    store = MemoryStore("data/test_memory.db")

    # 测试添加记忆
    store.add_memory("B的生日是5月20日", "重要日期")
    store.add_memory("B最喜欢喝奶茶，特别是珍珠奶茶", "喜好")
    store.add_memory("我们第一次约会去了迪士尼", "回忆")
    store.add_memory("B最近在备考研究生，压力比较大", "现状")

    print("所有记忆：")
    for m in store.get_all_memories():
        print(f"  [{m['category']}] {m['content']}")

    print(f"\n记忆格式化文本：\n{store.get_memories_formatted()}")

    print(f"\n统计：{store.get_stats()}")

    # 测试对话存储
    store.add_conversation("A", "在干嘛呢？")
    store.add_conversation("B", "刚下班，好累")
    print(f"\n最近对话：{store.get_recent_conversations(5)}")

    # 清理测试数据
    import os
    os.remove("data/test_memory.db")
    print("\n测试完成!")
