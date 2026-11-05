# 提示词开发结果包契约

结果包与输入文档位于同一个 `prompt-runs/<run_id>/` 目录，不复制技能模板、参考文档或运行配置。

## 文件职责

| 文件 | 职责 |
|---|---|
| `business-rules.md` | 从业务需求整理出的规则、边界和禁止事项 |
| `core-input.md` | 核心示例输入 |
| `expected-output.md` | 核心期望输出 |
| `test-cases.xlsx` | 可选批量测试数据，最多 10 条 |
| `review-notes.md` | 按时间顺序累积的业务复核反馈，可选；最新明确修订优先 |
| `parent-run.json` | 派生任务与源任务的轻量关系元数据，可选 |
| `task-state.json` | 总体状态、当前轮次、当前阶段、输入摘要、非密钥模型元数据和暂停策略 |
| `rounds/round-XXX/round-state.json` | 单轮阶段、测试总数、完成数和失败原因 |
| `rounds/round-XXX/prompt.md` | 单轮候选提示词 |
| `rounds/round-XXX/test-results.json` | 按原序号保存的测试状态、输入、期望输出、模型输出和 `prompt_digest` |
| `rounds/round-XXX/evaluation.json` | 单轮判断证据、保留项、辅助评分、建议、边界、风险、过拟合信号、补测建议、下一轮焦点和 `artifact_digest` |
| `rounds/round-XXX/change-set.json` | 相对上一轮的修改焦点、是否变化及增删行数 |
| `rounds/round-XXX/prompt.diff` | 第 2 轮起相对上一轮的统一文本差异 |
| `report.md` | 全部完整轮次的提示词、测试结果和证据驱动评估 |
| `latest-prompt.md` | 最近完成完整测试和评估的候选提示词 |
| `selection-notes.md` | 业务人员采用轮次、选择理由和未采用版本原因；有完整轮次后初始化，后续只补充新轮次 |

## 状态语义

任务状态使用以下值；轮次只使用前四项，待复核时该轮仍为 `completed`：

- `running`：正在执行。
- `completed`：计划动作已经完整完成。
- `interrupted`：用户中断，现有阶段产物可以恢复。
- `failed`：模型调用、输入或结构校验失败，失败原因已记录。
- `review_required`：评估发现需要业务确认的边界、风险或过拟合信号，等待继续或派生新任务。

轮次阶段使用 `generate`、`test`、`evaluate` 和 `complete`；任务初始化阶段为 `prepare`，待业务复核阶段为 `review`。测试项状态使用 `pending`、`completed` 和 `failed`。

## 保存与恢复

- 候选提示词通过结构校验后立即保存。
- 并发测试每完成一条，由主线程更新 `test-results.json` 和测试完成数。
- 全部测试成功后才能执行并保存评估。
- 只有状态为 `completed` 的轮次进入 `report.md` 和 `latest-prompt.md`。
- 恢复时跳过有效的已完成阶段，不删除完整轮次，不自动选择评分最高版本。
- 测试项绑定当前提示词摘要；评估绑定提示词和测试证据摘要，不能把旧测试或旧评估复用于新候选版。旧产物无摘要时保守重跑对应阶段。
- 评估产物带独立 schema 版本；恢复时文件缺失、非法 JSON、字段错误、非有限评分或证据摘要变化均触发该轮评估重跑，不追加轮次也可修复评估。
- `review_required` 状态下使用 `--resume` 可继续后续轮次，并默认沿用原任务的轮数和暂停策略；有完整轮次时结果包同时提供 `selection-notes.md`；若业务修改输入，使用派生脚本创建新结果包，不修改源任务。

## 选择语义

结果包保留全部有效轮次，不维护“自动最佳版”。`latest-prompt.md` 只是最近完整版本，评分最高版也不必然是业务效果最好的版本，最终选择由业务人员完成并记录到 `selection-notes.md`。

`selection-notes.md` 使用标准模板时，脚本只追加尚未出现的完整轮次，不覆盖已填写的选择和理由；如果业务人员已将文件改写为自定义结构，脚本保持原文不动。

任务完成原因使用 `round_limit` 或 `converged`；待复核的暂停原因是 `review_required`。`converged` 只表示连续两轮没有修改焦点且提示词未变化，不表示该版本已经通过业务验收。

## 开发与验收语义

- Excel 数据对全部参与首轮提示词设计，核心案例始终作为首条（测试 1）；若 Excel 中存在完全相同的数据对则去重，随后报告反映开发过程中的改进证据。
- `score` 只用于同一任务内部的辅助比较，不代表客观正确率或未见数据泛化能力。
- `evidence`、`strengths_to_preserve` 和 `next_round_focus` 用于说明为什么改、什么不能改坏、下一轮改什么；`additional_test_suggestions` 单独记录补测建议，不驱动提示词改写。
- 如需正式验收，业务人员应使用少量未参与当前结果包生成的样例再次复核；本技能不自动替业务人员接受或拒绝版本。
- `report.md` 顶部包含轮次对比摘要和待业务确认事项；“实际修改”来自确定性文本差异，“修改目标”单独列出，模型返回原文不能当成已完成优化。先看摘要再查看各轮完整内容。
