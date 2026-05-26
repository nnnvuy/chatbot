"""
WeChatFerry 消息处理器

通过WeChatFerry框架监听微信消息并自动回复/主动发送。
核心功能：
1. 监听B的消息 → 自动回复
2. 后台循环 → 判断主动发起 → 发送消息
3. 避免"回复风暴"：回复后冷却、主动发起后冷却
"""

import time
import threading
import logging
from typing import Optional, Callable
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# WeChatFerry导入（可选，如果没有安装则模拟模式）
try:
    from wcferry import Wcf
    WCF_AVAILABLE = True
except ImportError:
    WCF_AVAILABLE = False
    logger.warning("WeChatFerry未安装，将使用模拟模式")


class WcHandler:
    """
    WeChatFerry消息处理器
    
    职责：
    - 连接WeChatFerry，监听微信消息
    - 收到B的消息时，调用callback生成回复并发送
    - 后台循环检查是否应该主动发起对话
    """
    
    def __init__(
        self,
        target_name: str,           # 目标人物微信名
        target_wxid: str = "",      # 目标人物微信ID（可选）
        on_message_callback: Optional[Callable] = None,  # 收到消息时的回调（生成回复）
        on_initiate_callback: Optional[Callable] = None,  # 主动发起时的回调（生成话题）
        check_interval: int = 300,   # 主动发起检查间隔（秒）
        cooldown_reply: int = 300,   # 回复后冷却（秒）
        cooldown_initiate: int = 3600, # 主动发起后冷却（秒）
        simulate_mode: bool = False,  # 模拟模式（不连接微信，用于测试）
    ):
        self.target_name = target_name
        self.target_wxid = target_wxid
        self.on_message_callback = on_message_callback
        self.on_initiate_callback = on_initiate_callback
        self.check_interval = check_interval
        self.cooldown_reply = cooldown_reply
        self.cooldown_initiate = cooldown_initiate
        self.simulate_mode = simulate_mode or not WCF_AVAILABLE
        
        # WeChatFerry客户端
        self.wcf = None
        
        # 状态
        self.running = False
        self.last_reply_time: float = 0
        self.last_initiate_time: float = 0
        self.last_check_time: float = 0
        self.recent_messages: list = []  # 最近消息缓存
        
        # 后台线程
        self._check_thread = None
    
    def start(self):
        """启动消息监听"""
        if self.simulate_mode:
            logger.info("[WcHandler] 模拟模式启动，不连接微信")
            self.running = True
            self._start_check_thread()
            return
        
        # 连接WeChatFerry
        try:
            self.wcf = Wcf()
            self.wcf.enable_receiving_msg()
            logger.info("[WcHandler] WeChatFerry连接成功")
        except Exception as e:
            logger.error(f"[WcHandler] WeChatFerry连接失败：{e}，切换到模拟模式")
            self.simulate_mode = True
        
        self.running = True
        
        # 启动消息监听（在新线程）
        if not self.simulate_mode:
            threading.Thread(target=self._message_loop, daemon=True).start()
        
        # 启动主动发起检查线程
        self._start_check_thread()
        
        logger.info(f"[WcHandler] 启动完成，监听目标：{self.target_name}")
    
    def stop(self):
        """停止消息监听"""
        self.running = False
        if self.wcf:
            try:
                self.wcf.disable_receiving_msg()
                self.wcf.destroy()
            except:
                pass
        logger.info("[WcHandler] 已停止")
    
    def _message_loop(self):
        """消息监听循环（WeChatFerry回调模式）"""
        if not self.wcf:
            return
        
        @self.wcf.on_message
        def on_message(msg):
            try:
                self._handle_message(msg)
            except Exception as e:
                logger.error(f"[WcHandler] 处理消息失败：{e}")
        
        # 保持线程运行
        while self.running:
            time.sleep(1)
    
    def _handle_message(self, msg):
        """
        处理收到的消息
        msg对象结构（WeChatFerry）：
        - sender: 发送者wxid
        - content: 消息内容
        - roomid: 群ID（单聊为None）
        """
        sender_wxid = getattr(msg, 'sender', '')
        content = getattr(msg, 'content', '')
        roomid = getattr(msg, 'roomid', None)
        
        # 只处理单聊（非群消息）且发送者是目标人物
        if roomid:  # 群消息，跳过
            return
        
        # 检查是否是目标人物（通过wxid或昵称匹配）
        if self.target_wxid and sender_wxid != self.target_wxid:
            return
        
        # 更新最近消息缓存
        self.recent_messages.append({
            "sender": "B",
            "content": content,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        })
        # 只保留最近100条
        if len(self.recent_messages) > 100:
            self.recent_messages = self.recent_messages[-100:]
        
        logger.info(f"[WcHandler] 收到B的消息：{content[:50]}...")
        
        # 冷却检查：回复后冷却期内不回复
        if (time.time() - self.last_reply_time) < self.cooldown_reply:
            logger.info("[WcHandler] 冷却期内，不回复")
            return
        
        # 调用回调生成回复
        if self.on_message_callback:
            try:
                reply = self.on_message_callback(content, self.recent_messages)
                if reply:
                    self._send_message(reply, sender_wxid)
                    self.last_reply_time = time.time()
                    logger.info(f"[WcHandler] 已回复：{reply[:50]}...")
            except Exception as e:
                logger.error(f"[WcHandler] 生成回复失败：{e}")
    
    def _start_check_thread(self):
        """启动主动发起检查线程"""
        def check_loop():
            while self.running:
                try:
                    if self.on_initiate_callback:
                        should, topic = self.on_initiate_callback(self.recent_messages)
                        if should and topic:
                            # 发送主动发起的消息
                            target = self.target_wxid or self.target_name
                            self._send_message(topic, target)
                            self.last_initiate_time = time.time()
                            logger.info(f"[WcHandler] 主动发起：{topic[:50]}...")
                except Exception as e:
                    logger.error(f"[WcHandler] 主动发起检查失败：{e}")
                
                time.sleep(self.check_interval)
        
        self._check_thread = threading.Thread(target=check_loop, daemon=True)
        self._check_thread.start()
    
    def _send_message(self, content: str, target: str):
        """发送消息"""
        if self.simulate_mode:
            logger.info(f"[WcHandler][模拟] 发送消息给 {target}：{content}")
            return
        
        if not self.wcf:
            logger.error("[WcHandler] wcf客户端未初始化，无法发送")
            return
        
        try:
            # WeChatFerry发送文本消息
            self.wcf.send_text(content, target)
            logger.info(f"[WcHandler] 消息已发送")
        except Exception as e:
            logger.error(f"[WcHandler] 发送消息失败：{e}")
    
    def send_message(self, content: str, target_wxid: str = None):
        """手动发送消息（供外部调用）"""
        target = target_wxid or self.target_wxid or self.target_name
        self._send_message(content, target)
    
    def get_target_wxid(self) -> str:
        """获取目标人物的wxid（通过昵称搜索）"""
        if self.target_wxid:
            return self.target_wxid
        
        if self.simulate_mode or not self.wcf:
            return ""
        
        try:
            # 通过WeChatFerry搜索联系人
            contacts = self.wcf.get_contacts()
            for contact in contacts:
                if contact.get('name') == self.target_name:
                    self.target_wxid = contact.get('wxid', '')
                    logger.info(f"[WcHandler] 找到目标人物wxid：{self.target_wxid}")
                    return self.target_wxid
        except Exception as e:
            logger.error(f"[WcHandler] 获取wxid失败：{e}")
        
        return ""


