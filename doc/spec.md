# 提示词生成器工具 - 产品需求与实现规范

## 文档职责

- 本文只定义产品目标、行为要求、接口约束与验收口径。
- 本文不记录实施过程、历史待办或架构演进讨论；这些内容分别放在 `tasks.md` 与 `solution.md`。

## 1. 产品定位

### 1.1 项目目标
本项目用于辅助业务经理基于业务规则、核心示例以及批量测试样例，快速生成并迭代优化可落地的大模型提示词。用户提供数据源和期望输出，系统负责完成以下闭环：

1. 根据核心示例构建初版提示词；如上传 Excel，则首轮生成时直接吸收全部 Excel 数据对。
2. 使用测试数据逐条验证当前提示词。
3. 让大模型基于合并后的测试结果分析边界条件、总结缺陷并给出修改建议。
4. 将修改建议融入新版提示词，进入下一轮验证。
5. 直到评分达到阈值或轮次达到上限，输出终版提示词。

### 1.2 目标用户
- 负责业务规则整理、提示词编写或验收的业务经理
- 需要把结构化规则转为稳定提示词的产品经理 / 运营人员
- 需要快速构造高质量提示词基线的应用开发者

### 1.3 核心产物
- 一份保留 `{data_source}` 占位符的终版提示词
- 可追溯的轮次级优化记录
- 每一轮对应的测试结果、评分和修改建议

### 1.4 运行边界
- 本项目是内部小范围使用工具，默认运行方式为单实例、单进程服务。
- 当前目标是保证同一进程内的会话互不污染，不要求引入登录、租户隔离或分布式会话能力。
- 若后续扩展到多实例或跨团队共享，再单独升级会话与身份机制。

## 2. 输入与输出

### 2.1 输入
系统输入由两部分组成：

1. 核心示例
   - 业务知识 / 业务规则
   - 示例输入
   - 期望输出
2. 可选批量测试集
   - Excel 上传
   - 最多 10 条数据对
   - 每条数据对包含 `user_input` 和 `expected_output`

### 2.2 输出
- 同步接口：返回完整轮次结果、终版提示词和轻量 `request_id`
- 流式接口：按阶段输出轮次快照
- 前端最终展示：终版提示词 Markdown 渲染结果，以及 Markdown / JSON 报告导出

### 2.3 存储边界
- 后端不持久化业务结果。
- 后端不得保存终版提示词、用户输入、测试结果或完整模型输出到本地磁盘。
- 后端允许保留脱敏运维日志，用于排障和运行审计。
- 业务经理在前端使用后，需要自行通过复制或下载功能及时保存结果到本地。

## 3. 业务流程定义

### 3.1 轮次语义
轮次定义固定如下：

- 第 1 轮 = 初版提示词 + 测试结果 + 效果评估
- 第 2 轮及以后 = 上一轮优化后提示词 + 再次测试 + 再次评估

说明：
- 优化动作发生在上一轮评估完成之后。
- 下一轮展示的 prompt 即上一轮优化输出。
- “优化后提示词”不单独算半轮，而是作为下一轮的 prompt 阶段内容。

### 3.2 主流程
1. 用户提交业务规则、核心示例和可选 Excel 测试集。
2. 系统生成结构化初版提示词。
3. 系统对当前提示词逐条执行测试，保持单并发请求模型。
4. 系统汇总全部测试结果，执行一次评估。
5. 系统根据评估建议优化提示词。
6. 若评分达到阈值或轮次达到上限，则停止并输出终版提示词；否则进入下一轮。

### 3.3 结束条件
满足任一条件即停止：
- 轮次达到 `MAX_ITERATIONS`，默认 10
- 当前轮评分达到 `SCORE_THRESHOLD`，默认 9.0

## 4. 后端功能要求

### 4.1 初版提示词生成
初版提示词必须包含以下章节：

```markdown
## 角色
## 任务目标
## 数据源
{data_source}
## 任务要求
## 输出格式
```

约束：
- `数据源` 章节必须保留 `{data_source}` 占位符。
- 若用户上传 Excel，则初版提示词生成上下文中必须直接附带全部 Excel 数据对；未上传时不附带该段内容。
- `任务要求` 需要覆盖：
  - 从示例输入到期望输出的关键转换步骤
  - 业务规则中的边界条件
  - 失败或异常场景下的输出要求
