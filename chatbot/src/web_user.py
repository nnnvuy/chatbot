"""
使用端 — 纯聊天界面（无设置/记忆管理）

用法：
    python -m src.web_user -d data/processed/distillation.json -t "B" --port 5001

特点：
    - 只有干净简洁的聊天界面
    - 永远看不到记忆管理、风格设置等内容
    - 自动沿用管理端设置的风格和记忆
"""

import json
import time
import argparse
from pathlib import Path
import os
from flask import Flask, render_template_string, request, jsonify, send_file

from src.distiller import load_profile, DistillationProfile
from src.chat_client import ChatClient
from src.memory_store import MemoryStore

app = Flask(__name__)

# ========== 全局状态 ==========
profile: DistillationProfile = None
client: ChatClient = None
memory_store: MemoryStore = None
a_name = "我"
b_name = "B"
messages_history = []

BASE_DIR = Path(__file__).resolve().parent.parent
STYLE_DIR = BASE_DIR / "data"
STYLE_FILE = STYLE_DIR / "style_settings.json"
CHAT_HISTORY_FILE = STYLE_DIR / "chat_history.json"
STATIC_DIR = STYLE_DIR / "static"

# ========== HTML 模板 ==========
HTML_USER = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no">
<title>聊天</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC',sans-serif;background:#ededed;height:100vh;display:flex;flex-direction:column;max-width:600px;margin:0 auto}

