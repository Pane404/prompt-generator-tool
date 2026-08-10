# 提示词生成器工具 - 验证清单

## 文档职责
- 本文用于交付前验收核对，关注“是否做到”，不承担需求说明或方案说明职责。
- 需求口径以 `spec.md` 为准，技术方案以 `solution.md` 为准。

## 文档与范围
- [x] `doc/spec.md` 与当前实现一致
- [x] `doc/solution.md` 与当前技术方案一致
- [x] `doc/tasks.md` 已按新版结构重排任务
- [x] `doc/checklist.md` 与当前实现一致
- [x] `doc/acceptance-scenarios.md` 覆盖核心业务流
- [x] `README.md` 与当前目录结构一致
- [x] 根目录不存在第二份需求真相源

## 目录与模板
- [x] 后端已按 `features / infrastructure` 重组
- [x] 前端脚本已按 `core / content / ui` 重组
- [x] 模板来自独立 YAML 文件
- [x] 至少存在 `initial_prompt`、`evaluation`、`optimization` 三个模板
- [x] 模板目录启动时执行占位符校验
- [x] 缺少模板或占位符不匹配时能直接报错

## 后端边界
- [x] 路由层不再内嵌长提示词
- [x] 后端写入滚动运维日志文件
- [x] 日志只记录脱敏元信息
- [x] 日志字段包含 `event / session_id / client_id / round / stage`
- [x] 带 `client_id` 的请求按 `logs/YYYYMMDD/client_id.log` 额外写入客户端分组日志
- [x] 同步接口返回 `request_id`，并能与日志关联
- [x] Excel 解析不创建落盘临时文件
- [x] 后端不持久化 session、提示词结果或用户输入

## 输入校验
- [x] `businessKnowledge` 长度限制生效
- [x] `userInput` 长度限制生效
- [x] `expectedOutput` 长度限制生效
- [x] 空输入会返回 400
- [x] Excel 仅接受 `.xlsx` / `.xls`
- [x] Excel 空文件会返回错误
- [x] Excel 空表会返回错误
- [x] Excel 数据量超过 10 条时只取前 10 条
- [x] Excel 至少能解析出两列

## 提示词生成与优化
- [x] 初版提示词包含 `角色`
- [x] 初版提示词包含 `任务目标`
- [x] 初版提示词包含 `数据源`
- [x] 初版提示词包含 `任务要求`
- [x] 初版提示词包含 `输出格式`
- [x] 初版提示词保留 `{data_source}`
- [x] 优化后的提示词同样通过结构校验
- [x] 评估与优化阶段的 `核心案例` 区只带入核心示例
- [x] Excel 批量样例仅通过合并后的测试结果进入评估与优化上下文
- [x] 首轮提示词在有 Excel 时直接带入全部 Excel 数据对

## 工作流与 SSE
- [x] 第 1 轮 = 初版提示词 + 测试 + 评估
- [x] 第 2 轮及以后 = 优化后提示词 + 测试 + 评估
- [x] 测试阶段保持单并发
- [x] 评估阶段使用合并后的测试结果
- [x] 达到阈值可提前停止
- [x] 每轮结果都保留 prompt、test、evaluation 快照
- [x] SSE 事件顺序符合轮次语义
- [x] `round_prompt` 会把优化后提示词推送到前端
- [x] `final_result` 包含 `rounds`、`final_prompt`、`final_score`
- [x] SSE session 只允许单次领取，重复消费返回冲突
- [x] 取消接口可把 session 标记为 `canceled`

## 前端体验
- [x] 输入框保留 `Preview`
- [x] 输入弹窗支持查看 / 编辑切换
- [x] 日志区按“轮次 + 阶段块”显示
- [x] 每个阶段块都有只读 `Preview`
- [x] 圆点详情弹窗只读
- [x] 轮次日志右上角保留圆点导航，圆点打开整轮三阶段详情
- [x] 阶段块 `Preview` 只查看单个阶段内容
- [x] 过程模式隐藏可见滚动条
- [x] 终版模式显示滚动条
- [x] 终版模式无 `Preview` 按钮
- [x] 终版模式有单按钮 `Edit / Save` 切换，以及 `Copy`、`Download MD`、`Download Report`、`Download JSON`
- [x] 页面明确提示用户需自行及时复制或下载到本地
- [x] 卡片与状态提示文案更友好
- [x] 停止按钮会发送显式取消请求，而不是只关闭前端显示
- [x] Markdown 渲染支持表格、任务列表、代码块语言标记
- [x] 页面外层无滚动条，输入文本框不允许手动拖拽放大

## 测试与回归
- [x] 单元测试覆盖模板加载
- [x] 单元测试覆盖结构校验
- [x] 单元测试覆盖工作流轮次逻辑
- [x] 单元测试覆盖 Excel 解析
- [x] 接口测试覆盖同步接口与流式接口
- [x] 页面测试覆盖首页关键 DOM 节点
- [x] 页面级 smoke check 覆盖脚本初始化与关键事件绑定
- [x] `python -m pytest -q` 可作为回归入口运行

## 独立提示词开发 Skill
- [x] Skill 保留在仓库 `skills/developing-prompts/`，当前无需安装到全局目录
- [x] Skill 不调用或修改 Web 后端、前端和 Web 配置
- [x] 开发期真实运行配置位于 Skill 工作区并被 `.gitignore` 排除
- [x] 结果包、状态和报告中不包含 API 密钥
- [x] 默认五轮且只在明确条件下提前收敛，不自动选择最高评分版本
- [x] 生成、评估、优化和轮次串行，同轮测试最大并发为 3
- [x] 候选提示词包含规定章节且唯一保留 `{data_source}`
- [x] 全部 Excel 数据对参与首轮设计和逐条测试
- [x] 中断恢复复用有效阶段，只重跑缺失、失败或损坏阶段
- [x] 每轮产物、统一差异、完整报告和业务选版记录职责清晰
- [x] Skill 测试、Ruff 与官方结构校验均有可执行入口
