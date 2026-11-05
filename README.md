# 提示词生成器工具

## 项目简介

这是一个面向业务经理、产品经理和应用开发者的提示词迭代优化工具。用户提供业务规则、核心示例输入、期望输出，以及可选的批量测试数据，系统会围绕“生成提示词 -> 逐条测试 -> 汇总评估 -> 优化提示词”持续迭代，最终产出一份保留 `{data_source}` 占位符的高质量提示词。仓库同时提供 Web 小工具和独立提示词开发 Skill 两种使用形态。

项目目标不是一次性生成答案，而是帮助团队沉淀可复用、可验证、可继续维护的提示词资产。

## 文档职责

- `README.md`：项目入口、快速启动、使用说明、文档索引。
- `doc/spec.md`：产品需求与行为约束，是功能范围的真相源。
- `doc/solution.md`：技术方案、架构取舍、运行边界与后续升级条件。
- `doc/tasks.md`：实施任务拆解与交付状态，用于跟踪改造进度。
- `doc/checklist.md`：验收清单，用于发布前核对实现是否齐套。
- `doc/acceptance-scenarios.md`：验收场景与测试用例，用于手工验收或补自动化测试。
- `doc/example-case.md`：可直接试跑的示例输入，用于演示、快速体验和人工自测。

## 当前边界

- 本项目定位为内部小范围使用工具，默认按单实例、单进程方式运行。
- 后端只提供服务，不持久化业务结果。
- 后端允许保留脱敏运维日志，用于排障和运行审计。
- 日志只记录元信息，不记录业务规则全文、完整提示词、测试输出正文。
- 业务经理在前端完成使用后，必须自行及时复制或下载结果到本地。
- 当前只要求“单次任务会话互不污染”，不引入用户体系、租户体系或分布式会话机制。
- `client_id` 只用于日志关联同一浏览器实例的请求，不代表用户身份、鉴权或租户隔离。

## 当前能力

- 根据业务规则 + 核心示例生成结构化初版提示词；若上传 Excel，则首轮生成时直接吸收全部 Excel 数据对。
- 使用单条或 Excel 批量测试集逐条验证提示词效果。
- 评估与优化阶段的“核心案例”区只保留核心示例，Excel 样例仅通过合并后的测试结果进入上下文，避免重复铺陈。
- 对合并后的测试结果做一次评估，输出评分与修改建议。
- 基于评估结果生成优化后提示词，并进入下一轮验证。
- 通过 SSE 流式展示轮次级过程结果，并对流式 session 做单次领取保护。
- 支持显式停止本轮任务，后端会同步标记并尽快终止当前阶段。
- 任务停止后，若前端已有已完成评估的轮次，右侧保留“停止时最近已评估的提示词”，并继续提供编辑、复制与导出按钮。
- 前端按“轮次 + 阶段块”展示日志，轮次日志右上角保留圆点导航；阶段块 `Preview` 只查看单个过程内容，圆点查看整轮三阶段内容。
- 右侧卡片实时显示当前阶段内容，终版支持单按钮 `Edit / Save` 切换，以及 `Copy` / `Download MD` / `Download Report` / `Download JSON`。
- 终版提示词下载、Markdown 报告和 JSON 报告都会附带当前任务的 `session_id` 和 `client_id`，便于回查后端日志。
- Markdown 预览支持表格、任务列表和代码块语言标记，并经过白名单清洗。
- 各流程提示词拆分为独立 YAML 文件，便于开发人员单独调整。
- 后端记录带 `event / session_id / client_id / round / stage` 的脱敏运维日志。
- 同步接口返回轻量 `request_id`，方便日志排查单次请求。
- 独立 Skill 不依赖 Web 服务，支持默认五轮、批量测试最大并发 3、证据驱动优化、中断恢复和完整结果包。

## 项目结构

