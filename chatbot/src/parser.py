"""
微信聊天记录解析器
支持解析微信导出的 CSV 和 HTML 格式聊天记录，
输出标准化的 JSON 格式对话数据。
"""

import json
import pandas as pd
from pathlib import Path
from typing import Optional, Literal
from bs4 import BeautifulSoup
from dataclasses import dataclass, asdict
from datetime import datetime


@dataclass
class Message:
    """单条消息"""
    sender: str           # "A" 或 "B"
    content: str          # 消息内容
    timestamp: str        # ISO格式时间戳
    msg_type: str = "text"  # 消息类型：text/image/voice/emoji/system


@dataclass
class Conversation:
    """对话数据"""
    participant_a: str    # A的昵称
    participant_b: str    # B的昵称
    messages: list[Message]


def parse_csv(
    file_path: str,
    a_name: str = "我",
    b_name: str = "B",
    time_col: str = "时间",
    sender_col: str = "发言人",
    content_col: str = "内容",
    type_col: str = "类型",
) -> Conversation:
    """
    解析微信导出的 CSV 格式聊天记录
    
    Args:
        file_path: CSV文件路径
        a_name: A在发言人列中的名称
        b_name: B在发言人列中的名称
        time_col: 时间列名
        sender_col: 发言人列名
        content_col: 内容列名
        type_col: 类型列名
    """
    # 尝试不同编码读取CSV
    df = None
    for encoding in ["utf-8-sig", "utf-8", "gbk", "gb2312"]:
        try:
            df = pd.read_csv(file_path, encoding=encoding)
            break
        except UnicodeDecodeError:
            continue
    
    if df is None:
        raise ValueError(f"无法读取CSV文件: {file_path}，请检查文件编码")
    
    # 标准化列名（去除多余空格）
    df.columns = df.columns.str.strip()
    
    messages = []
    for _, row in df.iterrows():
        sender_raw = str(row[sender_col]).strip()
        
        # 判断发送者
        if a_name in sender_raw:
            sender = "A"
        elif b_name in sender_raw:
            sender = "B"
        else:
            # 系统消息或未知发送者，跳过
            continue
        
        content = str(row[content_col]).strip()
        if content == "nan" or not content:
            continue
        
        # 过滤非对话内容
        if _is_system_message(content):
            continue
        
        # 处理时间戳
        timestamp_raw = str(row[time_col]).strip()
        timestamp = _parse_timestamp(timestamp_raw)
        
        # 处理消息类型
        msg_type = "text"
        if type_col in df.columns:
            type_raw = str(row[type_col]).strip()
            msg_type = _normalize_msg_type(type_raw, content)
        
        messages.append(Message(
            sender=sender,
            content=content,
            timestamp=timestamp,
            msg_type=msg_type
        ))
    
    return Conversation(
        participant_a=a_name,
        participant_b=b_name,
        messages=messages
    )


def parse_html(
    file_path: str,
    a_name: str = "我",
    b_name: str = "B",
) -> Conversation:
    """
    解析微信导出的 HTML 格式聊天记录
    
    Args:
        file_path: HTML文件路径
        a_name: A的昵称
        b_name: B的昵称
    """
    with open(file_path, "r", encoding="utf-8") as f:
        html_content = f.read()
    
    soup = BeautifulSoup(html_content, "html.parser")
    
    # 微信HTML导出结构：消息在 <div class="message"> 或类似结构中
    # 具体结构需要根据实际导出格式调整
    messages = []
    
    # 尝试常见的微信HTML导出结构
    message_elements = soup.find_all(["div", "li"], class_=lambda x: x and ("message" in x.lower() or "msg" in x.lower()))
    
    if not message_elements:
        # 备选方案：查找所有包含数据的div
        message_elements = soup.find_all("div", attrs={"data-sender": True})
    
    for elem in message_elements:
        # 提取发送者
        sender_raw = elem.get("data-sender", "")
        if not sender_raw:
            # 尝试从文本内容判断
            sender_elem = elem.find(class_=lambda x: x and "sender" in x.lower())
            if sender_elem:
                sender_raw = sender_elem.get_text(strip=True)
        
        if a_name in sender_raw:
            sender = "A"
        elif b_name in sender_raw:
            sender = "B"
        else:
            continue
        
        # 提取消息内容
        content_elem = elem.find(class_=lambda x: x and ("content" in x.lower() or "text" in x.lower()))
        if content_elem:
            content = content_elem.get_text(strip=True)
        else:
            content = elem.get_text(strip=True)
        
        if not content or _is_system_message(content):
            continue
        
        # 提取时间戳
        time_elem = elem.find(class_=lambda x: x and ("time" in x.lower() or "date" in x.lower()))
        timestamp = time_elem.get_text(strip=True) if time_elem else ""
        timestamp = _parse_timestamp(timestamp)
        
        # 判断消息类型
        msg_type = _detect_msg_type_from_html(elem)
        
        messages.append(Message(
            sender=sender,
            content=content,
            timestamp=timestamp,
            msg_type=msg_type
        ))
    
    return Conversation(
        participant_a=a_name,
        participant_b=b_name,
        messages=messages
    )


