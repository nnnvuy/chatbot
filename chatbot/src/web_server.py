"""
Web 服务 —— 用户端聊天 + 管理端后台

提供 REST API + SSE 流式推送，以及前端页面。
启动方式: python -m src.web_server
"""

import json
import time
import os
import threading
import logging
from datetime import datetime
from pathlib import Path

from flask import Flask, request, jsonify, render_template, Response, stream_with_context
from flask_cors import CORS

from src.distiller import load_profile, DistillationProfile
from src.chat_client import ChatClient
from src.memory_store import MemoryStore
from src.prompt_builder import _load_style_settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ========== Flask 初始化 ==========
BASE_DIR = Path(__file__).resolve().parent.parent
app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "web" / "templates"),
    static_folder=str(BASE_DIR / "web" / "static"),
)
CORS(app)

# ========== 全局状态 ==========
chat_client: ChatClient = None
memory_store: MemoryStore = None
profile: DistillationProfile = None
conversation_history: list = []  # 当前会话的对话记录
initiation_thread: threading.Thread = None
initiation_running = False

# 配置路径
CONFIG_PATH = str(BASE_DIR / "config.yaml")
DISTILL_PATH = str(BASE_DIR / "data" / "processed" / "distillation.json")
STYLE_PATH = str(BASE_DIR / "data" / "style_settings.json")
MEMORY_DB = str(BASE_DIR / "data" / "memory.db")

A_NAME = "A"
B_NAME = "B"


def init_services():
    """初始化所有服务"""
    global chat_client, memory_store, profile

    if not Path(CONFIG_PATH).exists():
        raise FileNotFoundError(f"配置文件不存在: {CONFIG_PATH}")
    if not Path(DISTILL_PATH).exists():
        raise FileNotFoundError(f"蒸馏画像不存在: {DISTILL_PATH}，请先运行 python -m src.main distill")

    chat_client = ChatClient(CONFIG_PATH)
    memory_store = MemoryStore(MEMORY_DB)
    profile = load_profile(DISTILL_PATH)

    logger.info(f"[WebServer] 初始化完成，模型: {chat_client.model}")


def _build_recent_messages() -> list:
    """将对话历史转为消息格式"""
    global conversation_history
    result = []
    for entry in conversation_history[-50:]:
        result.append({
            "sender": entry["sender"],
            "content": entry["content"],
            "timestamp": entry.get("timestamp", "")
        })
    return result


def _add_message(sender: str, content: str):
    """添加消息到对话历史"""
    global conversation_history
    ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    conversation_history.append({
        "sender": sender,
        "content": content,
        "timestamp": ts,
    })
    # 持久化到数据库
    if memory_store:
        memory_store.add_conversation(sender, content)
    # 限制长度
    if len(conversation_history) > 200:
        conversation_history = conversation_history[-200:]


# ====================================================================
# 用户端 API
# ====================================================================

@app.route("/")
def user_page():
    """用户聊天页面"""
    return render_template("user.html")


@app.route("/api/chat/send", methods=["POST"])
def api_chat_send():
    """发送消息，获取 AI 回复（非流式）"""
    data = request.get_json()
    b_message = data.get("message", "").strip()
    if not b_message:
        return jsonify({"error": "消息不能为空"}), 400

    # 添加用户消息
    _add_message("B", b_message)

    # 生成 AI 回复
    recent = _build_recent_messages()
    try:
        reply = chat_client.generate_reply(
            profile=profile,
            recent_messages=recent,
            current_message=b_message,
            a_name=A_NAME,
            b_name=B_NAME,
            style_path=STYLE_PATH,
            memory_db=MEMORY_DB,
        )
        _add_message("A", reply)
        return jsonify({"reply": reply, "timestamp": datetime.now().strftime("%H:%M:%S")})
    except Exception as e:
        logger.error(f"生成回复失败: {e}")
        return jsonify({"error": f"AI 回复失败: {str(e)}"}), 500


@app.route("/api/chat/stream")
def api_chat_stream():
    """SSE 流式聊天"""
    b_message = request.args.get("message", "").strip()
    if not b_message:
        return Response("data: {\"error\":\"消息不能为空\"}\n\n", mimetype="text/event-stream")

    _add_message("B", b_message)
    recent = _build_recent_messages()

    def generate():
        full_reply = ""
        try:
            from src.prompt_builder import build_reply_prompt
            messages = build_reply_prompt(
                profile=profile,
                recent_messages=recent,
                current_message=b_message,
                a_name=A_NAME,
                b_name=B_NAME,
                style_path=STYLE_PATH,
                memory_db=MEMORY_DB,
            )
            for chunk in chat_client.chat(messages, stream=True):
                full_reply += chunk
                yield f"data: {json.dumps({'chunk': chunk, 'done': False})}\n\n"
            _add_message("A", full_reply)
            yield f"data: {json.dumps({'chunk': '', 'done': True, 'full': full_reply})}\n\n"
        except Exception as e:
            logger.error(f"流式生成失败: {e}")
            yield f"data: {json.dumps({'error': str(e), 'done': True})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        }
    )


