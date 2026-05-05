export const appState = {
  clientId: null,
  eventSource: null,
  currentSessionId: null,
  exportTrace: {
    session_id: null,
    client_id: null,
    trace_source: "stream_session",
  },
  sessionRequestController: null,
  runToken: 0,
  isRunning: false,
  finalPromptText: "",
  finalScore: null,
  isFinalEditing: false,
  currentView: {
    mode: "stage",
    title: "模型输出",
    meta: "右侧会实时展示当前阶段的完整内容。",
    markdown: "等待开始。",
    round: null,
  },
  rounds: [],
};

export function resetWorkflowState() {
  if (appState.eventSource) {
    appState.eventSource.close();
    appState.eventSource = null;
  }
  if (appState.sessionRequestController) {
    appState.sessionRequestController.abort();
    appState.sessionRequestController = null;
  }

  appState.currentSessionId = null;
  appState.exportTrace = {
    session_id: null,
    client_id: appState.clientId || null,
    trace_source: "stream_session",
  };
  appState.runToken += 1;
  appState.isRunning = false;
  appState.finalPromptText = "";
  appState.finalScore = null;
  appState.isFinalEditing = false;
  appState.currentView = {
    mode: "stage",
    title: "模型输出",
    meta: "右侧会实时展示当前阶段的完整内容。终版提示词、Markdown 报告和 JSON 报告都请及时保存到本地。",
    markdown: "等待开始。",
    round: null,
  };
  appState.rounds = [];
}

export function ensureRound(roundNumber) {
  let roundEntry = appState.rounds.find((item) => item.round === roundNumber);
  if (!roundEntry) {
    roundEntry = {
      round: roundNumber,
      prompt_source: roundNumber === 1 ? "initial_prompt" : "optimized_prompt",
      prompt_label: roundNumber === 1 ? "初版提示词" : "优化后提示词",
      prompt_content: "",
      test_results: [],
      evaluation: null,
      lifecycleStatus: "running",
      statusMessage: "等待开始",
    };
    appState.rounds.push(roundEntry);
    appState.rounds.sort((left, right) => left.round - right.round);
  }
  return roundEntry;
}