```text
prompt-generator-tool/
├── backend/
│   ├── app/
│   │   ├── api/                              # FastAPI 路由入口
│   │   ├── core/                             # 配置与日志基础设施
│   │   ├── features/
│   │   │   └── prompt_generator/
│   │   │       ├── models.py                 # 轮次结果与接口模型
│   │   │       ├── template_store.py         # 模板目录加载与占位符校验
│   │   │       ├── validator.py              # 提示词结构校验
│   │   │       ├── workflow.py               # 轮次编排与 SSE 事件
│   │   │       └── templates/
│   │   │           ├── initial_prompt.yaml   # 初版提示词模板
│   │   │           ├── evaluation.yaml       # 评估模板
│   │   │           └── optimization.yaml     # 优化模板
│   │   ├── infrastructure/
│   │   │   ├── ai/                           # 大模型调用适配
│   │   │   ├── files/                        # Excel 解析
│   │   │   └── sessions/                     # 内存态 SSE 会话
│   │   └── runtime.py                        # 服务实例装配
│   ├── tests/                                # pytest 回归测试
│   ├── logs/                                 # 脱敏滚动日志
│   ├── main.py                               # FastAPI 入口
│   ├── requirements.txt
│   └── .env.example
├── doc/
│   ├── spec.md                               # 需求与实现规范
│   ├── solution.md                           # 技术方案与架构边界
│   ├── tasks.md                              # 改造任务拆解
│   ├── checklist.md                          # 验收清单
│   ├── acceptance-scenarios.md               # 验收场景与测试用例
│   └── example-case.md                       # 可直接试跑的示例输入
├── frontend/
    ├── index.html                            # 页面骨架
    └── assets/
        ├── css/app.css                       # 全局样式
        └── js/
            ├── core/                         # 状态与主流程
            ├── content/                      # Markdown 与内容格式化
            └── ui/                           # 渲染器与弹窗逻辑
└── skills/
    └── developing-prompts/                   # 独立提示词开发 Skill
        ├── SKILL.md                          # 智能体交互与执行入口
        ├── scripts/                          # 固定开发 SOP 与状态恢复
        ├── references/                       # 运行时与结果包契约
        └── assets/                           # 固定模型提示词与本地配置结构
```

## 技术栈

- 前端：原生 HTML / CSS / JavaScript
- 后端：FastAPI + Pydantic v2
- 模型调用：OpenAI 兼容接口
- 数据处理：pandas + openpyxl
- 模板管理：PyYAML
- 测试：pytest

## 核心流程

1. 用户输入业务规则、示例输入和期望输出。
2. 可选上传 Excel 批量测试集，最多 10 条。
3. 后端生成结构化初版提示词；若上传 Excel，会把全部 Excel 数据对一并带入首轮生成上下文。
4. 第 1 轮执行：初版提示词 + 逐条测试 + 汇总评估。
5. 第 2 轮及以后执行：优化后提示词 + 逐条测试 + 汇总评估。
6. 达到评分阈值或轮次上限后输出终版提示词。

## 独立 Skill 开发入口

`skills/developing-prompts/` 当前直接保留在本仓库中开发，无需安装到 C 盘或其他全局 Skill 目录。它不依赖 Web 服务，使用独立任务目录保存必要的中间状态和全部有效轮次。

任务目录至少包含 `business-rules.md`、`core-input.md` 和 `expected-output.md`；可选加入列名为 `user_input`、`expected_output` 的 `test-cases.xlsx`。开发期模型配置由维护者预填在被忽略的 `skills/developing-prompts/assets/runtime-config.json`，真实密钥不得提交。

```powershell
python skills/developing-prompts/scripts/run_prompt_iteration.py `
  --run-dir prompt-runs/<run_id> `
  --pause-on-review-signals
```

默认最多 5 轮，只有同轮批量测试使用最大并发 3。发现有事实依据的风险、过拟合或明确待确认边界时先停下来让业务人员判断，暂停策略会随任务状态保存；确认后在同一目录使用 `--resume` 继续并沿用原计划轮数。若业务修改了输入，使用 `fork_prompt_run.py` 派生新任务；最终采用哪一轮由业务人员根据 `report.md` 顶部摘要和各轮产物判断。

恢复时通过内容摘要避免旧测试或旧评估污染新候选版；缺失、损坏的评估可单独修复。连续派生保留历次业务反馈，报告分别显示实际文本变更与修改目标。结果目录默认留在当前工作区，`prompt-runs/` 和真实运行配置均不提交到 Git。

## API

### 同步接口

```text
POST /api/v1/generate-prompt
```

返回完整轮次结果和终版提示词。
响应体与响应头会同时返回 `request_id` / `X-Request-ID`，用于日志追踪。

### 流式接口

