"""
主动发起对话决策器

负责判断"现在是否应该主动给B发消息"，并生成合适的话题。
考虑维度：时间、频率、对话状态、场景。
"""

import time
from datetime import datetime
from typing import Optional, Tuple
from src.distiller import DistillationProfile
from src.chat_client import ChatClient


class ConversationState:
    """对话状态（用于决策）"""
    
    def __init__(
        self,
        last_message_time: float,  # 上次消息的unix时间戳
        last_sender: str,           # 上次消息发送者 "A"或"B"
        last_message_content: str,   # 上次消息内容
        b_last_reply_time: Optional[float] = None,  # B最后回复的时间
        unread_count: int = 0,     # B的未读消息数
    ):
        self.last_message_time = last_message_time
        self.last_sender = last_sender
        self.last_message_content = last_message_content
        self.b_last_reply_time = b_last_reply_time
        self.unread_count = unread_count
    
    @property
    def hours_since_last(self) -> float:
        """距离上次消息的小时数"""
        return (time.time() - self.last_message_time) / 3600
    
    @property
    def current_time_desc(self) -> str:
        """当前时间描述"""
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
        return f"{period}（{hour}:{now.minute:02d}）"
    
    @property
    def is_b_not_responding(self) -> bool:
        """B是否已读不回（A发了消息但B没回）"""
        return self.last_sender == "A" and self.hours_since_last > 1
    
    @property
    def is_long_silence(self) -> bool:
        """是否是长时间沉默（超过6小时没对话）"""
        return self.hours_since_last > 6


class InitiationDecision:
    """主动发起决策结果"""
    
    def __init__(
        self,
        should_initiate: bool,
        reason: str = "",
        topic_type: str = "",  # 日常关心/分享/情感表达/破冰
        topic_content: str = "",  # 生成的话题内容（如果已生成）
    ):
        self.should_initiate = should_initiate
        self.reason = reason
        self.topic_type = topic_type
        self.topic_content = topic_content


