"""
主程序入口

提供两种运行模式：
1. distill 模式：蒸馏训练（解析聊天记录 → 分析风格 → 保存画像）
2. run 模式：自动运行（监听微信 → 自动回复/主动发起）

用法：
    python -m src.main distill --data data/raw/chat.csv --b-profile data/b_profile.txt
    python -m src.main run --distillation data/processed/distillation.json --target "B的微信名"
"""

import argparse
import sys
import logging
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)


def cmd_distill(args):
    """蒸馏模式：解析聊天记录，生成关系画像"""
    from src.parser import parse_file
    from src.distiller import distill
    
    print(f"\n{'='*60}")
    print(f"模式：蒸馏训练")
    print(f"{'='*60}\n")
    
    # Step1: 解析聊天记录
    print(f"[1/3] 解析聊天记录：{args.data}")
    print(f"  A名称：{args.a_name}")
    print(f"  B名称：{args.b_name}")
    
    conv = parse_file(
        file_path=args.data,
        a_name=args.a_name,
        b_name=args.b_name,
        output_path=args.conv_out
    )
    
    print(f"  >> 解析完成：{len(conv.messages)} 条消息")
    print(f"  时间范围：{conv.messages[0].timestamp[:10]} ~ {conv.messages[-1].timestamp[:10]}")
    print(f"  输出：{args.conv_out}")
    
    # Step2: 蒸馏分析
    print(f"\n[2/3] 蒸馏分析：生成关系画像...")
    profile = distill(
        conversations_path=args.conv_out,
        config_path=args.config,
        b_profile_path=args.b_profile,
        output_path=args.profile_out,
        batch_size=args.batch_size,
    )
    
    print(f"  >> 蒸馏完成")
    print(f"  A性格：{profile.a_personality[:80]}...")
    print(f"  B喜好：{', '.join(profile.b_preferences[:3])}")
    print(f"  输出：{args.profile_out}")
    
    # Step3: 完成
    print(f"\n[3/3] 完成！")
    print(f"\n下次运行自动模式：")
    print(f"  python -m src.main run --distillation {args.profile_out} --target \"{args.b_name}\"")
    print(f"\n或者先测试（模拟模式）：")
    print(f"  python -m src.main run --distillation {args.profile_out} --target \"{args.b_name}\" --simulate")
    print()


