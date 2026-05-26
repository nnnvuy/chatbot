# 情侣AI数字分身系统

基于 Deepseek API 的微信聊天风格模仿 + 自动回复系统。

通过投喂 A 和 B（情侣）的微信聊天记录，系统学习 A 的性格特点、语言风格、以及与 B 的亲密关系模式，实现：
1. **以 A 的风格自动回复 B 的微信消息**（收到消息立即自动回复）
2. **AI 自主判断时机主动发起对话**（不是定时，而是基于历史对话频率模仿 A 的主动习惯）
3. **类人化**：蒸馏 A 的性格特点、语言特点
4. **关系感知**：分析 A 与 B 之间的亲密关系、互动模式
5. **讨 B 欢心**：生成能让 B 开心/满意的回复内容

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

主要依赖：
- `openai` - Deepseek API（兼容 OpenAI 格式）
- `pandas` - CSV 解析
- `beautifulsoup4` - HTML 解析
- `pyyaml` - 配置管理
- `rich` - 终端美化
- `wcferry` - 微信 Hook 框架（可选，模拟模式不需要）

### 2. 配置 API Key

编辑 `config.yaml`，填入你的 Deepseek API Key：

```yaml
deepseek:
  api_key: "sk-your-deepseek-api-key"  # 替换为你的Key
  model: "deepseek-chat"
  base_url: "https://api.deepseek.com"
```

> 没有 API Key？前往 [Deepseek 开放平台](https://platform.deepseek.com/) 注册获取。

### 3. 准备聊天记录

导出微信聊天记录为 CSV 或 HTML 格式，放入 `data/raw/` 目录。

**如何导出微信聊天记录？**
- 使用 [Memotrace（留痕）](https://github.com/LC044/WeChatMsg) 工具导出
- 支持导出为 CSV 或 HTML 格式

### 4. 蒸馏训练（一次性）

```bash
python -m src.main distill --data data/raw/chat.csv --a-name "我" --b-name "B的微信名"
```

可选：提供 B 的背景信息（让 AI 更了解 B 的喜好）：

```bash
python -m src.main distill --data data/raw/chat.csv --b-profile data/b_profile.txt
```

`b_profile.txt` 示例内容：
```
B喜欢美食，特别是火锅和日料。
B工作比较忙，经常加班。
B喜欢被关心，喜欢收到小惊喜。
B不喜欢太黏人的沟通方式。
```

### 5. 测试运行（模拟模式）

```bash
python -m src.main run --distillation data/processed/distillation.json --target "B的微信名" --simulate
```

在模拟模式中：
- 输入 `B:消息内容` 模拟 B 发消息，AI 会生成 A 风格的回复
- 输入 `quit` 退出

### 6. 真实运行（连接微信）

> ⚠️ **注意**：需要安装 [WeChatFerry](https://github.com/lich0821/WeChatFerry) 和特定版本的微信客户端。
> 建议使用微信小号测试，避免主号被封禁风险。

```bash
python -m src.main run --distillation data/processed/distillation.json --target "B的微信名"
```

---

## 系统架构

```
微信聊天记录 → parser.py解析 → conversations.json
                                      ↓
                            distiller.py蒸馏分析
                                      ↓
                            distillation.json（关系画像）
                                      ↓
                            ┌──────────┴──────────┐
                            │                     │
                      prompt_builder      initiator（主动发起决策）
                            │                     │
                            └──────────┬──────────┘
                                       ↓
                              chat_client（Deepseek API）
                                       ↓
                              wc_handler（微信自动回复）
```

## 核心模块

| 模块 | 功能 |
|------|------|
| `parser.py` | 微信聊天记录解析（CSV/HTML → JSON） |
| `distiller.py` | 关系与性格蒸馏器（最核心，调用 Deepseek 生成关系画像） |
| `prompt_builder.py` | 构建两种场景的 Prompt（回复/主动发起） |
| `chat_client.py` | Deepseek API 调用封装 |
| `initiator.py` | 主动发起对话决策器 |
| `wc_handler.py` | WeChatFerry 消息处理器（含模拟模式） |
| `main.py` | 主程序入口 |

## 命令行参考

### distill 命令（蒸馏训练）

```bash
python -m src.main distill \
  --data data/raw/chat.csv \      # 聊天记录文件（必填）
  --a-name "我" \                  # A的名称（默认：我）
  --b-name "B" \                   # B的名称（默认：B）
  --b-profile data/b_profile.txt \  # B背景信息（可选）
  --conv-out data/processed/conversations.json \  # 解析输出（可选）
  --profile-out data/processed/distillation.json \  # 画像输出（可选）
  --batch-size 5000                # 分批处理大小（可选）
```

### run 命令（自动运行）

```bash
python -m src.main run \
  --distillation data/processed/distillation.json \  # 关系画像文件（必填）
  --target "B的微信名" \           # 目标人物微信名（必填）
  --a-name "A" \                   # A的名称（默认：A）
  --simulate \                      # 模拟模式（不连接微信）
  --check-interval 300 \            # 主动发起检查间隔秒数（默认：300）
  --cooldown-reply 300 \            # 回复后冷却秒数（默认：300）
  --cooldown-initiate 3600          # 主动发起后冷却秒数（默认：3600）
```

## 注意事项

1. **API 成本**：蒸馏阶段需要分析大量对话，token 消耗较大（预计 5-20 万 token，约几元到十几元）
2. **隐私安全**：`distillation.json` 包含敏感关系信息，已加入 `.gitignore`，请勿上传到公开仓库
3. **微信封号风险**：任何第三方微信工具都有理论封号风险，建议用小号测试
4. **WeChatFerry 兼容性**：需要特定版本微信客户端（如 3.9.11.19），请参考 [WeChatFerry 文档](https://github.com/lich0821/WeChatFerry)

## 项目结构

```
voice model/
├── data/
│   ├── raw/                     # 原始聊天记录
│   ├── processed/               # 处理后数据
│   │   ├── conversations.json   # 解析后的对话
│   │   └── distillation.json    # 蒸馏后的关系画像
│   └── b_profile.txt           # B的背景信息（手动补充）
├── src/
│   ├── __init__.py
│   ├── parser.py                # 微信聊天记录解析
│   ├── distiller.py             # 关系与性格蒸馏器（核心）
│   ├── prompt_builder.py        # Prompt构建器
│   ├── chat_client.py           # Deepseek API客户端
│   ├── initiator.py             # 主动发起对话决策器
│   ├── wc_handler.py            # WeChatFerry消息处理器
│   └── main.py                 # 主程序入口
├── config.yaml                  # 配置文件（含API Key，已gitignore）
├── requirements.txt             # Python依赖
└── README.md                   # 本文件
```

## 常见问题

**Q: 蒸馏阶段报错 "API Key 无效"？**
A: 检查 `config.yaml` 中的 `api_key` 是否正确，确保没有多余空格或引号。

**Q: 模拟模式和真实模式有什么区别？**
A: 模拟模式在终端模拟微信交互，用于测试 AI 回复效果；真实模式连接 WeChatFerry，真正实现微信自动回复。

**Q: 如何只测试回复效果，不主动发起？**
A: 目前主动发起和自动回复是绑定的。可以修改 `wc_handler.py` 中的 `check_interval` 为一个很大的值（如 86400）来禁用主动发起。

**Q: AI 回复效果不好怎么办？**
A: 可以尝试：
1. 提供更详细的 `b_profile.txt`（B 的背景信息）
2. 增加聊天记录数据量（越多越好）
3. 调整 `config.yaml` 中的 `temperature` 参数（降低会让回复更保守）

## License

MIT