class Initiator:
    """主动发起对话决策器"""
    
    def __init__(
        self,
        profile: DistillationProfile,
        chat_client: ChatClient,
        check_interval: int = 300,      # 检查间隔（秒）
        cooldown_after_reply: int = 300, # 回复后冷却（秒）
        cooldown_after_initiate: int = 3600, # 主动发起后冷却（秒）
    ):
        self.profile = profile
        self.chat_client = chat_client
        self.check_interval = check_interval
        self.cooldown_after_reply = cooldown_after_reply
        self.cooldown_after_initiate = cooldown_after_initiate
        
        # 状态追踪
        self.last_reply_time: float = 0       # 上次回复时间
        self.last_initiate_time: float = 0    # 上次主动发起时间
        self.last_check_time: float = 0       # 上次检查时间
    
    def should_check(self) -> bool:
        """是否应该进行检查（根据检查间隔）"""
        return (time.time() - self.last_check_time) >= self.check_interval
    
    def check_initiation(
        self,
        conv_state: ConversationState,
        recent_messages: list,
    ) -> InitiationDecision:
        """
        检查是否应该主动发起对话
        
        Args:
            conv_state: 当前对话状态
            recent_messages: 最近消息列表
        
        Returns:
            InitiationDecision
        """
        self.last_check_time = time.time()
        
        # 冷却检查：回复后冷却期内不主动
        if (time.time() - self.last_reply_time) < self.cooldown_after_reply:
            return InitiationDecision(False, "回复后冷却期内")
        
        # 冷却检查：主动发起后冷却期内不主动
        if (time.time() - self.last_initiate_time) < self.cooldown_after_initiate:
            return InitiationDecision(False, "主动发起后冷却期内")
        
        # 调用AI判断是否发起
        try:
            decision_dict = self.chat_client.decide_initiation(
                profile=self.profile,
                recent_messages=recent_messages,
                current_time=conv_state.current_time_desc,
                hours_since_last=conv_state.hours_since_last,
                b_last_message=conv_state.last_message_content,
            )
            
            should = decision_dict.get("should_initiate", False)
            reason = decision_dict.get("reason", "")
            topic_type = decision_dict.get("topic_type", "日常关心")
            
            return InitiationDecision(should, reason, topic_type)
        
        except Exception as e:
            print(f"[Initiator] 决策失败：{e}，使用规则判断")
            # 降级：使用简单规则判断
            return self._rule_based_decision(conv_state)
    
    def _rule_based_decision(self, conv_state: ConversationState) -> InitiationDecision:
        """基于规则的降级判断（AI调用失败时）"""
        # 规则1：B已读不回超过2小时，主动破冰
        if conv_state.is_b_not_responding and conv_state.hours_since_last > 2:
            return InitiationDecision(True, "B已读不回超过2小时，需要破冰", "破冰")
        
        # 规则2：长时间沉默（>12小时），主动关心
        if conv_state.is_long_silence and conv_state.hours_since_last > 12:
            return InitiationDecision(True, "长时间沉默，主动关心", "日常关心")
        
        # 规则3：早晨（7-9点）且超过8小时没对话，主动早安
        hour = datetime.now().hour
        if 7 <= hour <= 9 and conv_state.hours_since_last > 8:
            return InitiationDecision(True, "早晨时段，主动问候", "日常关心")
        
        # 规则4：晚上（20-23点）且超过4小时没对话，主动聊天
        if 20 <= hour <= 23 and conv_state.hours_since_last > 4:
            return InitiationDecision(True, "晚间时段，主动聊天", "日常关心")
        
        return InitiationDecision(False, "不符合主动发起条件")
    
    def generate_topic(
        self,
        conv_state: ConversationState,
        recent_messages: list,
        topic_type: str = "日常关心",
    ) -> str:
        """
        生成主动发起的话题内容
        
        Args:
            conv_state: 对话状态
            recent_messages: 最近消息
            topic_type: 话题类型
        
        Returns:
            话题内容文本
        """
        try:
            topic = self.chat_client.generate_initiation(
                profile=self.profile,
                recent_messages=recent_messages,
                current_time=conv_state.current_time_desc,
                hours_since_last=conv_state.hours_since_last,
                a_name="A",
                b_name="B",
            )
            
            # 更新主动发起时间
            self.last_initiate_time = time.time()
            
            return topic
        
        except Exception as e:
            print(f"[Initiator] 生成话题失败：{e}")
            return "在干嘛呢？"  # 降级默认话题
    
    def mark_replied(self):
        """标记已回复（用于冷却计时）"""
        self.last_reply_time = time.time()


if __name__ == "__main__":
    # 测试代码
    import sys
    from pathlib import Path
    
    # 加载profile
    distillation_path = "data/processed/distillation.json"
    if not Path(distillation_path).exists():
        print(f"请先运行蒸馏：python -m src.distiller {distillation_path}")
        sys.exit(1)
    
    from src.distiller import load_profile
    from src.chat_client import ChatClient
    
    profile = load_profile(distillation_path)
    client = ChatClient()
    initiator = Initiator(profile, client)
    
    # 模拟对话状态：B最后发了消息，已经过了3小时
    import time
    state = ConversationState(
        last_message_time=time.time() - 3 * 3600,
        last_sender="B",
        last_message_content="今天好累啊",
    )
    
    recent = [
        {"sender": "B", "content": "今天好累啊"},
    ]
    
    print("=== 测试主动发起决策 ===")
    decision = initiator.check_initiation(state, recent)
    print(f"是否发起：{decision.should_initiate}")
    print(f"原因：{decision.reason}")
    print(f"话题类型：{decision.topic_type}")
    
    if decision.should_initiate:
        print("\n=== 生成话题 ===")
        topic = initiator.generate_topic(state, recent, decision.topic_type)
        print(f"话题内容：{topic}")