@app.route("/api/chat/history", methods=["GET"])
def api_chat_history():
    """获取对话历史"""
    return jsonify({"messages": conversation_history})


@app.route("/api/chat/initiate", methods=["POST"])
def api_chat_initiate():
    """手动触发 AI 主动发起"""
    recent = _build_recent_messages()
    now = datetime.now()
    hour = now.hour
    if 5 <= hour < 12:
        period = "早晨"
    elif 12 <= hour < 14:
        period = "中午"
    elif 14 <= hour < 18:
        period = "下午"
    elif 18 <= hour < 23:
        period = "晚上"
    else:
        period = "深夜"
    current_time = f"{period}（{hour}:{now.minute:02d}）"

    if recent:
        last_entry = conversation_history[-1]
        hours_since = (time.time() - time.mktime(time.strptime(
            last_entry.get("timestamp", now.strftime("%Y-%m-%dT%H:%M:%S"))[:19],
            "%Y-%m-%dT%H:%M:%S"))) / 3600
    else:
        hours_since = 3.0

    try:
        topic = chat_client.generate_initiation(
            profile=profile,
            recent_messages=recent,
            current_time=current_time,
            hours_since_last=hours_since,
            a_name=A_NAME,
            b_name=B_NAME,
        )
        _add_message("A", topic)
        return jsonify({"topic": topic, "timestamp": now.strftime("%H:%M:%S")})
    except Exception as e:
        logger.error(f"主动发起失败: {e}")
        return jsonify({"error": f"生成失败: {str(e)}"}), 500


@app.route("/api/chat/clear", methods=["POST"])
def api_chat_clear():
    """清空对话"""
    global conversation_history
    conversation_history = []
    return jsonify({"status": "ok", "message": "对话已清空"})


# ====================================================================
# 管理端页面
# ====================================================================

@app.route("/admin")
def admin_page():
    """管理端后台页面"""
    return render_template("admin.html")


# ====================================================================
# 管理端 API
# ====================================================================

@app.route("/admin/api/dashboard", methods=["GET"])
def admin_dashboard():
    """Dashboard 统计数据"""
    stats = memory_store.get_stats() if memory_store else {}
    conv_count = len(conversation_history)
    mem_count = len(memory_store.get_all_memories()) if memory_store else 0
    return jsonify({
        "conversations_total": conv_count,
        "memories_total": mem_count,
        "model": chat_client.model if chat_client else "N/A",
        "api_status": "connected" if chat_client else "disconnected",
        "profile": {
            "a_name": A_NAME,
            "b_name": B_NAME,
        }
    })


@app.route("/admin/api/style", methods=["GET"])
def admin_get_style():
    """获取风格设置"""
    style = _load_style_settings(STYLE_PATH)
    return jsonify(style)


@app.route("/admin/api/style", methods=["PUT"])
def admin_update_style():
    """更新风格设置"""
    data = request.get_json()
    allowed_keys = [
        "reply_length", "emoji_usage", "formality",
        "warmth_level", "humor_level", "initiative_level",
        "custom_instructions",
    ]
    updated = {k: v for k, v in data.items() if k in allowed_keys}

    try:
        current = _load_style_settings(STYLE_PATH)
        current.update(updated)
        Path(STYLE_PATH).parent.mkdir(parents=True, exist_ok=True)
        with open(STYLE_PATH, "w", encoding="utf-8") as f:
            json.dump(current, f, ensure_ascii=False, indent=2)
        return jsonify({"status": "ok", "style": current})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/admin/api/memories", methods=["GET"])
def admin_get_memories():
    """获取所有记忆"""
    memories = memory_store.get_all_memories() if memory_store else []
    return jsonify({"memories": memories})


@app.route("/admin/api/memories", methods=["POST"])
def admin_add_memory():
    """添加记忆"""
    data = request.get_json()
    content = data.get("content", "").strip()
    category = data.get("category", "general")
    if not content:
        return jsonify({"error": "内容不能为空"}), 400
    mid = memory_store.add_memory(content, category)
    return jsonify({"status": "ok", "id": mid})


