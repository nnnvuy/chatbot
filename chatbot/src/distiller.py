"""
关系与性格蒸馏器（最核心模块）

对A和B的全部历史对话进行深度分析，蒸馏出：
1. A的性格特质、沟通风格、情绪表达方式
2. A与B的关系模式（亲密动态、争吵模式、甜蜜模式）
3. B的性格、喜好、让B开心的触发点
4. A主动发起对话的规律

输出：DistillationProfile（蒸馏后的完整画像）
"""

import json
import re
from dataclasses import dataclass, asdict
from typing import Optional
from pathlib import Path

from openai import OpenAI
import yaml


@dataclass
class DistillationProfile:
    """蒸馏后的完整关系画像"""
    # A的性格特质
    a_personality: str
    a_communication_style: str
    a_emotional_expression: str
    
    # A与B的关系模式
    relationship_dynamics: str
    intimacy_level: str
    conflict_patterns: list
    sweet_memories_topics: list
    
    # B的画像
    b_personality: str
    b_preferences: list
    b_happiness_triggers: list
    b_communication_preference: str
    
    # 主动发起习惯
    initiation_patterns: str
    typical_opening_topics: list


def _load_config(config_path: str = "config.yaml") -> dict:
    """加载配置文件"""
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _get_deepseek_client(config: dict) -> OpenAI:
    """获取Deepseek API客户端"""
    return OpenAI(
        api_key=config["deepseek"]["api_key"],
        base_url=config["deepseek"]["base_url"]
    )


def _call_deepseek(client: OpenAI, config: dict, messages: list, temperature: float = 0.3) -> str:
    """调用Deepseek API"""
    response = client.chat.completions.create(
        model=config["deepseek"]["model"],
        messages=messages,
        temperature=temperature,
        max_tokens=config["deepseek"].get("max_tokens", 2000)
    )
    return response.choices[0].message.content


def _format_conversations_for_prompt(messages: list, max_messages: int = 2000) -> str:
    """
    将对话格式化为Prompt可用的文本
    取最近max_messages条消息，保证不超过token限制
    """
    recent = messages[-max_messages:] if len(messages) > max_messages else messages
    
    lines = []
    for msg in recent:
        sender = msg.get("sender", "?")
        content = msg.get("content", "")
        timestamp = msg.get("timestamp", "")[:16]
        lines.append(f"[{timestamp}] {sender}: {content}")
    
    return "\n".join(lines)


def _extract_structured_info(client: OpenAI, config: dict, conversations_text: str) -> dict:
    """
    第一次调用：结构化信息提取
    从对话中提取结构化信息（JSON格式）
    """
    # 注意：f-string中用{{表示{，用}}表示}
    prompt = f"""你是一位资深的关系心理学专家。请仔细分析以下A和B的对话记录，提取结构化信息。

对话记录：
{conversations_text}

请严格按照以下JSON格式输出（不要输出任何其他内容）：

```json
{{
  "a_character_traits": ["A的性格特质列表，如：温柔、幽默、理性等"],
  "a_communication_style": "A的沟通风格描述（200字以内）",
  "a_emotional_expression": "A的情绪表达方式描述（200字以内）",
  "relationship_dynamics": "A与B的关系动态描述（300字以内）",
  "intimacy_level": "亲密程度描述（100字以内）",
  "conflict_patterns": ["争吵时的模式列表"],
  "sweet_memories_topics": ["甜蜜话题类型列表"],
  "b_preferences": ["B的喜好列表"],
  "b_happiness_triggers": ["让B开心的触发点列表"],
  "b_communication_preference": "B喜欢的沟通方式描述（100字以内）",
  "initiation_patterns": "A主动发起对话的规律描述（200字以内）",
  "typical_opening_topics": ["A常用的开场话题列表"]
}}
```

只输出JSON，不要有任何解释。"""

    messages = [
        {"role": "system", "content": "你是一位关系心理学专家，擅长从对话中分析人际关系。"},
        {"role": "user", "content": prompt}
    ]
    
    response_text = _call_deepseek(client, config, messages, temperature=0.2)
    
    # 提取JSON
    json_match = re.search(r'```json\s*(.*?)\s*```', response_text, re.DOTALL)
    if json_match:
        json_str = json_match.group(1)
    else:
        json_str = response_text.strip()
    
    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        json_str = json_str.replace("'", '"')
        return json.loads(json_str)


