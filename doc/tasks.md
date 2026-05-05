# 提示词生成器工具 - 实施任务拆解

## 文档职责
- 本文记录实施任务拆解、完成情况和剩余工程性收尾项。
- 本文不是需求真相源，功能约束以 `spec.md` 为准；技术取舍以 `solution.md` 为准。

## 工作流 A：目录结构重组
- [x] 后端按 `api / core / features / infrastructure / runtime` 重组
- [x] 提示词相关模型、工作流、模板加载、结构校验收敛到 `features/prompt_generator`
- [x] Excel、LLM、session 等通用能力收敛到 `infrastructure`
- [x] 前端脚本按 `core / content / ui` 拆分
- [ ] 清理旧目录中的历史文件和 `__pycache__`

## 工作流 B：模板配置化
- [x] 将流程模板拆分为独立 YAML 文件
- [x] 模板统一使用 `placeholders / system / user`
- [x] 启动时校验模板目录、模板存在性与占位符一致性
- [x] 运行时缺少上下文变量直接报错

## 工作流 C：后端工作流
- [x] 第 1 轮固定为初版提示词 + 测试 + 评估
- [x] 第 2 轮及以后固定为优化后提示词 + 测试 + 评估
- [x] 测试阶段保持逐条单并发
- [x] 评估阶段使用合并后的测试结果
- [x] 生成与优化结果统一执行结构校验
- [x] SSE 事件统一为阶段块级语义

## 工作流 D：前端交互
- [x] 右侧卡片过程模式隐藏滚动条，终版显示滚动条
- [x] 终版卡片取消 Preview，改为单按钮 `Edit / Save` 切换，加上 `Copy / Download MD / Download Report / Download JSON`
- [x] 优化后提示词可真实显示到右侧卡片
- [x] 日志区按轮次 + 阶段块展示，并提供只读 `Preview`
- [x] 圆点详情保持只读
- [x] 卡片与状态文案改得更友好、更面向业务经理
- [x] 停止按钮升级为“停止本轮任务”，并调用显式取消接口
- [x] Markdown 预览补齐表格、任务列表和代码块语言标记

## 工作流 E：日志与边界
- [x] 后端恢复脱敏滚动日志
- [x] 日志标准字段包含 `event / session_id / round / stage`
- [x] 后端不持久化业务结果
- [x] Excel 解析不落盘临时文件
- [x] SSE session 只允许单次领取，重复消费返回冲突
- [x] lifespan 中启动后台清理任务，定时清理过期 session

## 工作流 F：测试与文档
- [x] pytest 测试全部对齐新目录和新模板结构
- [x] 前端补充最小化页面 smoke check，覆盖关键 DOM 与脚本初始化
- [x] README / spec / checklist / test-case 口径同步
- [x] 根目录不再保留第二份需求真相源
- [ ] 清理旧代码后再做一轮最终目录检查

## 工作流 G：追踪与导出
- [x] 同步接口补充轻量 `request_id`，用于日志追踪单次请求
- [x] 整轮报告新增 JSON 导出
