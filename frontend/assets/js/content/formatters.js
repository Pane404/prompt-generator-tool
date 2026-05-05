export function stageLabel(roundEntry, stageType) {
  if (stageType === "prompt") {
    return roundEntry?.prompt_label || "提示词";
  }
  if (stageType === "test") {
    return "测试结果";
  }
  return "效果评估";
}

export function summarizePrompt(roundEntry) {
  if (!roundEntry?.prompt_content) {
    return "这一轮的提示词还在生成中。";
  }
  return "本轮用于验证的提示词已经准备好，可打开 Preview 查看完整 Markdown。";
}

export function summarizeTestResults(testResults) {
  if (!testResults?.length) {
    return "测试结果会按完成顺序持续汇总到这里。";
  }
  return `已完成 ${testResults.length} 条测试，可打开 Preview 查看逐条结果。`;
}

export function summarizeEvaluation(evaluation) {
  if (!evaluation) {
    return "评分和优化建议生成后，会在这里给出摘要。";
  }
  const suggestionCount = Array.isArray(evaluation.suggestions) ? evaluation.suggestions.length : 0;
  return `本轮评分 ${Number(evaluation.score).toFixed(1)} / 10，整理出 ${suggestionCount} 条可执行优化建议。`;
}

export function formatPromptMarkdown(roundEntry) {
  return roundEntry?.prompt_content || "本轮提示词还未生成。";
}

export function formatTestResultsMarkdown(testResults = []) {
  if (!testResults.length) {
    return "暂无测试结果。";
  }

  return testResults
    .map((item, index) => {
      return [
        `## 测试 ${index + 1}`,
        `### 输入`,
        item.user_input || "",
        `### 期望输出`,
        item.expected_output || "",
        `### 模型输出`,
        item.generated_output || "",
      ].join("\n\n");
    })
    .join("\n\n---\n\n");
}

export function formatEvaluationMarkdown(evaluation) {
  if (!evaluation) {
    return "暂无评估结果。";
  }

  const suggestions = Array.isArray(evaluation.suggestions) && evaluation.suggestions.length
    ? evaluation.suggestions.map((item) => `- ${item}`).join("\n")
    : "- 暂无明确修改建议。";

  return [
    `## 整体评分`,
    `${Number(evaluation.score).toFixed(1)} / 10`,
    `## 修改建议`,
    suggestions,
  ].join("\n\n");
}

export function formatRoundSummaryMarkdown(roundEntry) {
  if (!roundEntry) {
    return "暂无轮次详情。";
  }

  return [
    `# 第 ${roundEntry.round} 轮`,
    `## ${roundEntry.prompt_label || "提示词"}`,
    roundEntry.prompt_content || "暂无提示词内容。",
    `## 测试结果`,
    formatTestResultsMarkdown(roundEntry.test_results || []),
    `## 效果评估`,
    formatEvaluationMarkdown(roundEntry.evaluation),
  ].join("\n\n");
}

function wrapMarkdownBlock(markdown) {
  return [
    "```markdown",
    markdown || "暂无内容。",
    "```",
  ].join("\n");
}

function normalizeExportTrace(exportTrace = null) {
  return {
    session_id: exportTrace?.session_id ? String(exportTrace.session_id) : "unavailable",
    client_id: exportTrace?.client_id ? String(exportTrace.client_id) : "unavailable",
    trace_source: exportTrace?.trace_source ? String(exportTrace.trace_source) : "unknown",
  };
}

function buildMarkdownTraceFootnote(exportTrace = null) {
  const trace = normalizeExportTrace(exportTrace);
  return [
    "",
    "",
    "",
    "[//]: # (日志追踪信息)",
    `[//]: # (session_id: ${trace.session_id})`,
    `[//]: # (client_id: ${trace.client_id})`,
    `[//]: # (trace_source: ${trace.trace_source})`,
  ].join("\n");
}

function getRoundReportStatus(roundEntry) {
  if (roundEntry?.evaluation && roundEntry?.prompt_content) {
    return "completed";
  }
  return "interrupted";
}

