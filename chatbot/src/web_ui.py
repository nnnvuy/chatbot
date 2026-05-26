"""
Web 聊天界面 v2 — 记忆 + 风格设置

用法：
    python -m src.web_ui -d data/processed/distillation.json -t "B"

页面：
    - 聊天（模拟微信对话 + 一键记忆）
    - 风格设置（性格画像编辑 + 风格参数微调）
    - 记忆管理（重要记忆增减）
"""

import json
import time
import argparse
from pathlib import Path
from flask import Flask, render_template_string, request, jsonify

from src.distiller import load_profile, save_profile, DistillationProfile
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
DISTILLATION_FILE = STYLE_DIR / "processed" / "distillation.json"
CHAT_HISTORY_FILE = STYLE_DIR / "chat_history.json"

# ========== HTML 模板 ==========
HTML_TEMPLATE = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AI数字分身 - {{ a_name }} ↔ {{ b_name }}</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#ededed;height:100vh;display:flex;flex-direction:column}
.nav{background:#333;display:flex;gap:0}
.nav button{flex:1;padding:14px;border:none;background:transparent;color:#aaa;font-size:14px;cursor:pointer;transition:all 0.2s;border-bottom:2px solid transparent}
.nav button:hover{color:#fff;background:#444}
.nav button.active{color:#07c160;border-bottom-color:#07c160;background:#2a2a2a}
.page{flex:1;overflow:hidden;display:none}
.page.active{display:flex;flex-direction:column}

/* ===== 聊天页 ===== */
.chat-header{background:#07c160;color:#fff;padding:12px 20px;text-align:center;font-size:17px;font-weight:600}
.chat-header .sub{font-size:11px;opacity:0.8;font-weight:400}
.chat-area{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}
.msg{max-width:75%;padding:10px 14px;border-radius:8px;font-size:15px;line-height:1.6;word-break:break-word;animation:fadeIn 0.3s ease;position:relative}
@keyframes fadeIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
.msg.b{align-self:flex-start;background:#fff;border-radius:4px 12px 12px 12px}
.msg.a{align-self:flex-end;background:#95ec69;border-radius:12px 4px 12px 12px}
.msg .sender{font-size:10px;color:#888;margin-bottom:3px}
.msg.a .sender{color:#2a6e2a}
.msg .remember-btn{display:none;position:absolute;top:-8px;right:4px;background:#07c160;color:#fff;border:none;border-radius:10px;padding:2px 8px;font-size:10px;cursor:pointer;white-space:nowrap}
.msg.a:hover .remember-btn{display:block}
.msg .remember-btn:hover{background:#06ad56}
.msg.loading{background:#e0e0e0;color:#999;align-self:flex-end;border-radius:12px}
.typing{display:flex;gap:4px;padding:5px}
.typing span{width:8px;height:8px;background:#999;border-radius:50%;animation:bounce 1.4s infinite ease-in-out}
.typing span:nth-child(2){animation-delay:0.2s}
.typing span:nth-child(3){animation-delay:0.4s}
@keyframes bounce{0%,80%,100%{transform:scale(0.6)}40%{transform:scale(1)}}
.input-area{background:#f7f7f7;padding:10px 14px;display:flex;gap:8px;align-items:center;border-top:1px solid #ddd}
.input-area input{flex:1;padding:10px 14px;border:1px solid #ddd;border-radius:22px;font-size:14px;outline:none;transition:border-color 0.2s}
.input-area input:focus{border-color:#07c160}
.input-area button{padding:8px 18px;background:#07c160;color:#fff;border:none;border-radius:22px;font-size:14px;cursor:pointer;transition:background 0.2s;white-space:nowrap}
.input-area button:hover{background:#06ad56}
.input-area button:disabled{background:#ccc;cursor:not-allowed}
.input-area button.secondary{background:#ddd;color:#333}
.info-bar{background:#fffbe6;padding:6px 14px;font-size:11px;color:#8a6d3b;border-bottom:1px solid #f0e4b2;text-align:center;display:flex;justify-content:center;align-items:center;gap:8px}
.info-bar .badge{background:#07c160;color:#fff;border-radius:10px;padding:1px 8px;font-size:10px}

/* ===== 设置页 ===== */
.settings-container{flex:1;overflow-y:auto;padding:16px;background:#f5f5f5}
.settings-container h2{font-size:16px;color:#333;margin:16px 0 8px;padding-bottom:6px;border-bottom:2px solid #07c160}
.settings-container h2:first-child{margin-top:0}
.card{background:#fff;border-radius:10px;padding:14px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,0.08)}
.card label{display:block;font-size:13px;color:#666;margin-bottom:4px;font-weight:500}
.card textarea,.card input[type=text]{width:100%;padding:8px 12px;border:1px solid #ddd;border-radius:6px;font-size:13px;line-height:1.5;resize:vertical;font-family:inherit}
.card textarea{min-height:60px}
.card textarea:focus,.card input:focus{outline:none;border-color:#07c160}
.slider-group{display:flex;align-items:center;gap:10px;margin:8px 0}
.slider-group .label{font-size:12px;color:#666;min-width:70px}
.slider-group input[type=range]{flex:1;accent-color:#07c160}
.slider-group .val{font-size:12px;color:#07c160;min-width:60px;text-align:right;font-weight:600}
.card .hint{font-size:11px;color:#999;margin-top:4px}
.btn-row{display:flex;gap:10px;margin-top:12px}
.btn-row button{padding:10px 24px;border:none;border-radius:6px;font-size:14px;cursor:pointer;transition:background 0.2s}
.btn-primary{background:#07c160;color:#fff}
.btn-primary:hover{background:#06ad56}
.btn-secondary{background:#ddd;color:#333}
.btn-secondary:hover{background:#ccc}
.btn-danger{background:#e74c3c;color:#fff}
.btn-danger:hover{background:#c0392b}
.toast{position:fixed;top:20px;left:50%;transform:translateX(-50%);background:#333;color:#fff;padding:10px 24px;border-radius:20px;font-size:13px;z-index:9999;animation:fadeInOut 2s ease forwards}
@keyframes fadeInOut{0%{opacity:0}15%{opacity:1}70%{opacity:1}100%{opacity:0}}

/* ===== 记忆页 ===== */
.memory-container{flex:1;overflow-y:auto;padding:16px;background:#f5f5f5}
.mem-add{display:flex;gap:8px;margin-bottom:16px}
.mem-add input{flex:1;padding:10px 14px;border:1px solid #ddd;border-radius:8px;font-size:14px;outline:none}
.mem-add input:focus{border-color:#07c160}
.mem-add select{padding:10px;border:1px solid #ddd;border-radius:8px;font-size:13px;outline:none;background:#fff}
.mem-add button{padding:10px 18px;background:#07c160;color:#fff;border:none;border-radius:8px;font-size:13px;cursor:pointer}
.mem-list{display:flex;flex-direction:column;gap:8px}
.mem-item{background:#fff;border-radius:8px;padding:12px 14px;display:flex;align-items:center;gap:10px;box-shadow:0 1px 2px rgba(0,0,0,0.06);transition:transform 0.2s}
.mem-item:hover{transform:translateX(2px)}
.mem-item .cat-tag{background:#e8f5e9;color:#2e7d32;padding:2px 8px;border-radius:4px;font-size:11px;white-space:nowrap}
.mem-item .mem-content{flex:1;font-size:14px;color:#333}
.mem-item .mem-time{font-size:11px;color:#999;white-space:nowrap}
.mem-item button{background:transparent;border:1px solid #e0e0e0;color:#999;padding:4px 10px;border-radius:4px;font-size:11px;cursor:pointer;transition:all 0.2s}
.mem-item button:hover{background:#fce4e4;border-color:#e74c3c;color:#e74c3c}
.mem-empty{text-align:center;color:#999;padding:40px;font-size:14px}
.mem-stats{display:flex;gap:12px;margin-bottom:14px;flex-wrap:wrap}
.mem-stats .stat{background:#fff;padding:10px 16px;border-radius:8px;box-shadow:0 1px 2px rgba(0,0,0,0.06);font-size:13px}
.mem-stats .stat strong{color:#07c160}

/* ===== 聊天记录页 ===== */
.history-container{flex:1;overflow-y:auto;padding:16px;background:#f5f5f5}
.history-container h2{font-size:16px;color:#333;margin-bottom:12px;padding-bottom:6px;border-bottom:2px solid #07c160}
.history-filter{display:flex;gap:8px;margin-bottom:14px;align-items:center;flex-wrap:wrap}
.history-filter input[type=date]{padding:8px 12px;border:1px solid #ddd;border-radius:6px;font-size:13px;outline:none}
.history-filter input[type=date]:focus{border-color:#07c160}
.history-filter button{padding:8px 16px;border:none;border-radius:6px;font-size:13px;cursor:pointer;background:#07c160;color:#fff;transition:background 0.2s}
.history-filter button:hover{background:#06ad56}
.history-filter .btn-clear{background:#ddd;color:#333}
.history-filter .btn-clear:hover{background:#ccc}
.history-filter .count{font-size:13px;color:#999;margin-left:auto}
.history-list{display:flex;flex-direction:column;gap:10px}
.history-item{background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 3px rgba(0,0,0,0.06)}
.history-item .time-bar{display:flex;align-items:center;gap:8px;margin-bottom:10px}
.history-item .time-tag{font-size:12px;color:#07c160;font-weight:600;background:#e8f5e9;padding:3px 10px;border-radius:12px}
.history-item .chat-pair{display:flex;flex-direction:column;gap:6px}
.history-msg{display:flex;gap:8px;font-size:14px;line-height:1.6}
.history-msg .role{font-weight:600;min-width:28px;flex-shrink:0}
.history-msg .role.b-role{color:#576b95}
.history-msg .role.a-role{color:#07c160}
.history-msg .txt{color:#333;word-break:break-word}
.history-empty{text-align:center;color:#999;padding:40px;font-size:14px}
</style>
</head>
<body>

<!-- 导航栏 -->
<div class="nav">
    <button onclick="switchTab('chat')" id="nav-chat" class="active">💬 聊天</button>
    <button onclick="switchTab('settings')" id="nav-settings">🎨 风格设置</button>
    <button onclick="switchTab('memory')" id="nav-memory">🧠 记忆管理 <span id="memBadge" style="display:none">(0)</span></button>
    <button onclick="switchTab('history')" id="nav-history">📋 聊天记录</button>
</div>

<!-- ==================== 聊天页 ==================== -->
<div class="page active" id="page-chat">
    <div class="chat-header">{{ b_name }}<div class="sub">AI数字分身 · {{ a_name }}的风格</div></div>
    <div class="info-bar">
        <span>已加载画像 | 关系: {{ intimacy }}</span>
        <span class="badge" id="memoryCount"></span>
    </div>
    <div class="chat-area" id="chatArea">
        <div class="msg b"><div class="sender">{{ b_name }}</div>你好呀~</div>
        <div class="msg a"><div class="sender">{{ a_name }}</div>嘿嘿 在干嘛呢</div>
    </div>
    <div class="input-area">
        <input type="text" id="msgInput" placeholder="输入 {{ b_name }} 的消息..." onkeydown="if(event.key==='Enter')sendMessage()">
        <button id="sendBtn" onclick="sendMessage()">发送</button>
        <button class="secondary" onclick="clearChat()">清屏</button>
    </div>
</div>

<!-- ==================== 风格设置页 ==================== -->
<div class="page" id="page-settings">
    <div class="settings-container">
        <h2>🎯 风格参数调节</h2>
        <div class="card">
            <div class="slider-group">
                <span class="label">回复长度</span>
                <input type="range" id="reply_length" min="0" max="2" value="1" step="1" oninput="updateSlider(this,'短','中','长')">
                <span class="val" id="val_reply_length">中</span>
            </div>
            <div class="slider-group">
                <span class="label">表情使用</span>
                <input type="range" id="emoji_usage" min="0" max="3" value="2" step="1" oninput="updateSlider(this,'不用','很少','适度','多用')">
                <span class="val" id="val_emoji_usage">适度</span>
            </div>
            <div class="slider-group">
                <span class="label">说话方式</span>
                <input type="range" id="formality" min="0" max="2" value="0" step="1" oninput="updateSlider(this,'很随意','日常','稍微正式')">
                <span class="val" id="val_formality">很随意</span>
            </div>
            <div class="slider-group">
                <span class="label">温柔程度</span>
                <input type="range" id="warmth_level" min="0" max="2" value="1" step="1" oninput="updateSlider(this,'冷静','温柔','超甜蜜')">
                <span class="val" id="val_warmth_level">温柔</span>
            </div>
            <div class="slider-group">
                <span class="label">幽默程度</span>
                <input type="range" id="humor_level" min="0" max="3" value="2" step="1" oninput="updateSlider(this,'不用','偶尔','适度','多搞笑')">
                <span class="val" id="val_humor_level">适度</span>
            </div>
            <div class="slider-group">
                <span class="label">主动程度</span>
                <input type="range" id="initiative_level" min="0" max="2" value="1" step="1" oninput="updateSlider(this,'被动','适度','很主动')">
                <span class="val" id="val_initiative_level">适度</span>
            </div>
            <label>额外风格指令</label>
            <textarea id="custom_instructions" placeholder="例如：多用反问句、每句都要带语气词、像东北人一样说话..."></textarea>
        </div>

        <h2>📝 你的性格画像</h2>
        <div class="card">
            <label>A的性格特质</label>
            <textarea id="a_personality" rows="3"></textarea>
            <div class="hint">描述你的整体性格：温柔/幽默/傲娇/理性...</div>
        </div>
        <div class="card">
            <label>沟通风格</label>
            <textarea id="a_communication_style" rows="2"></textarea>
            <div class="hint">你是偏主动还是被动？说话直接还是委婉？口头禅？</div>
        </div>
        <div class="card">
            <label>情绪表达方式</label>
            <textarea id="a_emotional_expression" rows="2"></textarea>
            <div class="hint">开心/难过/生气时分别怎么表达？</div>
        </div>

        <h2>💕 关系与B的画像</h2>
        <div class="card">
            <label>你和B的关系动态</label>
            <textarea id="relationship_dynamics" rows="3"></textarea>
        </div>
        <div class="card">
            <label>亲密程度</label>
            <input type="text" id="intimacy_level" placeholder="非常亲密 / 热恋中 / 老夫老妻">
        </div>
        <div class="card">
            <label>B的喜好（逗号分隔）</label>
            <input type="text" id="b_preferences" placeholder="美食, 旅行, 被夸...">
        </div>
        <div class="card">
            <label>让B开心的触发点（逗号分隔）</label>
            <input type="text" id="b_happiness_triggers" placeholder="主动关心, 说情话, 送小惊喜...">
        </div>
        <div class="card">
            <label>B喜欢的沟通方式</label>
            <textarea id="b_communication_preference" rows="2"></textarea>
        </div>

        <h2>🎬 主动发起习惯</h2>
        <div class="card">
            <label>主动发起规律</label>
            <textarea id="initiation_patterns" rows="2"></textarea>
        </div>
        <div class="card">
            <label>常用开场话题（逗号分隔）</label>
            <input type="text" id="typical_opening_topics" placeholder="在干嘛, 吃饭了吗, 今天怎么样...">
        </div>

        <div class="btn-row">
            <button class="btn-primary" onclick="saveSettings()">💾 保存所有设置</button>
            <button class="btn-secondary" onclick="loadSettings()">🔄 重新加载</button>
        </div>
        <div style="height:30px"></div>
    </div>
</div>

<!-- ==================== 记忆管理页 ==================== -->
<div class="page" id="page-memory">
    <div class="memory-container">
        <h2 style="font-size:16px;color:#333;margin-bottom:10px">➕ 添加记忆</h2>
        <div class="mem-add">
            <input type="text" id="memInput" placeholder="输入要记住的事情，例如：B的生日是5月20日" onkeydown="if(event.key==='Enter')addMemory()">
            <select id="memCategory">
                <option value="重要日期">重要日期</option>
                <option value="喜好">喜好</option>
                <option value="回忆">回忆</option>
                <option value="现状">现状</option>
                <option value="习惯">习惯</option>
                <option value="其他">其他</option>
            </select>
            <button onclick="addMemory()">添加</button>
        </div>

        <div class="mem-stats" id="memStats"></div>

        <h2 style="font-size:16px;color:#333;margin:16px 0 10px">📋 所有记忆</h2>
        <div class="mem-list" id="memList">
            <div class="mem-empty">加载中...</div>
        </div>
    </div>
</div>

<!-- ==================== 聊天记录页 ==================== -->
<div class="page" id="page-history">
    <div class="history-container">
        <h2>📋 用户聊天记录</h2>
        <div class="history-filter">
            <input type="date" id="filterDate" onchange="filterHistory()" title="按日期筛选">
            <button onclick="filterHistory()">🔍 筛选</button>
            <button class="btn-clear" onclick="clearFilter()">全部显示</button>
            <span class="count" id="historyCount"></span>
        </div>
        <div class="history-list" id="historyList">
            <div class="history-empty">加载中...</div>
        </div>
    </div>
</div>

<div id="toastContainer"></div>

<script>
// ========== 导航 ==========
function switchTab(name) {
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    document.querySelectorAll('.nav button').forEach(b => b.classList.remove('active'));
    document.getElementById('page-' + name).classList.add('active');
    document.getElementById('nav-' + name).classList.add('active');
    if (name === 'settings') loadSettings();
    if (name === 'memory') loadMemories();
    if (name === 'history') loadHistory();
}

// ========== 提示 ==========
function showToast(msg) {
    const el = document.createElement('div');
    el.className = 'toast';
    el.textContent = msg;
    document.getElementById('toastContainer').appendChild(el);
    setTimeout(() => el.remove(), 2100);
}

// ========== 聊天 ==========
const chatArea = document.getElementById('chatArea');
const msgInput = document.getElementById('msgInput');
const sendBtn = document.getElementById('sendBtn');

function addMessage(sender, content, isA, msgId) {
    const div = document.createElement('div');
    div.className = 'msg ' + (isA ? 'a' : 'b');
    let inner = `<div class="sender">${sender}</div>${content}`;
    if (isA && msgId) {
        inner += `<button class="remember-btn" onclick="rememberThis('${msgId}', this)" title="记住这条">💾记住</button>`;
    }
    div.innerHTML = inner;
    if (isA && msgId) div.dataset.msgId = msgId;
    chatArea.appendChild(div);
    chatArea.scrollTop = chatArea.scrollHeight;
}

function addLoading() {
    const div = document.createElement('div');
    div.className = 'msg loading';
    div.id = 'loadingMsg';
    div.innerHTML = '<div class="typing"><span></span><span></span><span></span></div>';
    chatArea.appendChild(div);
    chatArea.scrollTop = chatArea.scrollHeight;
}

function removeLoading() {
    const el = document.getElementById('loadingMsg');
    if (el) el.remove();
}

function sendMessage() {
    const text = msgInput.value.trim();
    if (!text) return;

    addMessage('{{ b_name }}', text, false);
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
            addMessage('系统', '错误: ' + data.error, false);
        } else {
            addMessage('{{ a_name }}', data.reply, true, data.msg_id || '');
        }
        sendBtn.disabled = false;
        msgInput.focus();
        updateMemoryBadge();
    })
    .catch(err => {
        removeLoading();
        addMessage('系统', '网络错误', false);
        sendBtn.disabled = false;
        msgInput.focus();
    });
}

function clearChat() {
    chatArea.innerHTML = '';
    fetch('/clear_chat', {method:'POST'});
}

// 记住某条AI回复
function rememberThis(msgId, btn) {
    // 找到对应的消息内容
    const msgDiv = btn.closest('.msg');
    const content = msgDiv.textContent.replace('💾记住', '').replace('{{ a_name }}', '').trim();
    const text = prompt('要记住什么？可以修改内容：', content);
    if (!text) return;

    fetch('/api/memories', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({content: text, category: '聊天记忆'})
    })
    .then(res => res.json())
    .then(data => {
        if (data.ok) {
            showToast('✅ 已记住！这条记忆会影响后续回复');
            updateMemoryBadge();
        }
    });
}

function updateMemoryBadge() {
    fetch('/api/memories')
    .then(res => res.json())
    .then(data => {
        const cnt = data.memories ? data.memories.length : 0;
        const badge = document.getElementById('memoryCount');
        const navBadge = document.getElementById('memBadge');
        if (cnt > 0) {
            badge.textContent = '🧠 ' + cnt + '条记忆';
            badge.style.display = 'inline';
            navBadge.textContent = '(' + cnt + ')';
            navBadge.style.display = 'inline';
        } else {
            badge.style.display = 'none';
            navBadge.style.display = 'none';
        }
    });
}

// ========== 设置页 ==========
const sliderKeys = ['reply_length','emoji_usage','formality','warmth_level','humor_level','initiative_level'];

function updateSlider(el, ...labels) {
    const idx = parseInt(el.value);
    document.getElementById('val_' + el.id).textContent = labels[idx];
}

function loadSettings() {
    // 加载风格参数
    fetch('/api/settings')
    .then(res => res.json())
    .then(data => {
        for (const k of sliderKeys) {
            if (data[k] !== undefined) {
                const el = document.getElementById(k);
                const map = {
                    reply_length: {0:'short',1:'medium',2:'long'},
                    emoji_usage: {0:'none',1:'low',2:'moderate',3:'high'},
                    formality: {0:'casual',1:'normal',2:'slightly_formal'},
                    warmth_level: {0:'cool',1:'warm',2:'very_warm'},
                    humor_level: {0:'none',1:'low',2:'moderate',3:'high'},
                    initiative_level: {0:'reactive',1:'balanced',2:'proactive'}
                };
                const valMap = map[k];
                if (valMap) {
                    for (const [i, v] of Object.entries(valMap)) {
                        if (v === data[k]) { el.value = i; break; }
                    }
                }
                el.dispatchEvent(new Event('input'));
            }
        }
        document.getElementById('custom_instructions').value = data.custom_instructions || '';
    });

    // 加载性格画像
    fetch('/api/profile')
    .then(res => res.json())
    .then(data => {
        const fields = ['a_personality','a_communication_style','a_emotional_expression',
                       'relationship_dynamics','intimacy_level','b_preferences',
                       'b_happiness_triggers','b_communication_preference',
                       'initiation_patterns','typical_opening_topics'];
        for (const f of fields) {
            const el = document.getElementById(f);
            if (el && data[f] !== undefined) {
                el.value = Array.isArray(data[f]) ? data[f].join(', ') : data[f];
            }
        }
    });
}

function saveSettings() {
    const styleData = {};
    for (const k of sliderKeys) {
        const map = {
            reply_length: {0:'short',1:'medium',2:'long'},
            emoji_usage: {0:'none',1:'low',2:'moderate',3:'high'},
            formality: {0:'casual',1:'normal',2:'slightly_formal'},
            warmth_level: {0:'cool',1:'warm',2:'very_warm'},
            humor_level: {0:'none',1:'low',2:'moderate',3:'high'},
            initiative_level: {0:'reactive',1:'balanced',2:'proactive'}
        };
        styleData[k] = map[k][parseInt(document.getElementById(k).value)];
    }
    styleData.custom_instructions = document.getElementById('custom_instructions').value;

    fetch('/api/settings', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(styleData)
    });

    const profileData = {};
    const fields = ['a_personality','a_communication_style','a_emotional_expression',
                   'relationship_dynamics','intimacy_level',
                   'b_communication_preference','initiation_patterns'];
    for (const f of fields) {
        profileData[f] = document.getElementById(f).value;
    }
    // 逗号分隔转列表
    for (const f of ['b_preferences','b_happiness_triggers','typical_opening_topics']) {
        const raw = document.getElementById(f).value;
        profileData[f] = raw ? raw.split(/[,，]/).map(s => s.trim()).filter(s => s) : [];
    }

    Promise.all([
        fetch('/api/profile', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(profileData)
        })
    ]).then(() => {
        showToast('✅ 设置已保存！下次回复就会生效');
    });
}

// ========== 记忆管理 ==========
function loadMemories() {
    fetch('/api/memories')
    .then(res => res.json())
    .then(data => {
        const stats = document.getElementById('memStats');
        const list = document.getElementById('memList');
        const memories = data.memories || [];

        // 统计
        const cats = {};
        memories.forEach(m => { cats[m.category] = (cats[m.category]||0) + 1; });
        stats.innerHTML = Object.entries(cats).map(([k,v]) =>
            `<div class="stat"><strong>${v}</strong> 条「${k}」</div>`
        ).join('') + `<div class="stat">共 <strong>${memories.length}</strong> 条记忆</div>`;

        if (memories.length === 0) {
            list.innerHTML = '<div class="mem-empty">还没有记忆哦，添加第一条吧！</div>';
        } else {
            list.innerHTML = memories.map(m => `
                <div class="mem-item">
                    <span class="cat-tag">${m.category}</span>
                    <span class="mem-content">${m.content}</span>
                    <span class="mem-time">${m.created_str || ''}</span>
                    <button onclick="deleteMemory(${m.id})">删除</button>
                </div>
            `).join('');
        }
    });
}

function addMemory() {
    const input = document.getElementById('memInput');
    const content = input.value.trim();
    if (!content) return;
    const category = document.getElementById('memCategory').value;

    fetch('/api/memories', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({content, category})
    })
    .then(res => res.json())
    .then(data => {
        if (data.ok) {
            input.value = '';
            loadMemories();
            updateMemoryBadge();
            showToast('✅ 记忆已添加！');
        }
    });
}

function deleteMemory(id) {
    if (!confirm('确定删除这条记忆？')) return;
    fetch('/api/memories/' + id, {method: 'DELETE'})
    .then(res => res.json())
    .then(data => {
        if (data.ok) {
            loadMemories();
            updateMemoryBadge();
            showToast('已删除');
        }
    });
}

// ========== 聊天记录 ==========
function loadHistory(dateFilter) {
    let url = '/api/chat_history';
    if (dateFilter) url += '?date=' + dateFilter;

    fetch(url)
    .then(res => res.json())
    .then(data => {
        const list = document.getElementById('historyList');
        const count = document.getElementById('historyCount');
        const records = data.records || [];

        count.textContent = '共 ' + records.length + ' 条记录';

        if (records.length === 0) {
            list.innerHTML = '<div class="history-empty">还没有聊天记录哦~<br>用户在使用端聊天后这里就会出现记录</div>';
            return;
        }

        list.innerHTML = records.map(r => {
            const d = new Date(r.timestamp);
            // 本地化时间显示
            const pad = n => String(n).padStart(2, '0');
            const timeStr = d.getFullYear() + '-' + pad(d.getMonth()+1) + '-' + pad(d.getDate())
                + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
            return `
                <div class="history-item">
                    <div class="time-bar">
                        <span class="time-tag">${timeStr}</span>
                    </div>
                    <div class="chat-pair">
                        <div class="history-msg">
                            <span class="role b-role">${escapeHtml(r.b_name)}</span>
                            <span class="txt">${escapeHtml(r.b_msg)}</span>
                        </div>
                        <div class="history-msg">
                            <span class="role a-role">${escapeHtml(r.a_name)}</span>
                            <span class="txt">${escapeHtml(r.a_reply)}</span>
                        </div>
                    </div>
                </div>
            `;
        }).join('');
    })
    .catch(err => {
        document.getElementById('historyList').innerHTML = '<div class="history-empty">加载失败，请检查使用端是否在运行</div>';
    });
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function filterHistory() {
    const dateVal = document.getElementById('filterDate').value;
    if (dateVal) {
        loadHistory(dateVal);
    } else {
        loadHistory();
    }
}

function clearFilter() {
    document.getElementById('filterDate').value = '';
    loadHistory();
}

// ========== 初始化 ==========
msgInput.focus();
updateMemoryBadge();
</script>
</body>
</html>
"""


# ========== 路由 ==========

@app.route("/")
def index():
    return render_template_string(
        HTML_TEMPLATE,
        a_name=a_name,
        b_name=b_name,
        intimacy=profile.intimacy_level if profile else "未知"
    )


@app.route("/reply", methods=["POST"])
def reply():
    global messages_history
    data = request.get_json()
    b_message = data.get("message", "")
    if not b_message:
        return jsonify({"error": "消息不能为空"})

    timestamp = time.time()
    msg_id = str(int(timestamp * 1000))

    # 添加到内存历史
    messages_history.append({
        "sender": b_name,
        "content": b_message,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(timestamp))
    })
    # 持久化到数据库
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

    return jsonify({"reply": a_reply, "msg_id": msg_id})


@app.route("/clear_chat", methods=["POST"])
def clear_chat():
    global messages_history
    messages_history = []
    return jsonify({"ok": True})


# ========== 风格设置 API ==========

@app.route("/api/settings", methods=["GET"])
def get_settings():
    try:
        if STYLE_FILE.exists():
            with open(STYLE_FILE, "r", encoding="utf-8") as f:
                return jsonify(json.load(f))
    except Exception:
        pass
    return jsonify({})


@app.route("/api/settings", methods=["POST"])
def save_settings_api():
    data = request.get_json()
    STYLE_DIR.mkdir(parents=True, exist_ok=True)
    with open(STYLE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return jsonify({"ok": True})


# ========== 性格画像 API ==========

@app.route("/api/profile", methods=["GET"])
def get_profile():
    data = {
        "a_personality": profile.a_personality,
        "a_communication_style": profile.a_communication_style,
        "a_emotional_expression": profile.a_emotional_expression,
        "relationship_dynamics": profile.relationship_dynamics,
        "intimacy_level": profile.intimacy_level,
        "b_preferences": profile.b_preferences,
        "b_happiness_triggers": profile.b_happiness_triggers,
        "b_communication_preference": profile.b_communication_preference,
        "initiation_patterns": profile.initiation_patterns,
        "typical_opening_topics": profile.typical_opening_topics,
    }
    return jsonify(data)


@app.route("/api/profile", methods=["POST"])
def save_profile_api():
    global profile
    data = request.get_json()

    # 更新profile对象
    for field in ["a_personality", "a_communication_style", "a_emotional_expression",
                  "relationship_dynamics", "intimacy_level",
                  "b_communication_preference", "initiation_patterns"]:
        if field in data and data[field]:
            setattr(profile, field, data[field])

    for field in ["b_preferences", "b_happiness_triggers", "typical_opening_topics"]:
        if field in data:
            val = data[field]
            if isinstance(val, list):
                setattr(profile, field, val)

    # 同时保存到文件
    save_profile(profile, str(DISTILLATION_FILE))
    return jsonify({"ok": True})


# ========== 记忆 API ==========

@app.route("/api/memories", methods=["GET"])
def list_memories():
    memories = memory_store.get_all_memories()
    return jsonify({"memories": memories, "count": len(memories)})


@app.route("/api/memories", methods=["POST"])
def add_memory():
    data = request.get_json()
    content = data.get("content", "").strip()
    if not content:
        return jsonify({"error": "内容不能为空"}), 400
    category = data.get("category", "general")
    mem_id = memory_store.add_memory(content, category)
    return jsonify({"ok": True, "id": mem_id})


@app.route("/api/memories/<int:mem_id>", methods=["DELETE"])
def delete_memory(mem_id):
    memory_store.delete_memory(mem_id)
    return jsonify({"ok": True})


@app.route("/api/memories/<int:mem_id>", methods=["PUT"])
def update_memory(mem_id):
    data = request.get_json()
    content = data.get("content", "").strip()
    category = data.get("category", "general")
    memory_store.update_memory(mem_id, content, category)
    return jsonify({"ok": True})


@app.route("/api/chat_history", methods=["GET"])
def get_chat_history():
    """读取共享的聊天记录文件"""
    date_filter = request.args.get("date", "")

    records = []
    if CHAT_HISTORY_FILE.exists():
        try:
            with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
                records = json.load(f)
        except (json.JSONDecodeError, ValueError):
            records = []

    # 按日期筛选
    if date_filter:
        records = [r for r in records if r.get("timestamp", "").startswith(date_filter)]

    # 按时间倒序（最新的在前）
    records = list(reversed(records))

    return jsonify({"records": records, "total": len(records)})


@app.route("/api/stats", methods=["GET"])
def get_stats():
    stats = memory_store.get_stats()
    stats["current_session_messages"] = len(messages_history)
    return jsonify(stats)


# ========== 启动 ==========

def main():
    global profile, client, memory_store, a_name, b_name

    parser = argparse.ArgumentParser(description="Web聊天界面 v2")
    parser.add_argument("--distillation", "-d", required=True, help="关系画像文件路径")
    parser.add_argument("--target", "-t", default="B", help="目标人物名称")
    parser.add_argument("--a-name", default="我", help="A的名称")
    parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    parser.add_argument("--port", type=int, default=5000, help="Web服务端口")
    parser.add_argument("--host", default="0.0.0.0", help="Web服务地址（手机访问需设为0.0.0.0）")
    args = parser.parse_args()

    a_name = args.a_name
    b_name = args.target

    print(f"\n{'='*55}")
    print(f"   AI数字分身 Web v2 - 记忆 + 风格自定义")
    print(f"{'='*55}\n")

    # 1. 加载画像
    print("[1/4] 加载关系画像...")
    profile = load_profile(args.distillation)
    personality_preview = profile.a_personality[:40].replace('\n', ' ')
    print(f"  >> A性格: {personality_preview}...")

    # 2. 初始化API
    print("\n[2/4] 初始化API客户端...")
    client = ChatClient(config_path=args.config)
    print(f"  >> 模型: {client.model}")

    # 3. 初始化记忆库
    print("\n[3/4] 初始化记忆存储...")
    memory_store = MemoryStore(str(STYLE_DIR / "memory.db"))
    mem_count = memory_store.get_memory_count()
    conv_count = memory_store.get_conversation_count()
    print(f"  >> {mem_count} 条重要记忆, {conv_count} 条历史对话已加载")

    # 4. 启动
    print(f"\n[4/4] 启动Web服务...")
    print(f"\n{'='*55}")
    print(f"   在浏览器打开: http://{args.host}:{args.port}")
    print(f"   模拟对象: {a_name} <-> {b_name}")
    print(f"   三个标签页: 聊天 | 风格设置 | 记忆管理")
    print(f"   按 Ctrl+C 退出")
    print(f"{'='*55}\n")

    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