@app.route("/admin/api/memories/<int:memory_id>", methods=["PUT"])
def admin_update_memory(memory_id):
    """更新记忆"""
    data = request.get_json()
    content = data.get("content", "").strip()
    category = data.get("category", "general")
    if not content:
        return jsonify({"error": "内容不能为空"}), 400
    memory_store.update_memory(memory_id, content, category)
    return jsonify({"status": "ok"})


@app.route("/admin/api/memories/<int:memory_id>", methods=["DELETE"])
def admin_delete_memory(memory_id):
    """删除记忆"""
    memory_store.delete_memory(memory_id)
    return jsonify({"status": "ok"})


@app.route("/admin/api/profile", methods=["GET"])
def admin_get_profile():
    """获取蒸馏画像概览"""
    if not profile:
        return jsonify({"error": "画像未加载"}), 500
    return jsonify({
        "a_personality": profile.a_personality[:200] + ("..." if len(profile.a_personality) > 200 else ""),
        "a_communication_style": profile.a_communication_style,
        "a_emotional_expression": profile.a_emotional_expression,
        "relationship_dynamics": profile.relationship_dynamics[:200] + ("..." if len(profile.relationship_dynamics) > 200 else ""),
        "intimacy_level": profile.intimacy_level,
        "conflict_patterns": profile.conflict_patterns,
        "b_happiness_triggers": profile.b_happiness_triggers,
        "b_preferences": profile.b_preferences,
        "initiation_patterns": profile.initiation_patterns,
        "typical_opening_topics": profile.typical_opening_topics,
    })


@app.route("/admin/api/config", methods=["GET"])
def admin_get_config():
    """获取当前配置（隐藏 API Key）"""
    import yaml
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    # 隐藏 API Key
    if "deepseek" in config:
        key = config["deepseek"].get("api_key", "")
        if key:
            config["deepseek"]["api_key"] = key[:8] + "****" + key[-4:]
    return jsonify(config)


@app.route("/admin/api/config", methods=["PUT"])
def admin_update_config():
    """更新配置"""
    import yaml
    data = request.get_json()

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        # 更新 DeepSeek 配置
        if "deepseek" in data:
            config["deepseek"].update(data["deepseek"])
        # 更新微信配置
        if "wechat" in data:
            config["wechat"].update(data["wechat"])

        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            yaml.dump(config, f, allow_unicode=True, default_flow_style=False)
        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ====================================================================
# 启动入口
# ====================================================================

def main():
    import argparse
    parser = argparse.ArgumentParser(description="情侣AI数字分身 Web 服务")
    parser.add_argument("--port", type=int, default=5000, help="服务端口")
    parser.add_argument("--host", default="127.0.0.1", help="绑定地址")
    parser.add_argument("--debug", action="store_true", help="调试模式")
    parser.add_argument("--config", default=CONFIG_PATH, help="配置文件路径")
    parser.add_argument("--distillation", default=DISTILL_PATH, help="蒸馏画像路径")
    args = parser.parse_args()

    global CONFIG_PATH, DISTILL_PATH, A_NAME, B_NAME
    CONFIG_PATH = args.config
    DISTILL_PATH = args.distillation

    # 从画像中读取名称
    try:
        tmp_profile = load_profile(DISTILL_PATH)
        # 从画像内容提取名称
        personality = tmp_profile.a_personality
        if "你叫" in personality:
            import re
            match = re.search(r'你叫(.{1,6})[,，]', personality)
            if match:
                A_NAME = match.group(1).strip()
        # 从开场话题提取 B 名称
        for topic in tmp_profile.typical_opening_topics:
            import re
            # 匹配 "想你了XXX" "XXX你在干嘛呢" 等
            match = re.search(r'想你了(.+?)$', topic)
            if match:
                B_NAME = match.group(1).strip()
                break
            match = re.search(r'^(.{1,4})你在', topic)
            if match:
                B_NAME = match.group(1).strip()
                break
    except:
        pass

    print(f"\n{'='*60}")
    print(f"  情侣AI数字分身 - Web 服务")
    print(f"  A（自己）: {A_NAME}    B（伴侣）: {B_NAME}")
    print(f"{'='*60}")

    init_services()

    print(f"\n  🌐 用户端: http://{args.host}:{args.port}/")
    print(f"  ⚙️  管理端: http://{args.host}:{args.port}/admin")
    print(f"\n  按 Ctrl+C 停止服务\n")

    # 不使用 Flask reloader（会导致双进程初始化）
    app.run(
        host=args.host,
        port=args.port,
        debug=False,
        use_reloader=False,
    )


if __name__ == "__main__":
    main()