function getRoundReportStatusLabel(status) {
  return status === "completed" ? "已完成" : "已中断";
}

function summarizeRoundReport(rounds = []) {
  return rounds.reduce(
    (summary, roundEntry) => {
      const status = getRoundReportStatus(roundEntry);
      if (status === "completed") {
        summary.completed_round_count += 1;
      } else {
        summary.interrupted_round_count += 1;
      }
      return summary;
    },
    {
      total_rounds: rounds.length,
      completed_round_count: 0,
      interrupted_round_count: 0,
    }
  );
}

export function formatPromptDownloadMarkdown(finalPromptText = "", exportTrace = null) {
  return `${finalPromptText || ""}${buildMarkdownTraceFootnote(exportTrace)}`;
}

export function formatWorkflowReportMarkdown(
  rounds = [],
  finalPromptText = "",
  finalScore = null,
  exportTrace = null
) {
  const summary = summarizeRoundReport(rounds);
  const header = [
    "# 提示词迭代报告",
    `- 导出时间：${new Date().toLocaleString()}`,
    `- 总轮次记录：${summary.total_rounds}`,
    `- 已完成轮次：${summary.completed_round_count}`,
    `- 中断轮次：${summary.interrupted_round_count}`,
    `- 最终评分：${finalScore == null ? "暂无" : `${Number(finalScore).toFixed(1)} / 10`}`,
  ].join("\n");

  const roundBlocks = rounds.length
    ? rounds.map((roundEntry) => {
      const status = getRoundReportStatus(roundEntry);
      return [
        `# 第 ${roundEntry.round} 轮`,
        `- 状态：${getRoundReportStatusLabel(status)}`,
        `## ${roundEntry.prompt_label || "提示词"}`,
        wrapMarkdownBlock(formatPromptMarkdown(roundEntry)),
        `## 测试结果`,
        wrapMarkdownBlock(formatTestResultsMarkdown(roundEntry.test_results || [])),
        `## 效果评估`,
        wrapMarkdownBlock(formatEvaluationMarkdown(roundEntry.evaluation)),
      ].join("\n\n");
    }).join("\n\n---\n\n")
    : "暂无轮次记录。";

  const finalBlock = [
    "# 最终提示词",
    wrapMarkdownBlock(finalPromptText || "暂无终版提示词。"),
  ].join("\n\n");

  return [header, roundBlocks, finalBlock].join("\n\n---\n\n") + buildMarkdownTraceFootnote(exportTrace);
}

export function buildWorkflowReportPayload(
  rounds = [],
  finalPromptText = "",
  finalScore = null,
  exportTrace = null
) {
  const summary = summarizeRoundReport(rounds);
  const trace = normalizeExportTrace(exportTrace);
  return {
    exported_at: new Date().toISOString(),
    session_id: trace.session_id,
    client_id: trace.client_id,
    trace_source: trace.trace_source,
    total_rounds: summary.total_rounds,
    completed_round_count: summary.completed_round_count,
    interrupted_round_count: summary.interrupted_round_count,
    final_score: finalScore == null ? null : Number(finalScore),
    final_prompt: finalPromptText || "",
    rounds: rounds.map((roundEntry) => ({
      round: roundEntry.round,
      status: getRoundReportStatus(roundEntry),
      prompt_source: roundEntry.prompt_source,
      prompt_label: roundEntry.prompt_label,
      prompt_content: roundEntry.prompt_content || "",
      test_results: Array.isArray(roundEntry.test_results) ? roundEntry.test_results : [],
      evaluation: roundEntry.evaluation ?? null,
    })),
  };
}

export function formatWorkflowReportJson(
  rounds = [],
  finalPromptText = "",
  finalScore = null,
  exportTrace = null
) {
  return JSON.stringify(
    buildWorkflowReportPayload(rounds, finalPromptText, finalScore, exportTrace),
    null,
    2
  );
}
