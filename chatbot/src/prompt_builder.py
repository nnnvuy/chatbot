"""
Prompt构建器（升级版）

负责组装两种场景的Prompt：
1. 回复B的消息（被动回复场景）
2. 主动发起对话（主动发起场景）

核心：将DistillationProfile中的信息嵌入Prompt，让Deepseek生成符合A风格的回复。
支持记忆注入和风格参数微调。
"""

import json
from pathlib import Path
from typing import Optional
from src.distiller import DistillationProfile


def _load_style_settings(style_path: str = "data/style_settings.json") -> dict:
    """加载风格设置"""
    default = {
        "reply_length": "medium",
        "emoji_usage": "moderate",
        "formality": "casual",
        "initiative_level": "balanced",
        "warmth_level": "warm",
        "humor_level": "moderate",
        "custom_instructions": "",
    }
    try:
        if Path(style_path).exists():
            with open(style_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                default.update(loaded)
    except Exception:
        pass
    return default


def _build_style_instructions(style: dict) -> str:
    """根据风格设置生成Prompt指令"""

    reply_length_map = {
        "short": "回复要简短精炼，通常1-2句话就行，像真实聊天一样直接",
        "medium": "回复长度适中，2-3句话，既能表达清楚又不啰嗦",
        "long": "回复可以稍微长一些，3-5句话，详细表达你的想法和关心",
    }

    emoji_map = {
        "none": "不要使用任何表情符号和emoji",
        "low": "尽量少用表情符号，偶尔用一下就好",
        "moderate": "适度使用表情符号和语气词，让对话自然生动",
        "high": "多用表情符号和emoji，让你的回复更有活力",
    }

    formality_map = {
        "casual": "说话非常随意自然，就像跟好友聊天，用口语化的表达",
        "normal": "用日常的说话方式，不太随意也不太正式",
        "slightly_formal": "说话稍微注意一点，但也不用太正式",
    }

    warmth_map = {
        "cool": "保持冷静克制，不要太黏人",
        "warm": "温柔体贴，让B感受到你的关心",
        "very_warm": "非常热情甜蜜，大方表达爱意和想念",
    }

    humor_map = {
        "none": "回复偏认真，不需要刻意搞笑",
        "low": "偶尔可以开个小玩笑",
        "moderate": "适度加入幽默元素，让对话轻松有趣",
        "high": "尽量发挥幽默感，让B开心",
    }

    initiative_map = {
        "reactive": "你偏向被动回应，等B先说话再回复",
        "balanced": "你保持适度主动，有时会主动关心B",
        "proactive": "你非常主动，经常主动关心B、分享日常",
    }

    instructions = []
    instructions.append(f"- 回复长度：{reply_length_map.get(style.get('reply_length', 'medium'), reply_length_map['medium'])}")
    instructions.append(f"- 表情使用：{emoji_map.get(style.get('emoji_usage', 'moderate'), emoji_map['moderate'])}")
    instructions.append(f"- 说话方式：{formality_map.get(style.get('formality', 'casual'), formality_map['casual'])}")
    instructions.append(f"- 温柔程度：{warmth_map.get(style.get('warmth_level', 'warm'), warmth_map['warm'])}")
    instructions.append(f"- 幽默程度：{humor_map.get(style.get('humor_level', 'moderate'), humor_map['moderate'])}")
    instructions.append(f"- 主动程度：{initiative_map.get(style.get('initiative_level', 'balanced'), initiative_map['balanced'])}")

    custom = style.get("custom_instructions", "").strip()
    if custom:
        instructions.append(f"- 额外要求：{custom}")

    return "\n".join(instructions)


def _format_history(messages: list, max_turns: int = 30) -> str:
    """
    将最近对话格式化为历史上下文
    取最近max_turns轮对话
    """
    if not messages:
        return "（无历史对话）"
    
    # 取最近的消息
    recent = messages[-max_turns:] if len(messages) > max_turns else messages
    
    lines = []
    for msg in recent:
        sender = msg.get("sender", "?")
        content = msg.get("content", "")
        lines.append(f"{sender}: {content}")
    
    return "\n".join(lines)


def _load_memories(db_path: str = "data/memory.db") -> str:
    """从记忆库加载重要记忆文本"""
    try:
        from src.memory_store import MemoryStore
        store = MemoryStore(db_path)
        return store.get_memories_formatted()
    except Exception:
        return ""


def build_reply_prompt(
    profile: DistillationProfile,
    recent_messages: list,
    current_message: str,
    a_name: str = "A",
    b_name: str = "B",
    style_path: str = "data/style_settings.json",
    memory_db: str = "data/memory.db",
) -> list:
    """
    构建"回复B消息"场景的Prompt（OpenAI格式）
    
    Args:
        profile: 蒸馏后的关系画像
        recent_messages: 最近对话消息列表
        current_message: B当前发的消息
        a_name: A的名称
        b_name: B的名称
        style_path: 风格设置文件路径
        memory_db: 记忆数据库路径
    
    Returns:
        OpenAI API格式的messages列表
    """
    history_text = _format_history(recent_messages, max_turns=30)
    style = _load_style_settings(style_path)
    style_instructions = _build_style_instructions(style)
    memories_text = _load_memories(memory_db)
    
    # 构建记忆部分（如果有）
    memory_section = f"\n## {a_name}应该记住的关于{b_name}的重要事情\n{memories_text}" if memories_text and "暂无重要记忆" not in memories_text else ""
    
    system_prompt = f"""你是{a_name}，正在和你的伴侣{b_name}聊天。

## ⚠️ 称呼规则（极其重要！）
- 你的名字叫"{a_name}"，{b_name}的名字叫"{b_name}"
- 你永远只用"{b_name}"来称呼和叫{b_name}
- 绝对不要用"{a_name}"来称呼{b_name}！"{a_name}"是你自己的名字，不是{b_name}的称呼

## 你的性格
{profile.a_personality}

## 你和{b_name}的关系
{profile.relationship_dynamics}

## 让{b_name}开心的方式
{_format_list(profile.b_happiness_triggers)}

## 你的沟通风格
{profile.a_communication_style}
{memory_section}

## 当前对话上下文
{history_text}

## 回复风格要求
{style_instructions}

## 任务
{b_name}刚说了上面最后一条消息。请以你的身份和风格回复{b_name}。
要求：
1. 回复要自然、有感情，让{b_name}感受到你的关心
2. 严格保持你的说话风格和性格特点
3. 如果有重要记忆中提到相关的事情，可以自然地提及
4. 只输出回复内容，不要有任何解释或前缀
5. 严格遵守上面的风格要求
6. 再次强调：只叫{b_name}为"{b_name}"，绝不要叫"{a_name}"！"""

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"{b_name}说：{current_message}"}
    ]
    
    return messages


