
# 🧠 Paper · Idea · Memory

一个面向 **个人科研工作** 的本地知识孵化器 —— 把 **Paper 研究、Idea 闪念、实验日记、概念词典** 汇聚到一起，
可以挂上任意大模型（OpenAI / DeepSeek / Gemini / Claude / AG-UI / 任何 OpenAI 兼容 API）进行深度对话。

> 灵感来自 SillyTavern 的多模型路由 + Notion 的知识组织 + 科研工作的 paper 阅读流程。

---

## ✨ 特性

- 🗂 **多实体知识库**：Paper · Idea · Note · Experiment · Reading-log · Concept
- 🔌 **多协议 LLM 路由**：OpenAI / DeepSeek / Anthropic Claude / Google Gemini / AG-UI / 任意兼容 OpenAI 的端点
- 🎨 **酒馆风聊天**：多会话、消息编辑/重生成、system prompt 预设、多模型并排对比
- 🌓 **白天 / 夜间 / 跟随系统** 主题切换
- 🔐 **本地加密** 存储 API Key（AES + 机器指纹）
- 📦 **纯文件 JSON 存储**，零数据库依赖，预留 SQLite 升级接口
- 🧪 **Idea 看板**：萌芽 → 调研中 → 验证中 → 成文中 → 已产出
- 📄 **Paper 工作流**：arXiv / DOI / PDF 导入、BibTeX 导出、自动摘要

---

## 🗺️ Roadmap

- [x] **Phase 1** (当前)：脚手架 + 后端 + 多协议 Provider 路由 + 基础对话页
- [ ] **Phase 2**：Paper 导入（arXiv / PDF）、知识卡片 CRUD、Idea 看板
- [ ] **Phase 3**：酒馆级对话体验（多会话、分支、预设、对比模式、公式渲染）
- [ ] **Phase 4**：BibTeX 导入导出、引文链追踪、可视化关系图

---

## 🚀 快速启动

```bash
cd paper-idea-memory
pip install -r requirements.txt
bash start.sh            # macOS / Linux
# Windows:
start.bat
```

浏览器打开 <http://127.0.0.1:3200> ，首次进入点击 ⚙ **连接管理**：

1. 选择 provider 类型（OpenAI / DeepSeek / Gemini / Claude / AG-UI / Custom-OpenAI）
2. 填入 API Key / base_url / 企微 user-token（AG-UI 场景）
3. 选择默认模型
4. 保存 → 开始对话

---

## 🏗️ 项目结构

```
paper-idea-memory/
├── server.py                   # Flask 入口（精简，业务拆到 routes/）
├── requirements.txt
├── start.sh / start.bat
├── config.example.yaml         # 默认配置模板
│
├── lib/
│   ├── storage.py              # 多实体 JSON 存储
│   ├── settings.py             # 本地配置 & 密钥管理（AES）
│   ├── sse.py                  # SSE 工具
│   ├── providers/              # 🔌 多协议 LLM 路由（核心）
│   │   ├── base.py             # BaseProvider 抽象
│   │   ├── openai_provider.py
│   │   ├── deepseek_provider.py
│   │   ├── anthropic_provider.py
│   │   ├── google_provider.py
│   │   ├── agui_provider.py
│   │   └── registry.py
│   ├── paper/                  # arXiv/PDF/BibTeX 工具（Phase 2）
│   └── prompts/                # 各类 system prompt 模板
│
├── routes/                     # Flask Blueprint
│   ├── items.py                # 知识条目 CRUD
│   ├── chat.py                 # 多会话聊天（SSE）
│   ├── providers.py            # 连接管理
│   ├── ingest.py               # 文档导入（Phase 2）
│   └── settings.py             # UI 偏好
│
├── knowledge-base/             # 用户数据（运行时生成，.gitignore）
├── settings/                   # 连接配置 & 偏好（运行时生成，.gitignore）
└── public/                     # 前端静态资源
    ├── index.html
    ├── styles/
    └── js/
```

---

## 🔌 多协议 Provider 设计

所有 provider 实现统一的流式接口，上层路由和前端完全不感知差异：

```python
class BaseProvider:
    def stream_chat(self, *, messages, model, temperature, system=None,
                    max_tokens=None, extra=None):
        """yield {'type': 'text'|'thinking'|'error'|'done', 'delta': str, 'meta': {}}"""

    def list_models(self) -> list[dict]: ...
    def test_connection(self) -> dict: ...
```

想新增 provider？三步走：

1. 在 `lib/providers/` 新建 `xxx_provider.py`，继承 `BaseProvider`
2. 在 `lib/providers/registry.py` 注册类型
3. 前端 `settings/providers.json` 可保存该类型的连接配置

---

## 🔒 安全与隐私

- 所有 API Key 使用 **AES-256 + 机器指纹** 加密后落盘在 `settings/providers.json`
- 所有数据仅存本机，**不上云**
- `.gitignore` 已排除 `knowledge-base/`、`settings/`、`.venv/` 等目录

---

## 📝 License

Personal Use — by BlackTea-c