def cmd_run(args):
    """运行模式：监听微信，自动回复/主动发起"""
    from src.distiller import load_profile
    from src.chat_client import ChatClient
    from src.initiator import Initiator, ConversationState
    from src.wc_handler import SimulatedWcHandler
    
    print(f"\n{'='*60}")
    print(f"模式：自动运行")
    print(f"{'='*60}\n")
    
    # 加载关系画像
    print(f"[1/4] 加载关系画像：{args.distillation}")
    profile = load_profile(args.distillation)
    print(f"  >> A性格：{profile.a_personality[:60]}...")
    print(f"  >> B喜好：{', '.join(profile.b_preferences[:3])}")
    
    # 初始化ChatClient
    print(f"\n[2/4] 初始化Deepseek API客户端...")
    client = ChatClient(config_path=args.config)
    print(f"  >> 模型：{client.model}")
    
    # 初始化Initiator
    print(f"\n[3/4] 初始化主动发起决策器...")
    initiator = Initiator(
        profile=profile,
        chat_client=client,
        check_interval=args.check_interval,
        cooldown_after_reply=args.cooldown_reply,
        cooldown_after_initiate=args.cooldown_initiate,
    )
    print(f"  >> 检查间隔：{args.check_interval}秒")
    print(f"  >> 回复冷却：{args.cooldown_reply}秒")
    print(f"  >> 主动冷却：{args.cooldown_initiate}秒")
    
    # 定义回调函数
    def on_message_callback(b_message: str, recent_messages: list) -> str:
        """收到B消息时的回调：生成A风格回复"""
        try:
            reply = client.generate_reply(
                profile=profile,
                recent_messages=recent_messages,
                current_message=b_message,
                a_name=args.a_name,
                b_name=args.target,
            )
            return reply
        except Exception as e:
            logger.error(f"生成回复失败：{e}")
            return ""
    
    def on_initiate_callback(recent_messages: list) -> tuple:
        """主动发起检查回调：判断是否发起 + 生成话题"""
        try:
            # 构建对话状态
            last_sender = recent_messages[-1]["sender"] if recent_messages else "B"
            last_content = recent_messages[-1]["content"] if recent_messages else ""
            last_time = recent_messages[-1]["timestamp"] if recent_messages else ""
            
            # 解析时间戳
            try:
                import time
                last_ts = time.mktime(time.strptime(last_time[:19], "%Y-%m-%dT%H:%M:%S"))
            except:
                last_ts = time.time() - 3600
            
            state = ConversationState(
                last_message_time=last_ts,
                last_sender=last_sender,
                last_message_content=last_content,
            )
            
            # 判断是否发起
            decision = initiator.check_initiation(state, recent_messages)
            
            if decision.should_initiate:
                # 生成话题
                topic = initiator.generate_topic(state, recent_messages, decision.topic_type)
                return True, topic
            else:
                return False, ""
        
        except Exception as e:
            logger.error(f"主动发起检查失败：{e}")
            return False, ""
    
    # 启动WcHandler
    print(f"\n[4/4] 启动微信消息处理器...")
    
    if args.simulate:
        print(f"  >> 模拟模式（不连接微信，命令行交互）")
        print(f"  >> 目标人物：{args.target}")
        print(f"\n提示：输入 'B:消息' 模拟B发消息，输入 'quit' 退出\n")
        
        handler = SimulatedWcHandler(
            target_name=args.target,
            on_message_callback=on_message_callback,
            on_initiate_callback=on_initiate_callback,
            check_interval=max(10, args.check_interval // 10),  # 测试时缩短间隔
        )
    else:
        print(f"  >> 真实模式（连接WeChatFerry）")
        print(f"  >> 目标人物：{args.target}")
        print(f"  >> 真实模式暂未实现，请使用 --simulate")
        return
    
    try:
        handler.start()
    except KeyboardInterrupt:
        handler.stop()
        print("\n已退出")
    except Exception as e:
        logger.error(f"运行失败：{e}")
        print(f"\n运行失败：{e}")
        print(f"提示：请确保config.yaml中的API Key已正确配置")


def main():
    parser = argparse.ArgumentParser(
        description="情侣AI数字分身系统 - 基于Deepseek API的微信聊天风格模仿+自动回复"
    )
    
    subparsers = parser.add_subparsers(dest="command", help="运行模式")
    
    # ========== distill 命令 ==========
    distill_parser = subparsers.add_parser("distill", help="蒸馏训练：解析聊天记录，生成关系画像")
    distill_parser.add_argument("--data", "-d", required=True, help="聊天记录文件路径（CSV/HTML）")
    distill_parser.add_argument("--a-name", default="我", help="A的名称（默认：我）")
    distill_parser.add_argument("--b-name", default="B", help="B的名称（默认：B）")
    distill_parser.add_argument("--b-profile", help="B的背景信息文件路径（可选）")
    distill_parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    distill_parser.add_argument("--conv-out", default="data/processed/conversations.json", help="解析结果输出路径")
    distill_parser.add_argument("--profile-out", default="data/processed/distillation.json", help="关系画像输出路径")
    distill_parser.add_argument("--batch-size", type=int, default=5000, help="每次蒸馏处理的对话条数")
    
    # ========== run 命令 ==========
    run_parser = subparsers.add_parser("run", help="自动运行：监听微信，自动回复/主动发起")
    run_parser.add_argument("--distillation", "-d", required=True, help="关系画像文件路径")
    run_parser.add_argument("--target", "-t", required=True, help="目标人物微信名")
    run_parser.add_argument("--a-name", default="A", help="A的名称（默认：A）")
    run_parser.add_argument("--config", default="config.yaml", help="配置文件路径")
    run_parser.add_argument("--simulate", action="store_true", help="模拟模式（不连接微信）")
    run_parser.add_argument("--check-interval", type=int, default=300, help="主动发起检查间隔（秒，默认300）")
    run_parser.add_argument("--cooldown-reply", type=int, default=300, help="回复后冷却时间（秒，默认300）")
    run_parser.add_argument("--cooldown-initiate", type=int, default=3600, help="主动发起后冷却时间（秒，默认3600）")
    
    args = parser.parse_args()
    
    if args.command == "distill":
        cmd_distill(args)
    elif args.command == "run":
        cmd_run(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