def build_initiation_prompt(
    profile: DistillationProfile,
    recent_messages: list,
    current_time: str,
    hours_since_last: float,
    a_name: str = "A",
    b_name: str = "B",
    style_path: str = "data/style_settings.json",
    memory_db: str = "data/memory.db",
) -> list:
    """
    构建"主动发起对话"场景的Prompt（OpenAI格式）
    
    Args:
        profile: 蒸馏后的关系画像
        recent_messages: 最近对话消息列表
        current_time: 当前时间描述
        hours_since_last: 距离上次对话的小时数
        a_name: A的名称
        b_name: B的名称
        style_path: 风格设置文件路径
        memory_db: 记忆数据库路径
    
    Returns:
        OpenAI API格式的messages列表
    """
    history_text = _format_history(recent_messages, max_turns=20)
    style = _load_style_settings(style_path)
    style_instructions = _build_style_instructions(style)
    memories_text = _load_memories(memory_db)
    
    memory_section = f"\n## {a_name}应该记住的关于{b_name}的重要事情\n{memories_text}" if memories_text and "暂无重要记忆" not in memories_text else ""
    
    system_prompt = f"""你是{a_name}，你想主动给你的伴侣{b_name}发一条消息开启对话。

## ⚠️ 称呼规则（极其重要！）
- 你的名字叫"{a_name}"，{b_name}的名字叫"{b_name}"
- 你永远只用"{b_name}"来称呼和叫{b_name}
- 绝对不要用"{a_name}"来称呼{b_name}！那是你自己的名字

## 你的性格
{profile.a_personality}

## 你和{b_name}的关系
{profile.relationship_dynamics}

## {b_name}喜欢的话题
{_format_list(profile.b_preferences)}
{memory_section}

## 你主动发起对话的习惯
{profile.initiation_patterns}

## 你常用的开场话题
{_format_list(profile.typical_opening_topics)}

## 当前场景
- 当前时间：{current_time}
- 距离上次对话：{hours_since_last}小时
- 最近对话上下文：
{history_text}

## 回复风格要求
{style_instructions}

## 任务
请生成一条{a_name}会发的、自然的开场消息。要求：
1. 要符合{a_name}的主动习惯和性格特点
2. 话题要自然，让{b_name}愿意回复
3. 如果有和重要记忆相关的话题，可以自然地提及
4. 不要生硬地打招呼，要有具体内容或情感
5. 只输出消息内容，不要有任何解释或前缀
6. 严格遵守上面的风格要求
7. 再次强调：只叫{b_name}为"{b_name}"，绝不要叫"{a_name}"！"""

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"请生成一条主动发给{b_name}的开场消息。"}
    ]
    
    return messages


