from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend smoke check")
def test_frontend_app_initializes_with_minimal_dom():
    project_root = Path(__file__).resolve().parents[2]
    script = textwrap.dedent(
        """
        import path from "node:path";
        import { pathToFileURL } from "node:url";

        class FakeClassList {
          constructor() {
            this._tokens = new Set();
          }

          add(...tokens) {
            tokens.filter(Boolean).forEach((token) => this._tokens.add(token));
          }

          remove(...tokens) {
            tokens.forEach((token) => this._tokens.delete(token));
          }

          toggle(token, force) {
            if (force === true) {
              this._tokens.add(token);
              return true;
            }
            if (force === false) {
              this._tokens.delete(token);
              return false;
            }
            if (this._tokens.has(token)) {
              this._tokens.delete(token);
              return false;
            }
            this._tokens.add(token);
            return true;
          }
        }

        class FakeElement {
          constructor(id) {
            this.id = id;
            this.value = "";
            this.files = [];
            this.textContent = "";
            this._innerHTML = "";
            this.disabled = false;
            this.dataset = {};
            this.attributes = {};
            this.children = [];
            this.className = "";
            this.classList = new FakeClassList();
            this.listeners = {};
          }

          addEventListener(type, handler) {
            this.listeners[type] = handler;
          }

          appendChild(child) {
            this.children.push(child);
            return child;
          }

          get innerHTML() {
            return this._innerHTML;
          }

          set innerHTML(value) {
            this._innerHTML = value;
            this.children = [];
          }

          setAttribute(name, value) {
            this.attributes[name] = value;
          }
        }

        const elementIds = [
          "promptForm",
          "businessKnowledge",
          "userInput",
          "expectedOutput",
          "excelFile",
          "fileWrapper",
          "fileLabel",
          "submitBtn",
          "cancelBtn",
          "statusLine",
          "appStatusBadge",
          "streamStatePill",
          "roundDots",
          "iterationResults",
          "outputTitle",
          "outputMeta",
          "finalPrompt",
          "outputViewer",
          "outputEditor",
          "outputActions",
          "finalEditBtn",
          "finalCopyBtn",
          "finalDownloadBtn",
          "finalReportBtn",
          "finalJsonBtn",
          "toast",
          "editorModal",
          "editorModalTitle",
          "editorModalInput",
          "editorModalPreview",
          "editorToggleBtn",
          "editorCloseBtn",
          "previewModal",
          "previewModalTitle",
          "previewModalContent",
          "previewCloseBtn",
        ];

        const elements = new Map(elementIds.map((id) => [id, new FakeElement(id)]));
        const previewButtons = [
          ["businessKnowledge", "BusinessRules.md"],
          ["userInput", "ExampleInput.md"],
          ["expectedOutput", "ExpectedOutput.md"],
        ].map(([field, title], index) => {
          const button = new FakeElement(`preview-${index}`);
          button.dataset = { field, title };
          return button;
        });

        globalThis.document = {
          getElementById(id) {
            return elements.get(id) ?? null;
          },
          querySelectorAll(selector) {
            if (selector === ".preview-trigger") {
              return previewButtons;
            }
            return [];
          },
          createElement(tagName) {
            return new FakeElement(tagName);
          },
        };

        globalThis.window = {
          clearTimeout() {},
          setTimeout() { return 1; },
        };

        Object.defineProperty(globalThis, "navigator", {
          value: {
            clipboard: {
              async writeText() {},
            },
          },
          configurable: true,
        });

        globalThis.DOMParser = class {
          parseFromString(source) {
            const body = {
              innerHTML: source.replace(/^<body>/, "").replace(/<\\/body>$/, ""),
              querySelectorAll() {
                return [];
              },
            };
            return { body };
          }
        };

        await import(pathToFileURL(path.resolve("frontend/assets/js/core/app.js")).href);

        if (!elements.get("statusLine").textContent.includes("准备就绪")) {
          throw new Error("statusLine was not initialized");
        }
        if (elements.get("submitBtn").disabled !== false) {
          throw new Error("submit button should be enabled after init");
        }
        if (elements.get("cancelBtn").disabled !== true) {
          throw new Error("cancel button should be disabled after init");
        }
        if (!elements.get("promptForm").listeners.submit) {
          throw new Error("submit handler was not bound");
        }
        if (!elements.get("cancelBtn").listeners.click) {
          throw new Error("cancel handler was not bound");
        }
        if (!elements.get("finalReportBtn").listeners.click) {
          throw new Error("report download handler was not bound");
        }
        if (!elements.get("finalJsonBtn").listeners.click) {
          throw new Error("json download handler was not bound");
        }
        """
    )

    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=project_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    if result.returncode != 0:
        raise AssertionError(
            "frontend smoke check failed\\n"
            f"stdout:\\n{result.stdout}\\n"
            f"stderr:\\n{result.stderr}"
        )


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend smoke check")
def test_cancel_keeps_last_evaluated_prompt_snapshot_and_actions():
    project_root = Path(__file__).resolve().parents[2]
    script = textwrap.dedent(
        """
        import path from "node:path";
        import { pathToFileURL } from "node:url";

        class FakeClassList {
          constructor() {
            this._tokens = new Set();
          }

          add(...tokens) {
            tokens.filter(Boolean).forEach((token) => this._tokens.add(token));
          }

          remove(...tokens) {
            tokens.forEach((token) => this._tokens.delete(token));
          }

          toggle(token, force) {
            if (force === true) {
              this._tokens.add(token);
              return true;
            }
            if (force === false) {
              this._tokens.delete(token);
              return false;
            }
            if (this._tokens.has(token)) {
              this._tokens.delete(token);
              return false;
            }
            this._tokens.add(token);
            return true;
          }

          contains(token) {
            return this._tokens.has(token);
          }
        }

        class FakeElement {
          constructor(id) {
            this.id = id;
            this.value = "";
            this.files = [];
            this.textContent = "";
            this._innerHTML = "";
            this.disabled = false;
            this.dataset = {};
            this.attributes = {};
            this.children = [];
            this.className = "";
            this.classList = new FakeClassList();
            this.listeners = {};
          }

          addEventListener(type, handler) {
            this.listeners[type] = handler;
          }

          appendChild(child) {
            this.children.push(child);
            return child;
          }

          get innerHTML() {
            return this._innerHTML;
          }

          set innerHTML(value) {
            this._innerHTML = value;
            this.children = [];
          }

          setAttribute(name, value) {
            this.attributes[name] = value;
          }
        }

        class FakeResponse {
          constructor(ok, payload) {
            this.ok = ok;
            this._payload = payload;
          }

          async json() {
            return this._payload;
          }
        }

        const elementIds = [
          "promptForm",
          "businessKnowledge",
          "userInput",
          "expectedOutput",
          "excelFile",
          "fileWrapper",
          "fileLabel",
          "submitBtn",
          "cancelBtn",
          "statusLine",
          "appStatusBadge",
          "streamStatePill",
          "roundDots",
          "iterationResults",
          "outputTitle",
          "outputMeta",
          "finalPrompt",
          "outputViewer",
          "outputEditor",
          "outputActions",
          "finalEditBtn",
          "finalCopyBtn",
          "finalDownloadBtn",
          "finalReportBtn",
          "finalJsonBtn",
          "toast",
          "editorModal",
          "editorModalTitle",
          "editorModalInput",
          "editorModalPreview",
          "editorToggleBtn",
          "editorCloseBtn",
          "previewModal",
          "previewModalTitle",
          "previewModalContent",
          "previewCloseBtn",
        ];

        const elements = new Map(elementIds.map((id) => [id, new FakeElement(id)]));
        const previewButtons = [
          ["businessKnowledge", "BusinessRules.md"],
          ["userInput", "ExampleInput.md"],
          ["expectedOutput", "ExpectedOutput.md"],
        ].map(([field, title], index) => {
          const button = new FakeElement(`preview-${index}`);
          button.dataset = { field, title };
          return button;
        });

        globalThis.document = {
          getElementById(id) {
            return elements.get(id) ?? null;
          },
          querySelectorAll(selector) {
            if (selector === ".preview-trigger") {
              return previewButtons;
            }
            return [];
          },
          createElement(tagName) {
            return new FakeElement(tagName);
          },
        };

        globalThis.window = {
          clearTimeout() {},
          setTimeout() { return 1; },
        };

        Object.defineProperty(globalThis, "navigator", {
          value: {
            clipboard: {
              async writeText() {},
            },
          },
          configurable: true,
        });

        globalThis.DOMParser = class {
          parseFromString(source) {
            const body = {
              innerHTML: source.replace(/^<body>/, "").replace(/<\\/body>$/, ""),
              querySelectorAll() {
                return [];
              },
            };
            return { body };
          }
        };

        globalThis.FormData = class {
          constructor() {
            this.entries = [];
          }

          append(key, value) {
            this.entries.push([key, value]);
          }
        };

        let lastEventSource = null;
        globalThis.EventSource = class {
          constructor(url) {
            this.url = url;
            this.onmessage = null;
            this.onerror = null;
            this.closed = false;
            lastEventSource = this;
          }

          close() {
            this.closed = true;
          }
        };

        globalThis.fetch = async (url, options = {}) => {
          if (url === "/api/v1/generate-prompt-stream" && options.method === "POST") {
            return new FakeResponse(true, { session_id: "session-1" });
          }
          if (url === "/api/v1/generate-prompt-stream/cancel" && options.method === "POST") {
            return new FakeResponse(true, { session_id: "session-1", status: "canceled" });
          }
          throw new Error(`unexpected fetch: ${url}`);
        };

        await import(pathToFileURL(path.resolve("frontend/assets/js/core/app.js")).href);

        elements.get("businessKnowledge").value = "规则";
        elements.get("userInput").value = "输入";
        elements.get("expectedOutput").value = "输出";

        await elements.get("promptForm").listeners.submit({
          preventDefault() {},
        });

        if (!lastEventSource || typeof lastEventSource.onmessage !== "function") {
          throw new Error("event source was not initialized");
        }

        lastEventSource.onmessage({
          data: JSON.stringify({
            type: "round_prompt",
            round: 1,
            prompt_source: "initial_prompt",
            prompt_label: "初版提示词",
            prompt_content: "## 角色\\n\\n地址助手 V1",
          }),
        });
        lastEventSource.onmessage({
          data: JSON.stringify({
            type: "evaluation",
            round: 1,
            evaluation: {
              score: 8.6,
              suggestions: ["补强边界条件"],
            },
          }),
        });
        lastEventSource.onmessage({
          data: JSON.stringify({
            type: "round_prompt",
            round: 2,
            prompt_source: "optimized_prompt",
            prompt_label: "优化后提示词",
            prompt_content: "## 角色\\n\\n地址助手 V2",
          }),
        });

        await elements.get("cancelBtn").listeners.click();

        if (elements.get("outputTitle").textContent !== "停止时最近已评估的提示词") {
          throw new Error(`unexpected output title: ${elements.get("outputTitle").textContent}`);
        }
        if (!elements.get("outputMeta").textContent.includes("第 1 轮")) {
          throw new Error("output meta did not mention the last evaluated round");
        }
        if (elements.get("outputActions").classList.contains("hidden")) {
          throw new Error("output actions should remain visible after cancel");
        }
        if (elements.get("finalEditBtn").disabled) {
          throw new Error("edit button should stay enabled after cancel");
        }
        if (elements.get("finalDownloadBtn").disabled) {
          throw new Error("download markdown button should stay enabled after cancel");
        }
        if (elements.get("finalReportBtn").disabled) {
          throw new Error("download report button should stay enabled after cancel");
        }
        if (!elements.get("outputViewer").innerHTML.includes("地址助手 V1")) {
          throw new Error("last evaluated prompt snapshot was not rendered");
        }
        if (elements.get("outputViewer").innerHTML.includes("地址助手 V2")) {
          throw new Error("unfinished prompt should not replace the last evaluated snapshot");
        }
        const stoppedRoundBadge = elements.get("iterationResults").children[1].children[0].children[1];
        if (stoppedRoundBadge.textContent !== "已停止") {
          throw new Error(`unfinished round badge should be 已停止, got: ${stoppedRoundBadge.textContent}`);
        }
      """
    )

    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=project_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    if result.returncode != 0:
        raise AssertionError(
            "frontend cancel snapshot check failed\\n"
            f"stdout:\\n{result.stdout}\\n"
            f"stderr:\\n{result.stderr}"
        )


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend smoke check")
def test_report_export_distinguishes_completed_and_interrupted_rounds():
    project_root = Path(__file__).resolve().parents[2]
    script = textwrap.dedent(
        """
        import path from "node:path";
        import { pathToFileURL } from "node:url";

        const module = await import(
          pathToFileURL(path.resolve("frontend/assets/js/content/formatters.js")).href
        );

        const rounds = [
          {
            round: 1,
            prompt_source: "initial_prompt",
            prompt_label: "初版提示词",
            prompt_content: "## 角色\\n\\n地址助手 V1",
            test_results: [
              {
                user_input: "上海市徐汇区",
                expected_output: "上海 徐汇",
                generated_output: "上海 徐汇",
              },
            ],
            evaluation: {
              score: 8.6,
              suggestions: ["补充边界条件"],
            },
          },
          {
            round: 2,
            prompt_source: "optimized_prompt",
            prompt_label: "优化后提示词",
            prompt_content: "## 角色\\n\\n地址助手 V2",
            test_results: [],
            evaluation: null,
          },
        ];

        const payload = module.buildWorkflowReportPayload(rounds, "## 角色\\n\\n地址助手 V1", 8.6);
        if (payload.total_rounds !== 2) {
          throw new Error(`unexpected total_rounds: ${payload.total_rounds}`);
        }
        if (payload.completed_round_count !== 1) {
          throw new Error(`unexpected completed_round_count: ${payload.completed_round_count}`);
        }
        if (payload.interrupted_round_count !== 1) {
          throw new Error(`unexpected interrupted_round_count: ${payload.interrupted_round_count}`);
        }
        if (payload.rounds[0].status !== "completed") {
          throw new Error(`round 1 status should be completed, got: ${payload.rounds[0].status}`);
        }
        if (payload.rounds[1].status !== "interrupted") {
          throw new Error(`round 2 status should be interrupted, got: ${payload.rounds[1].status}`);
        }

        const markdown = module.formatWorkflowReportMarkdown(rounds, "## 角色\\n\\n地址助手 V1", 8.6);
        if (!markdown.includes("- 已完成轮次：1")) {
          throw new Error("markdown report did not include completed round count");
        }
        if (!markdown.includes("- 中断轮次：1")) {
          throw new Error("markdown report did not include interrupted round count");
        }
        if (!markdown.includes("- 状态：已中断")) {
          throw new Error("markdown report did not include interrupted round status");
        }
      """
    )

    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=project_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    if result.returncode != 0:
        raise AssertionError(
            "frontend report export check failed\\n"
            f"stdout:\\n{result.stdout}\\n"
            f"stderr:\\n{result.stderr}"
        )
