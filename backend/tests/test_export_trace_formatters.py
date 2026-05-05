from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend formatter checks")
def test_export_artifacts_include_session_trace():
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
        ];

        const exportTrace = {
          session_id: "session-1",
          client_id: "client-1",
          trace_source: "stream_session",
        };

        const payload = module.buildWorkflowReportPayload(
          rounds,
          "## 角色\\n\\n地址助手 V1",
          8.6,
          exportTrace
        );
        if (payload.session_id !== "session-1") {
          throw new Error(`unexpected session_id: ${payload.session_id}`);
        }
        if (payload.trace_source !== "stream_session") {
          throw new Error(`unexpected trace_source: ${payload.trace_source}`);
        }
        if (payload.client_id !== "client-1") {
          throw new Error(`unexpected client_id: ${payload.client_id}`);
        }

        const markdown = module.formatWorkflowReportMarkdown(
          rounds,
          "## 角色\\n\\n地址助手 V1",
          8.6,
          exportTrace
        );
        if (!markdown.includes("[//]: # (session_id: session-1)")) {
          throw new Error("markdown report did not include session_id footnote");
        }
        if (!markdown.includes("[//]: # (client_id: client-1)")) {
          throw new Error("markdown report did not include client_id footnote");
        }
        if (!markdown.includes("[//]: # (trace_source: stream_session)")) {
          throw new Error("markdown report did not include trace_source footnote");
        }

        const promptMarkdown = module.formatPromptDownloadMarkdown(
          "## 角色\\n\\n地址助手 V1",
          exportTrace
        );
        if (!promptMarkdown.includes("[//]: # (session_id: session-1)")) {
          throw new Error("prompt markdown download did not include session_id footnote");
        }
        if (!promptMarkdown.includes("[//]: # (client_id: client-1)")) {
          throw new Error("prompt markdown download did not include client_id footnote");
        }

        const jsonText = module.formatWorkflowReportJson(
          rounds,
          "## 角色\\n\\n地址助手 V1",
          8.6,
          exportTrace
        );
        const jsonPayload = JSON.parse(jsonText);
        if (jsonPayload.session_id !== "session-1") {
          throw new Error(`json report missing session_id: ${jsonPayload.session_id}`);
        }
        if (jsonPayload.trace_source !== "stream_session") {
          throw new Error(`json report missing trace_source: ${jsonPayload.trace_source}`);
        }
        if (jsonPayload.client_id !== "client-1") {
          throw new Error(`json report missing client_id: ${jsonPayload.client_id}`);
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
            "export trace formatter check failed\\n"
            f"stdout:\\n{result.stdout}\\n"
            f"stderr:\\n{result.stderr}"
        )