- `输出格式` 需归纳目标输出的结构与格式要求。

### 4.2 测试阶段
- 若未上传 Excel，则仅使用核心示例做单条测试。
- 若上传 Excel，则使用 Excel 中最多 10 条数据逐条测试。
- 每条测试数据必须单独请求模型，不允许批量一次性生成全部结果。
- 流式接口在测试过程中，必须逐条把测试结果推送到前端右侧卡片。
- 测试结果至少包含：
  - `user_input`
  - `expected_output`
  - `generated_output`

### 4.3 评估阶段
评估提示词必须基于以下上下文：
- 业务规则
- 核心示例
- 当前提示词
- 当前轮全部测试结果的合并文本

补充约束：
- `核心案例` 区只保留核心示例，不重复铺开 Excel 批量样例。
- Excel 批量样例只通过“当前轮全部测试结果的合并文本”进入评估上下文。

评估输出必须结构化，至少包含：
- `score`：0-10 分
- `suggestions`：修改建议数组

### 4.4 优化阶段
优化提示词必须基于以下上下文：
- 业务规则
- 核心示例
- 当前提示词
- 当前轮全部测试结果
- 当前轮评分
- 当前轮修改建议

补充约束：
- `核心案例` 区只保留核心示例，不重复铺开 Excel 批量样例。
- Excel 批量样例只通过“当前轮全部测试结果”进入优化上下文。

优化输出要求：
- 输出新的完整提示词，而不是差异片段
- 继续保留 `{data_source}` 占位符
- 继续满足结构化章节要求

### 4.5 提示词模板配置化
所有功能模块提示词必须配置化，不允许把长提示词散落在路由或工作流代码中。

模板方案要求：
- 使用独立 YAML 文件存储模板
- 模板目录：`backend/app/features/prompt_generator/templates/`
- 至少包含：
  - `initial_prompt.yaml`
  - `evaluation.yaml`
  - `optimization.yaml`
- 每个模板文件必须包含：
  - `placeholders`
  - `system`
  - `user`

启动时必须校验：
- 模板目录是否存在
- 必需模板是否齐全
- 占位符声明与实际模板内容是否一致
- 运行时上下文是否补齐所有占位符

标准上下文变量命名：
- `business_knowledge`
- `user_input`
- `expected_output`
- `uploaded_test_cases_section`
- `reference_examples_text`
- `current_prompt`
- `test_results_text`
- `evaluation_score`
- `evaluation_suggestions_text`

### 4.6 提示词结构校验
系统不能完全信任模型输出。生成或优化出的提示词必须经过结构校验。

校验规则：
- 必须包含 `角色`
- 必须包含 `任务目标`
- 必须包含 `数据源`
- 必须包含 `任务要求`
- 必须包含 `输出格式`
- 必须包含 `{data_source}`

失败策略：
- 允许有限重试
- 超过重试次数后返回明确错误
- 错误信息应指出缺失章节或占位符问题

### 4.7 API 与事件
保留以下路径：
- `POST /api/v1/generate-prompt`
- `POST /api/v1/generate-prompt-stream`
- `POST /api/v1/generate-prompt-stream/cancel`
- `GET /api/v1/generate-prompt-stream?session_id=...`
- `GET /api/v1/generate-prompt-stream/status?session_id=...`

流式 session 约束：
- `POST /generate-prompt-stream` 只负责创建 `pending` 会话
- `GET /generate-prompt-stream` 必须原子化领取，并只允许 `pending -> processing` 一次
- 第二次领取同一 `session_id` 必须返回明确错误或 409
- session 至少使用 `pending / processing / completed / canceled / failed` 状态
- 若 SSE 非正常关闭，前端应通过 status 接口确认 `completed / failed / canceled` 终态，并做收尾展示

流式事件至少支持：
- `status`
- `round_prompt`
- `test_result`
- `evaluation`
- `round_complete`
- `final_result`
- `error`

`round_complete` / `final_result` 中的轮次结果至少包含：
- `round`
- `prompt_source`
- `prompt_label`
- `prompt_content`
- `test_results`
- `evaluation`