```text
POST /api/v1/generate-prompt-stream
POST /api/v1/generate-prompt-stream/cancel
GET  /api/v1/generate-prompt-stream?session_id=...
GET  /api/v1/generate-prompt-stream/status?session_id=...
```

创建接口返回 `session_id`，SSE 读取接口只允许对同一会话领取一次；取消接口用于显式停止当前任务；状态接口用于 SSE 非正常关闭后的终态确认与前端兜底恢复。

### 健康检查

```text
GET /health
```

## 本地启动

### 1. 安装依赖

```bash
cd backend
pip install -r requirements.txt
```

### 2. 配置环境变量

复制 `backend/.env.example` 到 `backend/.env`，至少配置以下内容：

```env
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
OPENAI_MODEL=MiniMax-M2.1
```

### 3. 启动服务

```bash
cd backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

浏览器访问 [http://localhost:8000](http://localhost:8000)。

## 使用说明

1. 填写业务规则、示例输入、期望输出。
2. 可选上传 Excel 测试集。
3. 点击开始生成。
4. 左侧轮次日志按批次展示 prompt / test / evaluation 阶段块。
5. 日志卡片右上角的圆点用于查看整轮三阶段详情。
6. 点击阶段块 `Preview` 查看单个阶段的只读详情。
7. 右侧卡片实时显示当前阶段的完整内容。
8. 在终版卡片中按需点击同一个 `Edit / Save` 按钮切换并保存最终提示词。
9. 如需中途结束，点击 `停止本轮任务`，前端会发送取消请求并停止当前会话。
10. 完成后立即通过 `Copy`、`Download MD`、`Download Report` 或 `Download JSON` 保存到本地。

## 配置说明

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `OPENAI_MODEL` | `MiniMax-M2.1` | 调用模型名 |
| `MAX_ITERATIONS` | `10` | 最大轮次 |
| `SCORE_THRESHOLD` | `9.0` | 提前停止阈值 |
| `MAX_TEST_SET_SIZE` | `10` | Excel 测试集上限 |
| `MAX_INPUT_LENGTH` | `10000` | 示例输入 / 输出长度限制 |
| `MAX_BUSINESS_KNOWLEDGE_LENGTH` | `50000` | 业务规则长度限制 |
| `PROMPT_TEMPLATE_DIR` | `app/features/prompt_generator/templates` | 模板目录 |
| `PROMPT_VALIDATION_RETRIES` | `1` | 结构校验失败后的重试次数 |
| `LOG_FILE` | `logs/app.log` | 运维日志文件路径 |
| `LOG_MAX_BYTES` | `5242880` | 单个日志文件最大字节数 |
| `LOG_BACKUP_COUNT` | `3` | 日志滚动保留文件数 |
| `SESSION_TTL` | `3600` | 流式会话保留时间（秒） |
| `SESSION_CLEANUP_INTERVAL` | `300` | 后台清理过期会话的间隔（秒） |

实际生效优先级：进程环境变量 > `backend/.env` > `config.py` 内置默认值。修改 `.env` 后需要重启后端服务。

带 `client_id` 的请求会额外写入客户端分组日志，路径为 `backend/logs/YYYYMMDD/client_id.log`。例如 `backend/logs/20260505/client_xxx.log`。这里的 `client_id` 仅用于排查日志，不作为身份或权限机制。

## 质量要求

- 测试阶段保持单并发，不做批量并发调用。
- 评估阶段使用合并后的测试结果，而不是单条结果。
- 生成 / 优化结果必须通过结构校验。
- 所有 Markdown 渲染走安全路径，避免注入风险，并支持表格、任务列表、代码块语言标记。
- 流式会话只允许 `pending -> processing` 领取一次；重复消费必须返回冲突。
- 页面级 smoke check 至少覆盖关键 DOM 节点和脚本初始化。
- 文档与实现以 `doc/` 为唯一需求真相源。
- 后端不承担业务结果持久化职责，只保留脱敏运维日志。

## 开发提示

- 新增或调整流程模板时，优先编辑 `backend/app/features/prompt_generator/templates/` 下对应 YAML 文件。
- 修改需求时，先更新 `doc/spec.md`；若涉及技术边界或架构取舍，再同步 `doc/solution.md`。
- 改造实施过程中更新 `doc/tasks.md`；交付前同步 `doc/checklist.md` 与 `doc/acceptance-scenarios.md`。
- 完成改动后，运行 `python -m pytest -q` 做回归。
