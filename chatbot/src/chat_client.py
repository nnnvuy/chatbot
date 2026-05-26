"""
Deepseek API 客户端

封装Deepseek API调用，支持流式输出和错误处理。
使用OpenAI SDK（Deepseek兼容OpenAI格式）。
"""

import time
import logging
from typing import Optional, Generator
from openai import OpenAI
from openai import APIError, RateLimitError, APITimeoutError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ChatClient:
    """Deepseek API客户端封装"""
    
    def __init__(self, config_path: str = "config.yaml"):
        """
        初始化ChatClient
        
        Args:
            config_path: 配置文件路径
        """
        import yaml
        with open(config_path, "r", encoding="utf-8") as f:
            self.config = yaml.safe_load(f)
        
        self.client = OpenAI(
            api_key=self.config["deepseek"]["api_key"],
            base_url=self.config["deepseek"]["base_url"]
        )
        self.model = self.config["deepseek"]["model"]
        self.max_tokens = self.config["deepseek"].get("max_tokens", 2000)
        self.temperature = self.config["deepseek"].get("temperature", 0.9)
    
    def chat(
        self,
        messages: list,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stream: bool = False,
    ):
        """
        调用Deepseek API进行对话
        
        Args:
            messages: OpenAI格式的messages列表
            temperature: 温度参数（覆盖默认值）
            max_tokens: 最大token数（覆盖默认值）
            stream: 是否流式输出
        
        Returns:
            如果stream=False: 完整回复文本
            如果stream=True: 生成器，逐块yield文本
        """
        kwargs = {
            "model": self.model,
            "messages": messages,
            "stream": stream,
            "temperature": temperature if temperature is not None else self.temperature,
            "max_tokens": max_tokens if max_tokens is not None else self.max_tokens,
        }
        
        if stream:
            return self._chat_stream(**kwargs)
        else:
            return self._chat_once(**kwargs)
    
    def _chat_once(self, **kwargs):
        """单次调用（非流式）"""
        last_error = None
        for attempt in range(3):  # 最多重试3次
            try:
                response = self.client.chat.completions.create(**kwargs)
                return response.choices[0].message.content
            except RateLimitError as e:
                wait_time = 2 ** attempt  # 指数退避
                logger.warning(f"Rate limit，{wait_time}秒后重试... (attempt {attempt+1}/3)")
                time.sleep(wait_time)
                last_error = e
            except APITimeoutError as e:
                wait_time = 2 ** attempt
                logger.warning(f"Timeout，{wait_time}秒后重试... (attempt {attempt+1}/3)")
                time.sleep(wait_time)
                last_error = e
            except APIError as e:
                wait_time = 2 ** attempt
                logger.warning(f"API Error: {e}，{wait_time}秒后重试... (attempt {attempt+1}/3)")
                time.sleep(wait_time)
                last_error = e
        
        raise last_error  # 重试全部失败，抛出异常
    
    def _chat_stream(self, **kwargs):
        """流式调用，逐块yield文本"""
        last_error = None
        for attempt in range(3):
            try:
                response = self.client.chat.completions.create(**kwargs)
                for chunk in response:
                    if chunk.choices[0].delta.content:
                        yield chunk.choices[0].delta.content
                return  # 成功完成，退出
            except (RateLimitError, APITimeoutError, APIError) as e:
                wait_time = 2 ** attempt
                logger.warning(f"Stream error: {e}，{wait_time}秒后重试... (attempt {attempt+1}/3)")
                time.sleep(wait_time)
                last_error = e
        
        raise last_error
    
    def chat_simple(
        self,
        system_prompt: str,
        user_message: str,
        temperature: Optional[float] = None,
    ) -> str:
        """
        简化版对话调用（单次）
        
        Args:
            system_prompt: 系统提示词
            user_message: 用户消息
            temperature: 温度参数
        
        Returns:
            回复文本
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ]
        return self.chat(messages, temperature=temperature, stream=False)
    
    def generate_reply(
        self,
        profile,  # DistillationProfile
        recent_messages: list,
        current_message: str,
        a_name: str = "A",
        b_name: str = "B",
        style_path: str = "data/style_settings.json",
        memory_db: str = "data/memory.db",
    ) -> str:
        """
        生成A风格的回复（封装版）
        
        Args:
            profile: DistillationProfile对象
            recent_messages: 最近对话
            current_message: B当前消息
            a_name: A的名称
            b_name: B的名称
            style_path: 风格设置文件路径
            memory_db: 记忆数据库路径
        
        Returns:
            A风格的回复文本
        """
        from src.prompt_builder import build_reply_prompt
        
        messages = build_reply_prompt(
            profile=profile,
            recent_messages=recent_messages,
            current_message=current_message,
            a_name=a_name,
            b_name=b_name,
            style_path=style_path,
            memory_db=memory_db,
        )
        
        return self.chat(messages, stream=False)
    
    def generate_initiation(
        self,
        profile,  # DistillationProfile
        recent_messages: list,
        current_time: str,
        hours_since_last: float,
        a_name: str = "A",
        b_name: str = "B",
    ) -> str:
        """
        生成主动发起对话的开场消息
        
        Args:
            profile: DistillationProfile对象
            recent_messages: 最近对话
            current_time: 当前时间描述
            hours_since_last: 距离上次对话小时数
            a_name: A的名称
            b_name: B的名称
        
        Returns:
            开场消息文本
        """
        from src.prompt_builder import build_initiation_prompt
        
        messages = build_initiation_prompt(
            profile=profile,
            recent_messages=recent_messages,
            current_time=current_time,
            hours_since_last=hours_since_last,
            a_name=a_name,
            b_name=b_name,
        )
        
        return self.chat(messages, stream=False)
    
    def decide_initiation(
        self,
        profile,  # DistillationProfile
        recent_messages: list,
        current_time: str,
        hours_since_last: float,
        b_last_message: str,
    ) -> dict:
        """
        判断是否应该主动发起对话
        
        Args:
            profile: DistillationProfile对象
            recent_messages: 最近对话
            current_time: 当前时间描述
            hours_since_last: 距离上次对话小时数
            b_last_message: B的最后一条消息
        
        Returns:
            字典：{"should_initiate": bool, "reason": str, "topic_type": str}
        """
        from src.prompt_builder import build_initiation_decision_prompt
        import json
        
        messages = build_initiation_decision_prompt(
            profile=profile,
            recent_messages=recent_messages,
            current_time=current_time,
            hours_since_last=hours_since_last,
            b_last_message=b_last_message,
        )
        
        response_text = self.chat(messages, stream=False, temperature=0.1)
        
        # 解析JSON响应
        try:
            # 尝试提取JSON
            import re
            json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
            if json_match:
                result = json.loads(json_match.group())
                return result
            else:
                # 解析失败，默认不发起
                return {"should_initiate": False, "reason": "解析失败", "topic_type": "日常关心"}
        except json.JSONDecodeError:
            return {"should_initiate": False, "reason": "JSON解析失败", "topic_type": "日常关心"}


if __name__ == "__main__":
    # 测试代码
    import sys
    from pathlib import Path
    
    # 检查config.yaml是否存在
    if not Path("config.yaml").exists():
        print("请先创建config.yaml并填入你的Deepseek API Key")
        print("示例：")
        print('deepseek:')
        print('  api_key: "your-api-key-here"')
        print('  model: "deepseek-chat"')
        sys.exit(1)
    
    client = ChatClient()
    
    # 测试简单对话
    print("=== 测试简单对话 ===")
    response = client.chat_simple(
        system_prompt="你是一个 helpful assistant。",
        user_message="你好，请介绍一下你自己。"
    )
    print(f"回复：{response}\n")
    
    # 测试生成回复（需要distillation.json）
    distillation_path = "data/processed/distillation.json"
    if Path(distillation_path).exists():
        from src.distiller import load_profile
        
        print("=== 测试生成A风格回复 ===")
        profile = load_profile(distillation_path)
        
        recent = [
            {"sender": "B", "content": "今天好累啊"},
            {"sender": "A", "content": "怎么了？工作上遇到什么事了吗"},
        ]
        
        reply = client.generate_reply(
            profile=profile,
            recent_messages=recent,
            current_message="工作有点烦，不想说了",
            a_name="A",
            b_name="B"
        )
        print(f"A风格回复：{reply}")
    else:
        print(f"（跳过风格回复测试，{distillation_path}不存在）")
