import { formatEvaluationMarkdown, formatTestResultsMarkdown } from "../content/formatters.js";
import { createEditorModal, createPreviewModal } from "../ui/modals.js";
import {
  formatPromptDownloadMarkdown,
  formatWorkflowReportJson,
  formatWorkflowReportMarkdown,
} from "../content/formatters.js";
import {
  openRoundPreviewContent,
  renderLogTimeline,
  renderOutput,
  renderRoundDots,
  renderStatus,
  showToast,
} from "../ui/renderers.js";
import { appState, ensureRound, resetWorkflowState } from "./state.js";

const elements = {
  promptForm: document.getElementById("promptForm"),
  businessKnowledge: document.getElementById("businessKnowledge"),
  userInput: document.getElementById("userInput"),
  expectedOutput: document.getElementById("expectedOutput"),
  excelFile: document.getElementById("excelFile"),
  fileWrapper: document.getElementById("fileWrapper"),
  fileLabel: document.getElementById("fileLabel"),
  submitBtn: document.getElementById("submitBtn"),
  cancelBtn: document.getElementById("cancelBtn"),
  statusLine: document.getElementById("statusLine"),
  appStatusBadge: document.getElementById("appStatusBadge"),
  streamStatePill: document.getElementById("streamStatePill"),
  roundDots: document.getElementById("roundDots"),
  iterationResults: document.getElementById("iterationResults"),
  outputTitle: document.getElementById("outputTitle"),
  outputMeta: document.getElementById("outputMeta"),
  outputBody: document.getElementById("finalPrompt"),
  outputViewer: document.getElementById("outputViewer"),
  outputEditor: document.getElementById("outputEditor"),
  outputActions: document.getElementById("outputActions"),
  finalEditBtn: document.getElementById("finalEditBtn"),
  finalCopyBtn: document.getElementById("finalCopyBtn"),
  finalDownloadBtn: document.getElementById("finalDownloadBtn"),
  finalReportBtn: document.getElementById("finalReportBtn"),
  finalJsonBtn: document.getElementById("finalJsonBtn"),
  toast: document.getElementById("toast"),
  editorModal: document.getElementById("editorModal"),
  editorModalTitle: document.getElementById("editorModalTitle"),
  editorModalInput: document.getElementById("editorModalInput"),
  editorModalPreview: document.getElementById("editorModalPreview"),
  editorToggleBtn: document.getElementById("editorToggleBtn"),
  editorCloseBtn: document.getElementById("editorCloseBtn"),
  previewModal: document.getElementById("previewModal"),
  previewModalTitle: document.getElementById("previewModalTitle"),
  previewModalContent: document.getElementById("previewModalContent"),
  previewCloseBtn: document.getElementById("previewCloseBtn"),
};

const editorModal = createEditorModal({
  modal: elements.editorModal,
  title: elements.editorModalTitle,
  input: elements.editorModalInput,
  preview: elements.editorModalPreview,
  toggleButton: elements.editorToggleBtn,
  closeButton: elements.editorCloseBtn,
});

const previewModal = createPreviewModal({
  modal: elements.previewModal,
  title: elements.previewModalTitle,
  content: elements.previewModalContent,
  closeButton: elements.previewCloseBtn,
});

const CLIENT_ID_STORAGE_KEY = "prompt_generator_client_id";

function normalizeClientId(value) {
  return String(value || "")
    .trim()
    .replace(/[^A-Za-z0-9_.-]+/g, "_")
    .replace(/^[._-]+|[._-]+$/g, "")
    .slice(0, 80);
}