def build_initiation_decision_prompt(
    profile: DistillationProfile,
    recent_messages: list,
    current_time: str,
    hours_since_last: float,
    b_last_message: str,
) -> list:
    """
    构建"是否主动发起对话"决策Prompt（轻量级，只做判断）
    
    Returns:
        OpenAI API格式的messages列表
    """
    history_text = _format_history(recent_messages, max_turns=10)
    
    system_prompt = f"""你是判断AI，负责判断A是否应该现在主动给B发消息。

## A主动发起对话的习惯
{profile.initiation_patterns}

## 当前状态
- 当前时间：{current_time}
- 距离上次对话：{hours_since_last}小时
- B的最后一条消息：{b_last_message}
- 最近对话：
{history_text}

## 任务
判断A是否应该现在主动给B发消息。请只回答JSON格式：
{{"should_initiate": true/false, "reason": "原因", "topic_type": "日常关心/分享/情感表达/破冰"}}"""

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": "是否应该主动发起对话？"}
    ]
    
    return messages


def _format_list(items: list) -> str:
    """将列表格式化为换行文本"""
    if not items:
        return "（无）"
    return "\n".join(f"- {item}" for item in items)


if __name__ == "__main__":
    # 测试代码
    from src.distiller import DistillationProfile
    
    # 创建一个测试profile
    test_profile = DistillationProfile(
        a_personality="你是一个温柔体贴的人，喜欢用轻松幽默的方式表达关心。",
        a_communication_style="你偏主动，喜欢用简短直接的方式表达。",
        a_emotional_expression="你表达情绪比较直接，开心时会用表情和语气词。",
        relationship_dynamics="你和B关系亲密，经常互相分享日常。",
        intimacy_level="非常亲密",
        conflict_patterns=["你会先道歉", "你会用撒娇和好"],
        sweet_memories_topics=["回忆过去", "规划未来"],
        b_personality="B喜欢被关心，喜欢幽默的对话。",
        b_preferences=["美食", "旅行", "被夸"],
        b_happiness_triggers=["你主动关心", "你说情话", "你送礼物"],
        b_communication_preference="B喜欢被主动关心，喜欢幽默对话。",
        initiation_patterns="你通常在晚上8-10点主动发消息，话题通常是关心对方或分享有趣的事。",
        typical_opening_topics=["在干嘛", "吃饭了吗", "今天怎么样"]
    )
    
    # 测试回复Prompt
    test_messages = [
        {"sender": "B", "content": "今天好累啊"},
        {"sender": "A", "content": "怎么了？工作上遇到什么事了吗"},
    ]
    
    prompt = build_reply_prompt(test_profile, test_messages, "工作有点烦，不想说了")
    print("=== 回复Prompt ===")
    print(prompt[0]["content"][:500], "...\n")
    
    # 测试主动发起Prompt
    prompt2 = build_initiation_prompt(test_profile, test_messages, "晚上9点", 3.5)
    print("=== 主动发起Prompt ===")
    print(prompt2[0]["content"][:500], "...")