同步接口补充要求：
- `POST /generate-prompt` 必须返回轻量 `request_id`
- 响应头中应同步返回 `X-Request-ID`
- 日志中应记录同一个 `request_id`，用于排查单次同步请求

### 4.8 输入校验
后端必须校验：
- `businessKnowledge` 长度
- `userInput` 长度
- `expectedOutput` 长度
- Excel 扩展名仅允许 `.xlsx` / `.xls`
- Excel 文件不能为空
- Excel 数据行数最多 10 条
- Excel 数据至少能解析出两列

统一错误原则：
- 输入错误返回 400
- 模板渲染失败、结构校验失败、模型输出格式错误返回 500
- 错误信息应可直接定位问题类型

### 4.9 日志与存储约束
- 允许写入滚动日志文件，但日志只记录运维信息，不记录业务内容。
- 推荐日志字段：`event`、`session_id`、`request_id`、`client_id`、`round`、`stage`、条数、评分、异常类型。
- 前端应生成轻量 `client_id` 并持久化到浏览器本地，用于区分不同客户端发起的任务。
- 带 `client_id` 的请求除统一运维日志外，还应额外写入 `logs/YYYYMMDD/client_id.log` 形式的客户端分组日志。
- 不创建临时 Excel 落盘文件。
- 不持久化 session、提示词结果或用户输入。
- 应在应用生命周期中启动轻量后台协程，按 `SESSION_CLEANUP_INTERVAL` 清理过期 session。
- 允许的运行时状态仅限进程内内存对象。
- 禁止写入日志的内容：
  - 业务规则全文
  - 示例输入 / 期望输出全文
  - 完整提示词
  - 测试生成结果全文

## 5. 前端交互要求

### 5.1 整体布局
前端保持历史单屏布局风格，不引入额外的顶部“迭代工作区”总览卡片。

布局原则：
- 页面整体不出现外层滚动条，滚动只发生在卡片内部
- 左侧为输入卡片
- 右侧为双栏工作区
- 工作区包含：
  - 左侧轮次日志卡片
  - 右侧模型输出卡片

### 5.2 输入区交互
以下字段保留 Preview / Edit 能力：
- 业务规则
- 示例输入
- 期望输出

实现要求：
- 每个字段提供 `Preview` 按钮
- 点击后打开独立弹窗
- 弹窗支持查看与编辑切换
- 关闭时保存回原输入框
- 渲染内容使用安全 Markdown 渲染
- 提交区保留 `停止本轮任务` 按钮，点击后前端必须发送显式取消请求
- 输入区 textarea 保持固定尺寸，不允许用户手动拖拽放大

### 5.3 日志区交互
日志区按“轮次 + 阶段块”组织。

展示结构：
- 第 1 轮：
  - 初版提示词
  - 测试结果
  - 效果评估
- 第 2 轮及以后：
  - 优化后提示词
  - 测试结果
  - 效果评估

每个阶段块必须提供：
- 阶段标题
- 简要状态摘要
- `Preview` 按钮

补充约束：
- 日志区顶部右上角放置轮次圆点导航
- 日志区整体可滚动
- 每一轮批次卡片内部按三个阶段顺序展示，不要求额外总览卡片

`Preview` 行为：
- 打开只读弹窗
- prompt 块显示 Markdown 提示词
- test 块显示完整测试明细
- evaluation 块显示完整评分和建议
- 只查看当前轮次中的单个阶段内容

### 5.4 轮次圆点与详情弹窗
- 圆点导航位于轮次日志卡片右上角
- 一个圆点对应一轮
- 点击圆点打开整轮详情弹窗
- 详情弹窗为只读，不提供编辑能力
- 详情弹窗必须同时展示该轮的 prompt、test、evaluation 三部分内容
- 轮次详情弹窗按钮名称与整体样式保持旧版风格

### 5.5 右侧模型输出卡片
右侧卡片采用双模式：

1. 过程模式
   - 显示当前阶段内容
   - 阶段切换时自动清空旧内容并显示新内容
   - 不显示可见滚动条
   - 内容以 Markdown 渲染形式展示
2. 终版模式
   - 显示最终提示词
   - 允许可见滚动条
   - 默认 Markdown 渲染
   - 标题栏按钮为：单个 `Edit / Save` 切换按钮、`Copy`、`Download MD`、`Download Report`、`Download JSON`