def _generate_descriptions(client: OpenAI, config: dict, structured_info: dict, b_profile: str = "") -> dict:
    """
    第二次调用：生成自然语言描述
    将结构化信息转换为用于Prompt的自然语言描述
    """
    structured_text = json.dumps(structured_info, ensure_ascii=False, indent=2)
    
    b_profile_section = f"\n\nB的背景信息（用户手动补充）：\n{b_profile}" if b_profile else ""
    
    prompt = f"""基于以下结构化信息，生成详细的自然语言描述，用于指导AI模仿A的行为和说话风格。

结构化信息：
{structured_text}{b_profile_section}

请生成以下三个描述（每个500字左右），用于构建AI的Prompt：

1. **a_personality**: A的性格描述（500字）
2. **relationship_description**: A与B的关系描述（500字）
3. **happiness_strategy**: 让B开心的策略描述（500字）

请严格按照以下格式输出（不要输出任何其他内容）：

===a_personality===
（A的性格描述，500字）

===relationship_description===
（A与B的关系描述，500字）

===happiness_strategy===
（让B开心的策略描述，500字）"""

    messages = [
        {"role": "system", "content": "你是一位关系心理学专家，擅长将结构化信息转化为生动的人物描述。"},
        {"role": "user", "content": prompt}
    ]
    
    response_text = _call_deepseek(client, config, messages, temperature=0.3)
    
    # 解析输出
    result = {}
    
    match = re.search(r'===a_personality===\s*(.*?)\s*===relationship_description===', response_text, re.DOTALL)
    if match:
        result["a_personality"] = match.group(1).strip()
    
    match = re.search(r'===relationship_description===\s*(.*?)\s*===happiness_strategy===', response_text, re.DOTALL)
    if match:
        result["relationship_description"] = match.group(1).strip()
    
    match = re.search(r'===happiness_strategy===\s*(.*?)$', response_text, re.DOTALL)
    if match:
        result["happiness_strategy"] = match.group(1).strip()
    
    return result


def distill(
    conversations_path: str,
    config_path: str = "config.yaml",
    b_profile_path: Optional[str] = None,
    output_path: Optional[str] = None,
    batch_size: int = 5000,
) -> DistillationProfile:
    """
    蒸馏入口函数：对对话记录进行深度分析，生成DistillationProfile
    """
    config = _load_config(config_path)
    client = _get_deepseek_client(config)
    
    with open(conversations_path, "r", encoding="utf-8") as f:
        conv_data = json.load(f)
    
    messages = conv_data["messages"]
    total_messages = len(messages)
    print(f"[蒸馏] 开始蒸馏，共 {total_messages} 条消息")
    
    b_profile = ""
    if b_profile_path and Path(b_profile_path).exists():
        with open(b_profile_path, "r", encoding="utf-8") as f:
            b_profile = f.read().strip()
        print(f"[蒸馏] 已加载B的背景信息（{len(b_profile)}字符）")
    
    if total_messages > batch_size:
        n = len(messages)
        sample_indices = list(range(0, n//5)) + list(range(n//5, 4*n//5, max(1, 4*n//5//batch_size))) + list(range(4*n//5, n))
        sampled_messages = [messages[i] for i in sample_indices[:batch_size]]
        print(f"[蒸馏] 消息过多，已采样 {len(sampled_messages)} 条进行处理")
    else:
        sampled_messages = messages
    
    conversations_text = _format_conversations_for_prompt(sampled_messages, max_messages=2000)
    
    print("[蒸馏] 第一步：结构化信息提取...")
    structured_info = _extract_structured_info(client, config, conversations_text)
    print(f"[蒸馏] 结构化信息提取完成，共 {len(structured_info)} 个字段")
    
    print("[蒸馏] 第二步：生成自然语言描述...")
    descriptions = _generate_descriptions(client, config, structured_info, b_profile)
    print(f"[蒸馏] 自然语言描述生成完成，共 {len(descriptions)} 个描述")
    
    profile = DistillationProfile(
        a_personality=descriptions.get("a_personality", structured_info.get("a_communication_style", "")),
        a_communication_style=structured_info.get("a_communication_style", ""),
        a_emotional_expression=structured_info.get("a_emotional_expression", ""),
        relationship_dynamics=descriptions.get("relationship_description", structured_info.get("relationship_dynamics", "")),
        intimacy_level=structured_info.get("intimacy_level", ""),
        conflict_patterns=structured_info.get("conflict_patterns", []),
        sweet_memories_topics=structured_info.get("sweet_memories_topics", []),
        b_personality=structured_info.get("b_communication_preference", ""),
        b_preferences=structured_info.get("b_preferences", []),
        b_happiness_triggers=structured_info.get("b_happiness_triggers", []),
        b_communication_preference=structured_info.get("b_communication_preference", ""),
        initiation_patterns=structured_info.get("initiation_patterns", ""),
        typical_opening_topics=structured_info.get("typical_opening_topics", [])
    )
    
    if output_path:
        save_profile(profile, output_path)
        print(f"[蒸馏] 蒸馏结果已保存到：{output_path}")
    
    return profile


def save_profile(profile: DistillationProfile, output_path: str):
    """保存DistillationProfile为JSON文件"""
    data = asdict(profile)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_profile(input_path: str) -> DistillationProfile:
    """从JSON文件加载DistillationProfile"""
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return DistillationProfile(**data)


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2:
        conversations_path = sys.argv[1]
        b_profile_path = sys.argv[2] if len(sys.argv) > 2 else None
        output_path = sys.argv[3] if len(sys.argv) > 3 else "data/processed/distillation.json"
        
        profile = distill(conversations_path, b_profile_path=b_profile_path, output_path=output_path)
        print("\n=== 蒸馏结果预览 ===")
        print(f"A的性格：{profile.a_personality[:100]}...")
        print(f"关系动态：{profile.relationship_dynamics[:100]}...")
        print(f"让B开心：{profile.b_happiness_triggers}")
    else:
        print("用法: python distiller.py <conversations.json> [b_profile.txt] [output.json]")