function createClientId() {
  if (globalThis.crypto?.randomUUID) {
    return `client_${globalThis.crypto.randomUUID()}`;
  }
  return `client_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
}

function getClientId() {
  if (appState.clientId) {
    return appState.clientId;
  }

  try {
    const storedClientId = normalizeClientId(globalThis.localStorage?.getItem(CLIENT_ID_STORAGE_KEY));
    if (storedClientId) {
      appState.clientId = storedClientId;
      return appState.clientId;
    }

    appState.clientId = createClientId();
    globalThis.localStorage?.setItem(CLIENT_ID_STORAGE_KEY, appState.clientId);
    return appState.clientId;
  } catch {
    appState.clientId = createClientId();
    return appState.clientId;
  }
}

function openStagePreview(modalTitle, markdown) {
  previewModal.open({ modalTitle, markdown });
}

function openRoundPreview(roundEntry) {
  previewModal.open(openRoundPreviewContent(roundEntry));
}

function setCurrentView({ mode = "stage", title, meta, markdown, round = null }) {
  appState.currentView = { mode, title, meta, markdown, round };
  if (mode !== "final") {
    appState.isFinalEditing = false;
  }
}

function rememberExportTrace(sessionId) {
  if (!sessionId) {
    return;
  }
  appState.exportTrace = {
    session_id: String(sessionId),
    client_id: getClientId(),
    trace_source: "stream_session",
  };
}

function syncFinalActionState() {
  const inFinalMode = appState.currentView.mode === "final";
  elements.finalEditBtn.disabled = !inFinalMode;
  elements.finalEditBtn.textContent = appState.isFinalEditing ? "Save" : "Edit";
  elements.finalCopyBtn.disabled = !inFinalMode || !appState.finalPromptText;
  elements.finalDownloadBtn.disabled = !inFinalMode || !appState.finalPromptText;
  elements.finalReportBtn.disabled = !inFinalMode || !appState.rounds.length;
  elements.finalJsonBtn.disabled = !inFinalMode || !appState.rounds.length;
}

function renderAll() {
  renderOutput(elements, appState);
  renderLogTimeline(elements, appState, { openStagePreview });
  renderRoundDots(elements, appState, { openRoundPreview });
  syncFinalActionState();
}

function closeEventSource() {
  if (appState.eventSource) {
    appState.eventSource.close();
    appState.eventSource = null;
  }
}

function setRunningState(isRunning) {
  appState.isRunning = isRunning;
  elements.submitBtn.disabled = isRunning;
  elements.cancelBtn.disabled = !isRunning;
  elements.cancelBtn.classList.toggle("hidden", !isRunning);
}

function resetUiState() {
  resetWorkflowState();
  renderStatus(elements, "准备就绪。填写规则和一个核心示例后，我们就可以开始迭代。", "待开始");
  setRunningState(false);
  renderAll();
}

function updateStatus(statusText, badgeText = "运行中") {
  renderStatus(elements, statusText, badgeText);
}

function syncSelectedFileState() {
  const fileName = elements.excelFile.files[0]?.name;
  if (fileName) {
    elements.fileLabel.textContent = `[ ${fileName} ]`;
    elements.fileWrapper.classList.add("has-file");
    return;
  }

  elements.fileLabel.textContent = "[ 点击上传或拖拽 Excel 文件 ]";
  elements.fileWrapper.classList.remove("has-file");
}

function stageSummaryLabel(stage) {
  if (stage === "prompt") {
    return "生成中";
  }
  if (stage === "test") {
    return "验证中";
  }
  if (stage === "evaluation") {
    return "评估中";
  }
  return "运行中";
}

function normalizeRoundPayload(roundPayload) {
  const roundEntry = ensureRound(roundPayload.round);
  roundEntry.prompt_source = roundPayload.prompt_source ?? roundEntry.prompt_source;
  roundEntry.prompt_label = roundPayload.prompt_label ?? roundEntry.prompt_label;
  roundEntry.prompt_content = roundPayload.prompt_content ?? roundEntry.prompt_content;
  roundEntry.test_results = Array.isArray(roundPayload.test_results) ? roundPayload.test_results : roundEntry.test_results;
  roundEntry.evaluation = roundPayload.evaluation ?? roundEntry.evaluation;
  roundEntry.lifecycleStatus = roundEntry.evaluation ? "completed" : roundEntry.lifecycleStatus;
  roundEntry.statusMessage = roundEntry.evaluation
    ? `这一轮已经完成，评分 ${Number(roundEntry.evaluation.score).toFixed(1)} / 10。`
    : roundEntry.statusMessage;
  return roundEntry;
}

function handleStatusEvent(payload) {
  if (payload.round) {
    const roundEntry = ensureRound(payload.round);
    roundEntry.lifecycleStatus = "running";
    roundEntry.statusMessage = payload.message;
  }
  updateStatus(payload.message, stageSummaryLabel(payload.stage));
  renderAll();
}

function handleRoundPromptEvent(payload) {
  const roundEntry = ensureRound(payload.round);
  roundEntry.lifecycleStatus = "running";
  roundEntry.prompt_source = payload.prompt_source;
  roundEntry.prompt_label = payload.prompt_label;
  roundEntry.prompt_content = payload.prompt_content;
  roundEntry.statusMessage = `${payload.prompt_label}已准备好，马上开始逐条验证。`;

  setCurrentView({
    mode: "stage",
    title: `第 ${payload.round} 轮 · ${payload.prompt_label}`,
    meta: `第 ${payload.round} 轮将使用这版提示词进入测试。你也可以在左侧日志中随时回看。`,
    markdown: payload.prompt_content,
    round: payload.round,
  });

  updateStatus(`第 ${payload.round} 轮提示词已准备好，接下来开始逐条验证。`, "生成完成");
  renderAll();
}

function handleTestResultEvent(payload) {
  const roundEntry = ensureRound(payload.round);
  roundEntry.lifecycleStatus = "running";
  const nextResults = Array.isArray(roundEntry.test_results) ? [...roundEntry.test_results] : [];
  nextResults[payload.index - 1] = {
    user_input: payload.user_input,
    expected_output: payload.expected_output,
    generated_output: payload.generated_output,
  };
  roundEntry.test_results = nextResults.filter(Boolean);
  roundEntry.statusMessage = `正在验证这版提示词，已完成 ${payload.index} / ${payload.total} 条。`;

  setCurrentView({
    mode: "stage",
    title: `第 ${payload.round} 轮 · 测试结果`,
    meta: `当前正在逐条返回测试结果，已完成 ${payload.index} / ${payload.total} 条。`,
    markdown: formatTestResultsMarkdown(roundEntry.test_results),
    round: payload.round,
  });

  updateStatus(`第 ${payload.round} 轮验证进行中，已完成 ${payload.index} / ${payload.total} 条。`, "验证中");
  renderAll();
}

function handleEvaluationEvent(payload) {
  const roundEntry = ensureRound(payload.round);
  roundEntry.lifecycleStatus = "completed";
  roundEntry.evaluation = payload.evaluation;
  roundEntry.statusMessage = `这一轮的评估已完成，当前评分 ${Number(payload.evaluation.score).toFixed(1)} / 10。`;

  setCurrentView({
    mode: "stage",
    title: `第 ${payload.round} 轮 · 效果评估`,
    meta: `这一轮的测试已经汇总完成，下面是评分和优化建议。`,
    markdown: formatEvaluationMarkdown(payload.evaluation),
    round: payload.round,
  });

  updateStatus(`第 ${payload.round} 轮评估完成，正在判断是否进入下一轮。`, "评估完成");
  renderAll();
}

function handleRoundCompleteEvent(payload) {
  normalizeRoundPayload(payload);
  renderAll();
}

function findLatestEvaluatedRound() {
  for (let index = appState.rounds.length - 1; index >= 0; index -= 1) {
    const roundEntry = appState.rounds[index];
    if (roundEntry?.evaluation && roundEntry?.prompt_content) {
      return roundEntry;
    }
  }
  return null;
}

function markLatestActiveRoundStopped() {
  for (let index = appState.rounds.length - 1; index >= 0; index -= 1) {
    const roundEntry = appState.rounds[index];
    const hasProgress = Boolean(
      roundEntry?.prompt_content
      || roundEntry?.test_results?.length
      || (roundEntry?.statusMessage && roundEntry.statusMessage !== "等待开始")
    );
    if (hasProgress && !roundEntry?.evaluation) {
      roundEntry.lifecycleStatus = "stopped";
      roundEntry.statusMessage = "本轮任务已停止。";
      return roundEntry;
    }
  }
  return null;
}

function showStoppedPromptSnapshot() {
  const latestEvaluatedRound = findLatestEvaluatedRound();
  if (!latestEvaluatedRound?.prompt_content) {
    return false;
  }

  appState.finalPromptText = latestEvaluatedRound.prompt_content;
  appState.finalScore = latestEvaluatedRound.evaluation.score;
  appState.isFinalEditing = false;

  setCurrentView({
    mode: "final",
    title: "停止时最近已评估的提示词",
    meta: `任务已停止，当前保留第 ${latestEvaluatedRound.round} 轮已完成评估的${latestEvaluatedRound.prompt_label}，评分 ${Number(latestEvaluatedRound.evaluation.score).toFixed(1)} / 10。你仍可继续编辑、复制或导出当前结果。`,
    markdown: appState.finalPromptText,
    round: latestEvaluatedRound.round,
  });

  return true;
}

function handleFinalResultEvent(payload) {
  if (Array.isArray(payload.rounds)) {
    appState.rounds = [];
    payload.rounds.forEach((roundPayload) => normalizeRoundPayload(roundPayload));
  }

  rememberExportTrace(appState.currentSessionId);
  appState.currentSessionId = null;
  appState.sessionRequestController = null;
  appState.finalPromptText = payload.final_prompt || "";
  appState.finalScore = payload.final_score ?? null;
  appState.isFinalEditing = false;

  setCurrentView({
    mode: "final",
    title: "最终提示词",
    meta: `共完成 ${payload.total_rounds} 轮，最终评分 ${Number(payload.final_score).toFixed(1)} / 10。结果不会在后端保存，请及时复制或导出。`,
    markdown: appState.finalPromptText,
    round: payload.total_rounds,
  });

  updateStatus("最终提示词已经生成，右侧可直接编辑、复制、下载或导出 Markdown / JSON 报告。", "已完成");
  setRunningState(false);
  closeEventSource();
  renderAll();
}

function handleErrorEvent(payload) {
  appState.currentSessionId = null;
  appState.sessionRequestController = null;
  updateStatus(payload.message || "运行失败。", "异常");
  showToast(elements, payload.message || "运行失败，请稍后重试。");
  setRunningState(false);
  closeEventSource();
  renderAll();
}

function handleStreamData(payload) {
  switch (payload.type) {
    case "status":
      handleStatusEvent(payload);
      break;
    case "round_prompt":
      handleRoundPromptEvent(payload);
      break;
    case "test_result":
      handleTestResultEvent(payload);
      break;
    case "evaluation":
      handleEvaluationEvent(payload);
      break;
    case "round_complete":
      handleRoundCompleteEvent(payload);
      break;
    case "final_result":
      handleFinalResultEvent(payload);
      break;
    case "error":
      handleErrorEvent(payload);
      break;
    default:
      break;
  }
}

function isAbortError(error) {
  return error?.name === "AbortError";
}

function downloadTextFile(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

async function createStreamSession(signal) {
  const businessKnowledge = elements.businessKnowledge.value.trim();
  const userInput = elements.userInput.value.trim();
  const expectedOutput = elements.expectedOutput.value.trim();

  if (!businessKnowledge || !userInput || !expectedOutput) {
    throw new Error("业务规则、示例输入和期望输出不能为空。请先补充完整。");
  }

  const formData = new FormData();
  formData.append("businessKnowledge", businessKnowledge);
  formData.append("userInput", userInput);
  formData.append("expectedOutput", expectedOutput);
  formData.append("client_id", getClientId());
  if (elements.excelFile.files[0]) {
    formData.append("excelFile", elements.excelFile.files[0]);
  }

  const response = await fetch("/api/v1/generate-prompt-stream", {
    method: "POST",
    body: formData,
    signal,
  });

  if (!response.ok) {
    let detail = "创建流式会话失败。";
    try {
      const errorPayload = await response.json();
      detail = errorPayload.detail || detail;
    } catch {
      // ignore json parse failure
    }
    throw new Error(detail);
  }

  return response.json();
}

async function requestStreamCancel(sessionId) {
  const formData = new FormData();
  formData.append("session_id", sessionId);
  formData.append("client_id", getClientId());

  const response = await fetch("/api/v1/generate-prompt-stream/cancel", {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    let detail = "停止本轮任务失败。";
    try {
      const errorPayload = await response.json();
      detail = errorPayload.detail || detail;
    } catch {
      // ignore json parse failure
    }
    throw new Error(detail);
  }

  return response.json();
}

async function fetchStreamSessionStatus(sessionId) {
  const response = await fetch(
    `/api/v1/generate-prompt-stream/status?session_id=${encodeURIComponent(sessionId)}&client_id=${encodeURIComponent(getClientId())}`
  );

  if (!response.ok) {
    let detail = "无法确认本轮任务状态。";
    try {
      const errorPayload = await response.json();
      detail = errorPayload.detail || detail;
    } catch {
      // ignore json parse failure
    }
    throw new Error(detail);
  }

  return response.json();
}

function handleStoppedState(message) {
  rememberExportTrace(appState.currentSessionId);
  appState.currentSessionId = null;
  appState.sessionRequestController = null;
  markLatestActiveRoundStopped();
  showStoppedPromptSnapshot();
  updateStatus(message, "已停止");
  setRunningState(false);
  closeEventSource();
  renderAll();
}

async function resolveTerminalStateAfterDisconnect(sessionId, runToken) {
  try {
    const statusPayload = await fetchStreamSessionStatus(sessionId);

    if (
      appState.runToken !== runToken ||
      !appState.isRunning ||
      appState.currentSessionId !== sessionId
    ) {
      return;
    }

    if (statusPayload.status === "completed") {
      if (statusPayload.terminal_payload?.type === "final_result") {
        handleFinalResultEvent(statusPayload.terminal_payload);
        return;
      }
      handleErrorEvent({ message: "任务已完成，但终版结果未能同步到页面。" });
      return;
    }

    if (statusPayload.status === "failed") {
      if (statusPayload.terminal_payload?.type === "error") {
        handleErrorEvent(statusPayload.terminal_payload);
        return;
      }
      handleErrorEvent({
        message: statusPayload.error_message || "本轮任务运行失败。",
      });
      return;
    }

    if (statusPayload.status === "canceled") {
      handleStoppedState("本轮任务已停止。");
      showToast(elements, "本轮任务已停止。");
      return;
    }

    if (statusPayload.status === "processing") {
      try {
        await requestStreamCancel(sessionId);
      } catch {
        // ignore cancellation failure during disconnect fallback
      }

      if (
        appState.runToken !== runToken ||
        !appState.isRunning ||
        appState.currentSessionId !== sessionId
      ) {
        return;
      }

      handleStoppedState("SSE 连接已断开，后端任务已停止。请重新开始本轮任务。");
      showToast(elements, "连接已断开，本轮任务已停止。");
      return;
    }

    handleErrorEvent({ message: "SSE 连接已断开，未能确认本轮任务终态。" });
  } catch (error) {
    if (
      appState.runToken !== runToken ||
      !appState.isRunning ||
      appState.currentSessionId !== sessionId
    ) {
      return;
    }
    handleErrorEvent({
      message: error.message || "SSE 连接已断开，且无法确认后端状态。",
    });
  }
}

async function startWorkflow(event) {
  event.preventDefault();
  resetWorkflowState();
  const runToken = appState.runToken;
  const sessionRequestController = new AbortController();
  appState.sessionRequestController = sessionRequestController;
  setRunningState(true);
  updateStatus("正在创建流式会话并准备开始迭代。", "准备中");
  renderAll();

  try {
    const session = await createStreamSession(sessionRequestController.signal);
    if (appState.sessionRequestController === sessionRequestController) {
      appState.sessionRequestController = null;
    }

    if (appState.runToken !== runToken || !appState.isRunning) {
      try {
        await requestStreamCancel(session.session_id);
      } catch {
        // ignore late cancellation failure for abandoned runs
      }
      return;
    }

    appState.currentSessionId = session.session_id;
    rememberExportTrace(session.session_id);
    const eventSource = new EventSource(
      `/api/v1/generate-prompt-stream?session_id=${encodeURIComponent(session.session_id)}&client_id=${encodeURIComponent(getClientId())}`
    );
    appState.eventSource = eventSource;

    eventSource.onmessage = (sourceEvent) => {
      if (appState.runToken !== runToken) {
        return;
      }
      try {
        handleStreamData(JSON.parse(sourceEvent.data));
      } catch {
        handleErrorEvent({ message: "流式响应解析失败。" });
      }
    };

    eventSource.onerror = () => {
      if (appState.runToken !== runToken || !appState.isRunning) {
        return;
      }
      closeEventSource();
      void resolveTerminalStateAfterDisconnect(session.session_id, runToken);
    };
  } catch (error) {
    if (appState.sessionRequestController === sessionRequestController) {
      appState.sessionRequestController = null;
    }
    if (isAbortError(error) && (appState.runToken !== runToken || !appState.isRunning)) {
      return;
    }
    handleErrorEvent({ message: error.message });
  }
}

async function cancelWorkflow() {
  if (!appState.isRunning && !appState.sessionRequestController) {
    return;
  }

  const sessionId = appState.currentSessionId;
  const sessionRequestController = appState.sessionRequestController;
  appState.runToken += 1;

  if (sessionRequestController) {
    sessionRequestController.abort();
    appState.sessionRequestController = null;
  }

  closeEventSource();
  rememberExportTrace(sessionId);
  appState.currentSessionId = null;
  setRunningState(false);
  markLatestActiveRoundStopped();
  showStoppedPromptSnapshot();
  updateStatus(
    sessionId
      ? "正在停止本轮任务，后端会尽快结束当前阶段。"
      : "已取消本轮任务创建请求。",
    "已停止"
  );
  renderAll();

  if (!sessionId) {
    showToast(elements, "本轮任务已停止。");
    return;
  }

  try {
    await requestStreamCancel(sessionId);
    updateStatus("已停止本轮任务，后端已收到取消请求。", "已停止");
    showToast(elements, "本轮任务已停止。");
  } catch (error) {
    updateStatus("已停止前端接收结果，后端取消请求未确认。", "已停止");
    showToast(elements, error.message || "停止请求发送失败，请稍后确认任务状态。");
  }
  renderAll();
}

function bindPreviewButtons() {
  document.querySelectorAll(".preview-trigger").forEach((button) => {
    button.addEventListener("click", () => {
      const field = document.getElementById(button.dataset.field);
      editorModal.open({
        modalTitle: button.dataset.title || "Document.md",
        value: field.value,
        onSave: (nextValue) => {
          field.value = nextValue;
        },
      });
    });
  });
}

function bindFileInput() {
  elements.excelFile.addEventListener("change", syncSelectedFileState);
}

function bindFinalActions() {
  elements.finalEditBtn.addEventListener("click", () => {
    if (appState.currentView.mode !== "final") {
      return;
    }
    if (!appState.isFinalEditing) {
      appState.isFinalEditing = true;
      renderAll();
      return;
    }

    appState.finalPromptText = elements.outputEditor.value;
    appState.isFinalEditing = false;
    renderAll();
    showToast(elements, "终版提示词只保存在当前页面状态，请及时复制、下载或导出 Markdown / JSON 报告。");
  });

  elements.finalCopyBtn.addEventListener("click", async () => {
    if (!appState.finalPromptText) {
      return;
    }
    try {
      await navigator.clipboard.writeText(appState.finalPromptText);
      showToast(elements, "终版提示词已复制到剪贴板。");
    } catch {
      showToast(elements, "复制失败，请检查浏览器权限。");
    }
  });

  elements.finalDownloadBtn.addEventListener("click", () => {
    if (!appState.finalPromptText) {
      return;
    }
    const promptMarkdown = formatPromptDownloadMarkdown(
      appState.finalPromptText,
      appState.exportTrace
    );
    downloadTextFile("optimized-prompt.md", promptMarkdown, "text/markdown;charset=utf-8");
  });

  elements.finalReportBtn.addEventListener("click", () => {
    if (!appState.rounds.length) {
      return;
    }
    const reportMarkdown = formatWorkflowReportMarkdown(
      appState.rounds,
      appState.finalPromptText,
      appState.finalScore,
      appState.exportTrace
    );
    downloadTextFile(
      "prompt-iteration-report.md",
      reportMarkdown,
      "text/markdown;charset=utf-8"
    );
    showToast(elements, "整轮迭代报告已下载到本地。");
  });

  elements.finalJsonBtn.addEventListener("click", () => {
    if (!appState.rounds.length) {
      return;
    }
    const reportJson = formatWorkflowReportJson(
      appState.rounds,
      appState.finalPromptText,
      appState.finalScore,
      appState.exportTrace
    );
    downloadTextFile(
      "prompt-iteration-report.json",
      reportJson,
      "application/json;charset=utf-8"
    );
    showToast(elements, "整轮 JSON 报告已下载到本地。");
  });
}

function init() {
  getClientId();
  bindFileInput();
  bindPreviewButtons();
  bindFinalActions();
  elements.promptForm.addEventListener("submit", startWorkflow);
  elements.cancelBtn.addEventListener("click", cancelWorkflow);
  syncSelectedFileState();
  resetUiState();
}

init();