class SimulatedWcHandler:
    """
    模拟版WcHandler（用于测试和开发，不依赖WeChatFerry）
    提供相同的接口，但在终端模拟微信交互
    """
    
    def __init__(
        self,
        target_name: str,
        on_message_callback: Optional[Callable] = None,
        on_initiate_callback: Optional[Callable] = None,
        check_interval: int = 30,  # 测试时缩短间隔
    ):
        self.target_name = target_name
        self.on_message_callback = on_message_callback
        self.on_initiate_callback = on_initiate_callback
        self.check_interval = check_interval
        
        self.running = False
        self.last_reply_time: float = 0
        self.last_initiate_time: float = 0
        self.recent_messages: list = []
        self._check_thread = None
    
    def start(self):
        """启动模拟交互（命令行模式）"""
        self.running = True
        self._start_check_thread()
        
        print(f"\n{'='*50}")
        print(f"模拟微信交互模式")
        print(f"目标人物：{self.target_name}")
        print(f"输入 'quit' 退出，输入 'B:消息内容' 模拟B发消息")
        print(f"{'='*50}\n")
        
        # 主循环：接收用户输入
        while self.running:
            try:
                user_input = input(f"[{self.target_name}]: ")
                if user_input.lower() in ['quit', 'exit', 'q']:
                    self.stop()
                    break
                
                # 解析输入：B:消息内容 或 直接消息内容
                if user_input.startswith("B:"):
                    b_message = user_input[2:].strip()
                else:
                    b_message = user_input
                
                # 模拟收到B的消息
                self.recent_messages.append({
                    "sender": "B",
                    "content": b_message,
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
                })
                
                # 调用回调生成回复
                if self.on_message_callback:
                    print(f"[AI思考中...]")
                    reply = self.on_message_callback(b_message, self.recent_messages)
                    if reply:
                        print(f"[A风格回复]: {reply}")
                        self.last_reply_time = time.time()
                        
                        # 更新最近消息
                        self.recent_messages.append({
                            "sender": "A",
                            "content": reply,
                            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
                        })
            
            except KeyboardInterrupt:
                self.stop()
                break
            except Exception as e:
                print(f"错误：{e}")
    
    def stop(self):
        """停止"""
        self.running = False
        print("\n已停止模拟模式")
    
    def _start_check_thread(self):
        """启动主动发起检查线程（模拟）"""
        def check_loop():
            while self.running:
                try:
                    if self.on_initiate_callback:
                        should, topic = self.on_initiate_callback(self.recent_messages)
                        if should and topic:
                            print(f"\n[AI主动发起]: {topic}")
                            print("(Y确认发送 / N跳过 / 直接回车查看): ", end="")
                            # 这里简化：直接打印，不等待用户输入（避免阻塞）
                            self.last_initiate_time = time.time()
                except Exception as e:
                    pass
                
                time.sleep(self.check_interval)
        
        self._check_thread = threading.Thread(target=check_loop, daemon=True)
        self._check_thread.start()
    
    def send_message(self, content: str, target_wxid: str = None):
        """模拟发送消息"""
        print(f"[模拟发送] {content}")


if __name__ == "__main__":
    # 测试模拟模式
    import sys
    
    print("=== 测试模拟WcHandler ===")
    
    def mock_on_message(content, recent):
        """模拟生成回复"""
        return f"[模拟回复] 收到你的消息：「{content}」，这是AI生成的A风格回复～"
    
    def mock_on_initiate(recent):
        """模拟主动发起判断"""
        # 简单规则：每60秒检查一次，如果最近消息少于3条就主动
        if len(recent) < 3:
            return True, "在干嘛呢？"
        return False, ""
    
    handler = SimulatedWcHandler(
        target_name="B",
        on_message_callback=mock_on_message,
        on_initiate_callback=mock_on_initiate,
        check_interval=10,  # 测试用短时间
    )
    
    try:
        handler.start()
    except KeyboardInterrupt:
        handler.stop()