def _is_system_message(content: str) -> bool:
    """判断是否为系统消息（撤回、红包、邀请等）"""
    system_keywords = [
        "撤回了一条消息", "撤回消息", "red packet", "红包",
        "邀请", "加入群聊", "移出了群聊", "改群名为",
        "你已添加了", "对方已添加", "成为好友",
        "拍了拍", "引用了", "表情"
    ]
    return any(kw in content for kw in system_keywords)


def _normalize_msg_type(type_raw: str, content: str) -> str:
    """标准化消息类型"""
    type_lower = type_raw.lower()
    if "image" in type_lower or "图片" in type_lower:
        return "image"
    if "voice" in type_lower or "语音" in type_lower:
        return "voice"
    if "video" in type_lower or "视频" in type_lower:
        return "video"
    if "emoji" in type_lower or "[表情]" in content:
        return "emoji"
    if "file" in type_lower or "文件" in type_lower:
        return "file"
    return "text"


def _detect_msg_type_from_html(elem) -> str:
    """从HTML元素检测消息类型"""
    # 检查是否有图片标签
    if elem.find("img"):
        img_src = elem.find("img").get("src", "")
        if "emoji" in img_src.lower():
            return "emoji"
        return "image"
    # 检查是否有语音标签
    if elem.find("audio") or elem.find("voice"):
        return "voice"
    return "text"


def _parse_timestamp(ts_str: str) -> str:
    """解析时间戳为ISO格式"""
    ts_str = ts_str.strip()
    if not ts_str or ts_str == "nan":
        return datetime.now().isoformat()
    
    # 尝试常见格式
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y年%m月%d日 %H:%M:%S",
        "%m/%d/%Y %H:%M:%S",
    ]
    
    for fmt in formats:
        try:
            dt = datetime.strptime(ts_str, fmt)
            return dt.isoformat()
        except ValueError:
            continue
    
    # 无法解析，返回当前时间
    return datetime.now().isoformat()


def save_conversation(conv: Conversation, output_path: str):
    """保存对话数据为JSON文件"""
    data = {
        "participant_a": conv.participant_a,
        "participant_b": conv.participant_b,
        "messages": [asdict(m) for m in conv.messages]
    }
    
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_conversation(input_path: str) -> Conversation:
    """从JSON文件加载对话数据"""
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    messages = [Message(**m) for m in data["messages"]]
    return Conversation(
        participant_a=data["participant_a"],
        participant_b=data["participant_b"],
        messages=messages
    )


def auto_detect_format(file_path: str) -> Literal["csv", "html"]:
    """自动检测文件格式"""
    ext = Path(file_path).suffix.lower()
    if ext == ".csv":
        return "csv"
    elif ext in [".html", ".htm"]:
        return "html"
    else:
        # 读取文件头部判断
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            header = f.read(1024)
            if "<html" in header.lower() or "<!doctype" in header.lower():
                return "html"
        return "csv"  # 默认按CSV处理


def parse_file(
    file_path: str,
    a_name: str = "我",
    b_name: str = "B",
    output_path: Optional[str] = None,
) -> Conversation:
    """
    自动检测格式并解析聊天记录文件
    
    Args:
        file_path: 聊天记录文件路径
        a_name: A的名称
        b_name: B的名称
        output_path: 输出JSON文件路径（可选）
    
    Returns:
        Conversation 对象
    """
    fmt = auto_detect_format(file_path)
    
    if fmt == "csv":
        conv = parse_csv(file_path, a_name, b_name)
    else:
        conv = parse_html(file_path, a_name, b_name)
    
    if output_path:
        save_conversation(conv, output_path)
    
    return conv


if __name__ == "__main__":
    # 测试代码
    import sys
    if len(sys.argv) >= 2:
        file_path = sys.argv[1]
        a_name = sys.argv[2] if len(sys.argv) > 2 else "我"
        b_name = sys.argv[3] if len(sys.argv) > 3 else "B"
        output = sys.argv[4] if len(sys.argv) > 4 else "data/processed/conversations.json"
        
        conv = parse_file(file_path, a_name, b_name, output)
        print(f"解析完成：{len(conv.messages)} 条消息")
        print(f"A: {conv.participant_a}, B: {conv.participant_b}")
        print(f"时间范围: {conv.messages[0].timestamp} ~ {conv.messages[-1].timestamp}")
    else:
        print("用法: python parser.py <file_path> [a_name] [b_name] [output_path]")