/* 顶部栏 */
.header{background:#ededed;color:#000;padding:12px 16px;display:flex;align-items:center;border-bottom:1px solid #dcdcdc;z-index:10;position:relative}
.header .back-btn{width:24px;height:24px;font-size:20px;display:flex;align-items:center;justify-content:center;cursor:pointer;flex-shrink:0}
.header .name{flex:1;text-align:center;font-size:17px;font-weight:500;color:#000}
.header .more{width:28px;height:28px;font-size:20px;display:flex;align-items:center;justify-content:center;cursor:pointer;flex-shrink:0}

/* 聊天区 */
.chat-area{flex:1;overflow-y:auto;padding:14px 12px;display:flex;flex-direction:column;scroll-behavior:smooth;background:#ededed}
.chat-area::-webkit-scrollbar{width:4px}
.chat-area::-webkit-scrollbar-thumb{background:#ccc;border-radius:4px}

/* 时间分割线 */
.time-divider{text-align:center;padding:8px 0}
.time-divider span{font-size:11px;color:#b2b2b2;background:#d9d9d9;padding:3px 8px;border-radius:4px}

/* 消息行 */
.msg-row{display:flex;align-items:flex-start;margin-bottom:6px;animation:fadeIn 0.25s ease}
@keyframes fadeIn{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}

/* B消息 - 左边（白色气泡） */
.msg-row.b-row{justify-content:flex-start;gap:8px}
.msg-row.b-row .msg-avatar{width:42px;height:42px;border-radius:4px;background:#e0cba8;display:flex;align-items:center;justify-content:center;font-size:22px;flex-shrink:0;overflow:hidden}
.msg-row.b-row .msg-avatar img{width:100%;height:100%;object-fit:cover}
.msg-row.b-row .bubble-wrap{max-width:calc(100% - 56px);display:flex;flex-direction:column;align-items:flex-start}
.msg-row.b-row .bubble{background:#fff;padding:10px 13px;border-radius:4px 14px 14px 14px;font-size:15px;line-height:1.5;color:#000;word-break:break-word;box-shadow:0 1px 1px rgba(0,0,0,0.06)}

/* A消息 - 右边（绿色气泡） */
.msg-row.a-row{justify-content:flex-end;gap:8px}
.msg-row.a-row .msg-avatar{width:42px;height:42px;border-radius:4px;background:#95ec69;display:flex;align-items:center;justify-content:center;font-size:22px;flex-shrink:0;overflow:hidden}
.msg-row.a-row .msg-avatar img{width:100%;height:100%;object-fit:cover}
.msg-row.a-row .bubble-wrap{max-width:calc(100% - 56px);display:flex;flex-direction:column;align-items:flex-end}
.msg-row.a-row .bubble{background:#95ec69;padding:10px 13px;border-radius:14px 4px 14px 14px;font-size:15px;line-height:1.5;color:#000;word-break:break-word;box-shadow:0 1px 1px rgba(0,0,0,0.04)}

/* 图片消息 */
.msg-img{max-width:200px;max-height:240px;border-radius:6px;display:block;margin-top:4px}
.msg-video{max-width:220px;border-radius:6px;display:block;margin-top:4px}

/* 加载动画 */
.loading-bubble{background:#fff;padding:12px 18px;border-radius:4px 14px 14px 14px;box-shadow:0 1px 1px rgba(0,0,0,0.06)}
.typing{display:flex;gap:5px;align-items:center}
.typing span{width:7px;height:7px;background:#999;border-radius:50%;animation:bounce 1.4s infinite ease-in-out}
.typing span:nth-child(2){animation-delay:0.2s}
.typing span:nth-child(3){animation-delay:0.4s}
@keyframes bounce{0%,80%,100%{transform:scale(0.6)}40%{transform:scale(1)}}

/* 输入区 - 微信风格 */
.input-area{background:#f7f7f7;padding:8px 12px;display:flex;gap:8px;align-items:center;border-top:1px solid #e0e0e0}
.input-area .tool-btn{width:36px;height:36px;border:none;background:none;font-size:24px;cursor:pointer;display:flex;align-items:center;justify-content:center;color:#666;flex-shrink:0}
.input-area input{flex:1;padding:8px 14px;border:1px solid #ccc;border-radius:4px;font-size:15px;outline:none;transition:border-color 0.2s;background:#fff}
.input-area input:focus{border-color:#07c160}
.input-area button{width:36px;height:36px;border-radius:4px;border:none;background:#07c160;color:#fff;font-size:16px;cursor:pointer;transition:all 0.2s;flex-shrink:0;display:flex;align-items:center;justify-content:center}
.input-area button:hover{background:#06ad56}
.input-area button:disabled{background:#ccc;cursor:not-allowed}
.input-area button svg{width:20px;height:20px}

/* 空状态提示 */
.empty-hint{display:flex;flex-direction:column;align-items:center;justify-content:center;flex:1;color:#bbb;gap:12px}
.empty-hint .icon{font-size:48px;opacity:0.4}
.empty-hint .text{font-size:14px}
</style>
</head>
<body>

<div class="header">
    <div class="back-btn">‹</div>
    <div class="name">{{ a_name }}</div>
    <div class="more">•••</div>
</div>

<div class="chat-area" id="chatArea">
    <div class="empty-hint" id="emptyHint">
        <div class="icon">💬</div>
        <div class="text">开始和 {{ b_name }} 聊天吧~</div>
    </div>
</div>

<div class="input-area">
    <button class="tool-btn" title="语音">🎤</button>
    <input type="text" id="msgInput" placeholder="" onkeydown="if(event.key==='Enter')sendMessage()" autocomplete="off">
    <button id="sendBtn" onclick="sendMessage()" title="发送">
        <svg viewBox="0 0 24 24" fill="currentColor"><path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/></svg>
    </button>
    <button class="tool-btn" title="更多">+</button>
</div>

<script>
const chatArea = document.getElementById('chatArea');
const msgInput = document.getElementById('msgInput');
const sendBtn = document.getElementById('sendBtn');
const emptyHint = document.getElementById('emptyHint');
const bName = "{{ b_name }}";
const aName = "{{ a_name }}";

function hideEmptyHint() {
    if (emptyHint) emptyHint.style.display = 'none';
}

function addTimeDivider(text) {
    const div = document.createElement('div');
    div.className = 'time-divider';
    div.innerHTML = '<span>' + text + '</span>';
    chatArea.appendChild(div);
}

function addMessage(sender, content, isA) {
    hideEmptyHint();
    const row = document.createElement('div');
    row.className = 'msg-row ' + (isA ? 'a-row' : 'b-row');

    const avatar = document.createElement('div');
    avatar.className = 'msg-avatar';
    const avatarImg = document.createElement('img');
    avatarImg.src = isA ? '/assets/b_avatar.jpg' : '/assets/a_avatar.jpg';
    avatarImg.alt = isA ? aName : bName;
    avatar.appendChild(avatarImg);

    const bubbleWrap = document.createElement('div');
    bubbleWrap.className = 'bubble-wrap';

    const bubble = document.createElement('div');
    bubble.className = 'bubble';
    bubble.innerHTML = content;

    if (isA) {
        row.appendChild(bubbleWrap);
        row.appendChild(avatar);
        bubbleWrap.appendChild(bubble);
    } else {
        row.appendChild(avatar);
        row.appendChild(bubbleWrap);
        bubbleWrap.appendChild(bubble);
    }

    chatArea.appendChild(row);
    chatArea.scrollTop = chatArea.scrollHeight;
}

function addLoading() {
    hideEmptyHint();
    const row = document.createElement('div');
    row.className = 'msg-row b-row';

    const avatar = document.createElement('div');
    avatar.className = 'msg-avatar';
    const avatarImg2 = document.createElement('img');
    avatarImg2.src = '/assets/a_avatar.jpg';
    avatarImg2.alt = bName;
    avatar.appendChild(avatarImg2);

    const bubbleWrap = document.createElement('div');
    bubbleWrap.className = 'bubble-wrap';

    const bubble = document.createElement('div');
    bubble.className = 'loading-bubble';
    bubble.id = 'loadingMsg';
    bubble.innerHTML = '<div class="typing"><span></span><span></span><span></span></div>';

    row.appendChild(avatar);
    row.appendChild(bubbleWrap);
    bubbleWrap.appendChild(bubble);

    chatArea.appendChild(row);
    chatArea.scrollTop = chatArea.scrollHeight;
}

function removeLoading() {
    const el = document.getElementById('loadingMsg');
    if (el) el.parentElement.parentElement.remove();
}

function sendMessage() {
    const text = msgInput.value.trim();
    if (!text) return;

    addMessage(aName, text, true);
    msgInput.value = '';
    sendBtn.disabled = true;
    addLoading();

    fetch('/reply', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({message: text})
    })
    .then(res => res.json())
    .then(data => {
        removeLoading();
        if (data.error) {
            addMessage('系统', '<span style="color:red">' + data.error + '</span>', false);
        } else {
            addMessage(bName, data.reply, false);
        }
        sendBtn.disabled = false;
        msgInput.focus();
    })
    .catch(err => {
        removeLoading();
        addMessage('系统', '<span style="color:red">网络错误，请检查连接</span>', false);
        sendBtn.disabled = false;
        msgInput.focus();
    });
}

// 初始化
msgInput.focus();

// 显示当前时间
window.addEventListener('load', function() {
    var now = new Date();
    var month = now.getMonth() + 1;
    var day = now.getDate();
    var hour = now.getHours().toString().padStart(2,'0');
    var minute = now.getMinutes().toString().padStart(2,'0');
    addTimeDivider(month + '月' + day + '日 下午' + hour + ':' + minute);
});
</script>
</body>
</html>
"""


# ========== 聊天记录持久化 ==========

MAX_HISTORY = 500  # 最多保留500条


def save_chat_history(b_msg, a_reply):
    """追加一条聊天记录到共享JSON文件"""
    try:
        STYLE_DIR.mkdir(parents=True, exist_ok=True)

        if CHAT_HISTORY_FILE.exists():
            with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
                try:
                    records = json.load(f)
                except (json.JSONDecodeError, ValueError):
                    records = []
        else:
            records = []

        records.append({
            "b_name": b_name,
            "a_name": a_name,
            "b_msg": b_msg,
            "a_reply": a_reply,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        })

        # 只保留最近的 MAX_HISTORY 条
        if len(records) > MAX_HISTORY:
            records = records[-MAX_HISTORY:]

        with open(CHAT_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)

    except Exception as e:
        print(f"  [警告] 保存聊天记录失败: {e}")


# ========== 路由 ==========

@app.route("/")
def index():
    return render_template_string(
        HTML_USER,
        a_name=a_name,
        b_name=b_name
    )


@app.route("/assets/<path:filename>")
def serve_assets(filename):
    file_path = STATIC_DIR / filename
    if file_path.exists():
        return send_file(str(file_path))
    return "Not found", 404


@app.route("/reply", methods=["POST"])
def reply():
    global messages_history
    data = request.get_json()
    b_message = data.get("message", "").strip()
    if not b_message:
        return jsonify({"error": "消息不能为空"})

    # 添加到历史
    messages_history.append({
        "sender": b_name,
        "content": b_message,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    })
    memory_store.add_conversation(b_name, b_message)

    try:
        a_reply = client.generate_reply(
            profile=profile,
            recent_messages=messages_history,
            current_message=b_message,
            a_name=a_name,
            b_name=b_name,
            style_path=str(STYLE_FILE),
            memory_db=str(STYLE_DIR / "memory.db"),
        )
    except Exception as e:
        return jsonify({"error": f"API调用失败: {str(e)}"})

    messages_history.append({
        "sender": a_name,
        "content": a_reply,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    })
    memory_store.add_conversation(a_name, a_reply)

    if len(messages_history) > 100:
        messages_history[:] = messages_history[-100:]

    # 保存到共享聊天记录文件
    save_chat_history(b_message, a_reply)

    return jsonify({"reply": a_reply})


# ========== 启动 ==========

def main():
    global profile, client, memory_store, a_name, b_name

    parser = argparse.ArgumentParser(description="使用端 — 纯聊天界面")
    parser.add_argument("--distillation", "-d", required=True, help="关系画像文件路径")
    parser.add_argument("--target", "-t", default="B", help="目标人物名称")
    parser.add_argument("--a-name", default="我", help="A的名称")
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    parser.add_argument("--port", type=int, default=5001, help="Web服务端口")
    parser.add_argument("--host", default="0.0.0.0", help="Web服务地址")
    parser.add_argument("--share", action="store_true", help="生成外网分享链接（通过ngrok）")
    args = parser.parse_args()

    a_name = args.a_name
    b_name = args.target

    print(f"\n{'='*50}")
    print(f"   [使用端] 纯聊天界面")
    print(f"{'='*50}\n")

    # 1. 加载画像
    print("[1/4] 加载关系画像...")
    profile = load_profile(args.distillation)
    personality_preview = profile.a_personality[:40].replace('\n', ' ')
    print(f"  >> A性格: {personality_preview}...")

    # 2. 初始化API
    print("\n[2/4] 初始化API客户端...")
    client = ChatClient(config_path=args.config)
    print(f"  >> 模型: {client.model}")

    # 3. 初始化记忆库（共用管理端的数据）
    print("\n[3/4] 加载记忆与风格...")
    memory_store = MemoryStore(str(STYLE_DIR / "memory.db"))
    mem_count = memory_store.get_memory_count()
    print(f"  >> {mem_count} 条记忆已加载")

    # 4. 启动
    print(f"\n[4/4] 启动Web服务...")

    # 如果有 --share 参数，启动 ngrok 隧道
    public_url = None
    if args.share:
        try:
            from pyngrok import ngrok
            tunnel = ngrok.connect(args.port, "http")
            public_url = tunnel.public_url
            print(f"\n  >> 外网穿透已开启！")
        except Exception as e:
            print(f"\n  >> ngrok启动失败: {e}")

    print(f"\n{'='*50}")
    print(f"   本地访问: http://127.0.0.1:{args.port}")
    print(f"   局域网访问: http://{args.host}:{args.port}")
    if public_url:
        print(f"   >>> 外网分享链接: {public_url}")
        print(f"   >>> 把这个链接发给任何人，对方就能聊天！")
    print(f"   聊天对象: {b_name} ({a_name}的风格)")
    print(f"   风格/记忆由管理端统一控制")
    print(f"   按 Ctrl+C 退出")
    print(f"{'='*50}\n")

    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