### 5.6 终版提示词卡片
终版提示词卡片要求：
- 不提供 `Preview` 按钮
- `Edit` 点击后切换为卡片内 textarea，同一按钮文案切换为 `Save`
- `Save` 点击后将编辑结果写回当前页面状态并重新渲染，同一按钮文案恢复为 `Edit`
- `Copy` 复制当前已保存文本
- `Download MD` 下载当前已保存文本，并在文件末尾追加日志追踪脚注，至少包含 `session_id` 和 `client_id`
- `Download Report` 导出整轮 Markdown 报告，至少包含每轮 prompt、test、evaluation、score，并区分已完成轮次与中断轮次；报告末尾追加日志追踪脚注，至少包含 `session_id` 和 `client_id`
- `Download JSON` 导出整轮 JSON 报告，至少包含导出时间、轮次结果、终版提示词、最终评分、已完成轮次 / 中断轮次计数、每轮状态，以及顶层 `session_id` 和 `client_id`
- `Save` 不做后端持久化
- 界面明确提示“后端不会保存结果，用户需自行及时下载或复制”

### 5.7 流式显示要求
前端基于 SSE 接收阶段块级事件。

显示要求：
- 收到 `round_prompt` 时，右卡片立即显示本轮 prompt 内容
- 收到 `test_result` 时，右卡片显示聚合后的测试结果视图
- 收到 `evaluation` 时，右卡片显示评分和建议
- 收到下一轮 `round_prompt` 时，右卡片切换为新的优化后提示词
- 收到 `final_result` 时，右卡片切换到终版模式
- 用户点击 `停止本轮任务` 时，前端需调用取消接口并停止当前 SSE 会话
- 若 SSE 异常断开且页面仍处于运行态，前端需调用 status 接口确认任务终态，避免页面停留在“运行中”
- 任务停止后，若页面已有已完成评估的轮次，右卡片应显示“停止时最近已评估的提示词”，并继续保留 `Edit / Save`、`Copy`、`Download MD`、`Download Report`、`Download JSON` 按钮

## 6. 代码结构要求

### 6.1 后端分层
后端目录以“功能域 + 基础设施”划分：
- `api`：请求解析、参数校验、响应输出
- `core`：配置与日志
- `features/prompt_generator`：模型、模板加载、结构校验、工作流
- `infrastructure/ai`：模型调用适配
- `infrastructure/files`：Excel 解析
- `infrastructure/sessions`：内存态会话
- `runtime.py`：服务实例装配

### 6.2 前端分层
前端采用静态资源拆分，不引入构建工具。

推荐结构：
- `index.html`：页面骨架
- `assets/css/app.css`：样式
- `assets/js/core/state.js`：状态管理
- `assets/js/core/app.js`：事件绑定与 SSE 主流程
- `assets/js/content/markdown.js` / `markdown_engine.js`：Markdown 解析与安全清洗入口
- `assets/js/content/formatters.js`：展示文本格式化
- `assets/js/ui/renderers.js`：页面渲染
- `assets/js/ui/modals.js`：弹窗逻辑

## 7. 验收标准
- 文档、目录、代码口径一致
- 模板拆分为独立 YAML 文件并完成占位符校验
- 日志标准字段包含 `event / session_id / client_id / round / stage`
- 第 1 轮与后续轮次语义正确
- 优化后提示词能真实显示到右卡片
- 终版卡片符合单按钮 `Edit / Save` 切换与 `Copy / Download MD / Download Report` 交互
- 日志支持阶段级 Preview
- 轮次日志右上角圆点可查看整轮三阶段详情
- 页面整体无外层滚动条，输入框不允许手动拖拽放大
- 测试阶段保持单并发，评估使用合并结果
- 重复领取同一流式 session 时返回冲突，取消请求可终止当前任务
- 页面级 smoke check 覆盖关键 DOM 节点和脚本初始化
- `python -m pytest -q` 可作为回归入口运行

## 8. 变更维护规则
- 所有新需求先更新 `doc/spec.md`
- 若涉及技术方案变化，再同步更新 `doc/solution.md`
- 再同步更新 `doc/tasks.md`、`doc/checklist.md`、`doc/acceptance-scenarios.md`
- 禁止继续维护第二份需求真相源
