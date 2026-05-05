import { renderMarkdownInto } from "../content/markdown.js";
import { renderMarkdownInto as renderMarkdownIntoSafe } from "../content/markdown_engine.js";
import {
  formatEvaluationMarkdown,
  formatPromptMarkdown,
  formatRoundSummaryMarkdown,
  formatTestResultsMarkdown,
  stageLabel,
  summarizeEvaluation,
  summarizePrompt,
  summarizeTestResults,
} from "../content/formatters.js";

export function renderOutput(elements, state) {
  const { outputTitle, outputMeta, outputBody, outputViewer, outputEditor, outputActions } = elements;
  const { currentView, isFinalEditing, finalPromptText } = state;
  const isFinalMode = currentView.mode === "final";

  outputTitle.textContent = currentView.title;
  outputMeta.textContent = currentView.meta;
  outputBody.classList.toggle("stage-mode", !isFinalMode);
  outputBody.classList.toggle("final-mode", isFinalMode);
  outputActions.classList.toggle("hidden", !isFinalMode);

  if (isFinalMode && isFinalEditing) {
    outputEditor.value = finalPromptText;
    outputEditor.classList.remove("hidden");
    outputViewer.classList.add("hidden");
    return;
  }

  outputEditor.classList.add("hidden");
  outputViewer.classList.remove("hidden");
  renderMarkdownIntoSafe(outputViewer, isFinalMode ? finalPromptText : currentView.markdown);
}

export function renderStatus(elements, statusText, badgeText) {
  elements.statusLine.textContent = statusText;
  elements.appStatusBadge.textContent = badgeText;
  elements.streamStatePill.textContent = badgeText;
  elements.streamStatePill.classList.toggle("muted", badgeText === "待开始" || badgeText === "已停止");
}

export function renderRoundDots(elements, state, handlers) {
  const { roundDots } = elements;
  roundDots.innerHTML = "";

  if (!state.rounds.length) {
    roundDots.classList.add("hidden");
    return;
  }

  roundDots.classList.remove("hidden");
  const currentRound = Number(
    state.currentView.round
      ?? ((state.currentView.title.match(/第 (\d+) 轮/) || [])[1] || 0)
  );

  state.rounds.forEach((roundEntry) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "iteration-dot";
    button.textContent = String(roundEntry.round);
    if (roundEntry.round === currentRound) {
      button.classList.add("active");
    } else if (roundEntry.evaluation) {
      button.classList.add("completed");
    }
    button.title = `查看第 ${roundEntry.round} 轮详情`;
    button.addEventListener("click", () => handlers.openRoundPreview(roundEntry));
    roundDots.appendChild(button);
  });
}

function createStageBlock({ title, summary, disabled = false, onPreview }) {
  const wrapper = document.createElement("section");
  wrapper.className = "stage-block";

  const header = document.createElement("div");
  header.className = "stage-block-header";

  const titleNode = document.createElement("div");
  titleNode.className = "stage-title";
  titleNode.textContent = title;

  const button = document.createElement("button");
  button.type = "button";
  button.className = "cyber-btn";
  button.textContent = "Preview";
  button.disabled = disabled;
  if (!disabled) {
    button.addEventListener("click", onPreview);
  }

  header.appendChild(titleNode);
  header.appendChild(button);

  const summaryNode = document.createElement("p");
  summaryNode.className = "stage-summary";
  summaryNode.textContent = summary;

  wrapper.appendChild(header);
  wrapper.appendChild(summaryNode);
  return wrapper;
}

export function renderLogTimeline(elements, state, handlers) {
  const { iterationResults } = elements;
  iterationResults.innerHTML = "";

  if (!state.rounds.length) {
    iterationResults.classList.add("empty-state");
    iterationResults.textContent = "运行后这里会按轮次整理三个过程，阶段块都可以单独 Preview。";
    return;
  }

  iterationResults.classList.remove("empty-state");

  state.rounds.forEach((roundEntry) => {
    const roundCard = document.createElement("article");
    roundCard.className = "log-round";

    const header = document.createElement("div");
    header.className = "log-round-header";

    const headingWrap = document.createElement("div");
    const title = document.createElement("h4");
    title.textContent = `第 ${roundEntry.round} 轮`;
    const meta = document.createElement("p");
    meta.className = "log-round-meta";
    meta.textContent = roundEntry.statusMessage || "等待处理。";
    headingWrap.appendChild(title);
    headingWrap.appendChild(meta);

    const scoreBadge = document.createElement("div");
    scoreBadge.className = "status-badge muted";
    scoreBadge.textContent = roundEntry.evaluation
      ? `${Number(roundEntry.evaluation.score).toFixed(1)} 分`
      : roundEntry.lifecycleStatus === "stopped"
        ? "已停止"
        : "进行中";

    header.appendChild(headingWrap);
    header.appendChild(scoreBadge);
    roundCard.appendChild(header);

    roundCard.appendChild(
      createStageBlock({
        title: stageLabel(roundEntry, "prompt"),
        summary: summarizePrompt(roundEntry),
        disabled: !roundEntry.prompt_content,
        onPreview: () => handlers.openStagePreview(`第 ${roundEntry.round} 轮 · ${stageLabel(roundEntry, "prompt")}`, formatPromptMarkdown(roundEntry)),
      })
    );

    roundCard.appendChild(
      createStageBlock({
        title: stageLabel(roundEntry, "test"),
        summary: summarizeTestResults(roundEntry.test_results),
        disabled: !roundEntry.test_results?.length,
        onPreview: () => handlers.openStagePreview(`第 ${roundEntry.round} 轮 · 测试结果`, formatTestResultsMarkdown(roundEntry.test_results || [])),
      })
    );

    roundCard.appendChild(
      createStageBlock({
        title: stageLabel(roundEntry, "evaluation"),
        summary: summarizeEvaluation(roundEntry.evaluation),
        disabled: !roundEntry.evaluation,
        onPreview: () => handlers.openStagePreview(`第 ${roundEntry.round} 轮 · 效果评估`, formatEvaluationMarkdown(roundEntry.evaluation)),
      })
    );

    iterationResults.appendChild(roundCard);
  });
}

export function openRoundPreviewContent(roundEntry) {
  return {
    modalTitle: `第 ${roundEntry.round} 轮详情`,
    sections: [
      {
        title: roundEntry.prompt_label || "提示词",
        markdown: formatPromptMarkdown(roundEntry),
      },
      {
        title: "测试结果",
        markdown: formatTestResultsMarkdown(roundEntry.test_results || []),
      },
      {
        title: "效果评估",
        markdown: formatEvaluationMarkdown(roundEntry.evaluation),
      },
    ],
  };
}

export function showToast(elements, message) {
  const { toast } = elements;
  toast.textContent = message;
  toast.classList.remove("hidden");
  window.clearTimeout(showToast._timer);
  showToast._timer = window.setTimeout(() => {
    toast.classList.add("hidden");
  }, 2400);
}
