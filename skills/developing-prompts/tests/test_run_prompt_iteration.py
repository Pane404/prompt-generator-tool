from __future__ import annotations

import importlib.util
import io
import json
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import warnings
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = SKILL_ROOT / "scripts" / "run_prompt_iteration.py"


def load_runner():
    if not RUNNER_PATH.exists():
        raise AssertionError(f"runner script is required: {RUNNER_PATH}")
    spec = importlib.util.spec_from_file_location("run_prompt_iteration", RUNNER_PATH)
    if spec is None or spec.loader is None:
        raise AssertionError("unable to load runner module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_forker():
    path = SKILL_ROOT / "scripts" / "fork_prompt_run.py"
    if not path.exists():
        raise AssertionError(f"fork script is required: {path}")
    spec = importlib.util.spec_from_file_location("fork_prompt_run", path)
    if spec is None or spec.loader is None:
        raise AssertionError("unable to load fork module")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def require_attr(module, name: str):
    if not hasattr(module, name):
        raise AssertionError(f"runner must define {name}")
    return getattr(module, name)


class SkillPackageContractTests(unittest.TestCase):
    def test_all_reference_documents_are_directly_linked_from_skill(self):
        skill_text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        linked_paths = {
            target.replace("\\", "/")
            for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", skill_text)
        }
        reference_paths = {
            path.relative_to(SKILL_ROOT).as_posix()
            for path in (SKILL_ROOT / "references").glob("*.md")
        }

        self.assertTrue(reference_paths)
        self.assertEqual(set(), reference_paths - linked_paths)
        for target in linked_paths:
            if target.startswith("references/"):
                self.assertTrue((SKILL_ROOT / target).is_file(), target)

    def test_description_contains_common_business_prompt_triggers(self):
        skill_text = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        description = skill_text.split("---", 2)[1]

        self.assertIn("开发、验证或改进可复用业务提示词", description)
        self.assertIn("不适用于一次性改写", description)
        self.assertNotIn("最多五轮", description)


class PromptContractTests(unittest.TestCase):
    def test_candidate_prompt_requires_sections_and_literal_placeholder(self):
        runner = load_runner()
        valid_prompt = """\
## 角色
审核助手
## 任务目标
完成审核
## 数据源
{data_source}
## 任务要求
只依据输入
## 输出格式
输出 JSON
"""

        self.assertEqual([], runner.validate_candidate_prompt(valid_prompt))
        self.assertIn(
            "缺少字面量占位符 {data_source}",
            runner.validate_candidate_prompt(
                valid_prompt.replace("{data_source}", "订单数据")
            ),
        )
        self.assertIn(
            "字面量占位符 {data_source} 必须且只能出现一次",
            runner.validate_candidate_prompt(
                valid_prompt.replace(
                    "{data_source}",
                    "{data_source}\n再次处理：{data_source}",
                )
            ),
        )

    def test_data_source_is_replaced_only_for_test_execution(self):
        runner = load_runner()
        candidate = "## 数据源\n{data_source}\n\n不要改写固定规则。"

        rendered = runner.render_test_prompt(candidate, "订单 A")

        self.assertEqual("## 数据源\n订单 A\n\n不要改写固定规则。", rendered)
        self.assertIn("{data_source}", candidate)

    def test_placeholder_must_be_in_data_source_section_and_sections_keep_order(self):
        runner = load_runner()
        misplaced = """\
## 角色
处理 {data_source}
## 任务目标
完成审核
## 数据源
上述输入
## 任务要求
执行规则
## 输出格式
输出 JSON
"""
        disordered = """\
## 任务目标
完成审核
## 角色
审核助手
## 数据源
{data_source}
## 任务要求
执行规则
## 输出格式
输出 JSON
"""

        self.assertIn(
            "字面量占位符 {data_source} 必须位于“数据源”章节",
            runner.validate_candidate_prompt(misplaced),
        )
        self.assertIn(
            "章节顺序必须为：角色、任务目标、数据源、任务要求、输出格式",
            runner.validate_candidate_prompt(disordered),
        )

    def test_candidate_prompt_rejects_duplicate_and_empty_required_sections(self):
        runner = load_runner()
        invalid = """\
## 角色

## 任务目标
完成审核
## 数据源
{data_source}
## 任务要求
执行规则
## 输出格式
输出 JSON
## 输出格式
不得输出解释
"""

        issues = runner.validate_candidate_prompt(invalid)

        self.assertIn("章节内容不能为空：角色", issues)
        self.assertIn("章节重复：输出格式", issues)

    def test_default_round_count_is_five(self):
        runner = load_runner()

        parser = runner.build_argument_parser()
        args = parser.parse_args(["--run-dir", "prompt-runs/demo"])

        self.assertIsNone(args.rounds)
        self.assertEqual(5, runner._resolve_rounds(args.rounds))
        self.assertEqual(8, runner._resolve_rounds(None, {"rounds_requested": 8}))
        self.assertFalse(hasattr(args, "base_url"))
        self.assertFalse(hasattr(args, "model"))
        self.assertFalse(hasattr(args, "api_key_env"))

    def test_validation_retry_uses_fixed_repair_template(self):
        runner = load_runner()
        valid_prompt = """\
## 角色
审核助手
## 任务目标
完成审核
## 数据源
{data_source}
## 任务要求
执行规则
## 输出格式
输出 JSON
"""

        class RepairClient:
            def __init__(self):
                self.prompts = []
                self.responses = ["缺少结构的结果", valid_prompt]

            def complete(self, prompt, *, temperature, max_tokens):
                self.prompts.append(prompt)
                return self.responses.pop(0)

        client = RepairClient()

        result = runner.generate_valid_candidate("原始固定模型提示词", client)

        self.assertEqual(valid_prompt.strip(), result)
        self.assertIn("<原始请求>", client.prompts[1])
        self.assertIn("<校验问题>", client.prompts[1])

    def test_evaluation_keeps_evidence_and_limits_next_round_focus(self):
        runner = load_runner()
        content = json.dumps(
            {
                "score": 7.8,
                "evidence": ["测试 2：缺少必填字段"],
                "strengths_to_preserve": ["测试 1：字段顺序正确"],
                "suggestions": ["补充缺失字段规则"],
                "boundary_conditions": ["空字段"],
                "risks": ["格式漂移"],
                "overfitting_signals": ["规则中出现样例专属值"],
                "additional_test_suggestions": ["补充空字段验收样例"],
                "next_round_focus": ["焦点 1", "焦点 2", "焦点 3", "焦点 4"],
            },
            ensure_ascii=False,
        )

        evaluation = runner.parse_evaluation(content)

        self.assertEqual(["测试 2：缺少必填字段"], evaluation["evidence"])
        self.assertEqual(["测试 1：字段顺序正确"], evaluation["strengths_to_preserve"])
        self.assertEqual(["规则中出现样例专属值"], evaluation["overfitting_signals"])
        self.assertEqual(
            ["补充空字段验收样例"], evaluation["additional_test_suggestions"]
        )
        self.assertEqual(["焦点 1", "焦点 2", "焦点 3"], evaluation["next_round_focus"])

    def test_legacy_evaluation_remains_loadable(self):
        runner = load_runner()

        evaluation = runner.parse_evaluation(
            '{"score": 6, "suggestions": [], "boundary_conditions": [], "risks": []}'
        )

        self.assertEqual([], evaluation["evidence"])
        self.assertEqual([], evaluation["strengths_to_preserve"])
        self.assertEqual([], evaluation["overfitting_signals"])
        self.assertEqual([], evaluation["additional_test_suggestions"])
        self.assertEqual([], evaluation["next_round_focus"])

    def test_empty_review_markers_are_normalized_to_empty_lists(self):
        runner = load_runner()
        evaluation = runner.parse_evaluation(
            json.dumps(
                {
                    "score": 7,
                    "boundary_conditions": ["无。"],
                    "risks": ["无明显风险"],
                    "overfitting_signals": ["暂无"],
                },
                ensure_ascii=False,
            )
        )

        self.assertEqual([], evaluation["boundary_conditions"])
        self.assertEqual([], evaluation["risks"])
        self.assertEqual([], evaluation["overfitting_signals"])

    def test_saved_evaluation_requires_current_schema_and_all_fields(self):
        runner = load_runner()
        legacy = {"score": 6.0}
        current = runner.parse_evaluation(
            json.dumps(
                {
                    "schema_version": 1,
                    "score": 6.0,
                    "evidence": [],
                    "strengths_to_preserve": [],
                    "suggestions": [],
                    "boundary_conditions": [],
                    "risks": [],
                    "overfitting_signals": [],
                    "additional_test_suggestions": [],
                    "next_round_focus": [],
                }
            )
        )

        self.assertIsNone(runner.normalize_saved_evaluation(legacy))
        self.assertEqual(
            1, runner.normalize_saved_evaluation(current)["schema_version"]
        )

    def test_evaluation_prompt_separates_prompt_edits_from_new_test_ideas(self):
        runner = load_runner()
        bundle = runner.RunInputs(
            business_rules="规则 A",
            core_input="输入 A",
            expected_output="输出 A",
            test_cases=[],
        )
        test_results = [
            {
                "user_input": "输入 A",
                "expected_output": "输出 A",
                "generated_output": "输出 A",
            }
        ]

        prompt = runner.build_evaluation_model_prompt(
            bundle, "## 数据源\n{data_source}", test_results
        )

        self.assertIn('"additional_test_suggestions"', prompt)
        self.assertIn("增加测试用例", prompt)
        self.assertIn("不得写入 `next_round_focus`", prompt)


class InputAndModelClientTests(unittest.TestCase):
    def test_runtime_config_is_loaded_from_prefilled_skill_file(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "runtime-config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "base_url": "https://example.test/v1",
                        "model": "example-model",
                        "api_key": "deployment-secret",
                        "timeout": 45,
                        "thinking_mode": "disabled",
                        "proxy_mode": "direct",
                    }
                ),
                encoding="utf-8",
            )

            config = require_attr(runner, "load_runtime_config")(config_path)

        self.assertEqual("https://example.test/v1", config.base_url)
        self.assertEqual("example-model", config.model)
        self.assertEqual("deployment-secret", config.api_key)
        self.assertEqual(45, config.timeout)
        self.assertEqual("disabled", config.thinking_mode)
        self.assertEqual("direct", config.proxy_mode)
        self.assertEqual(3, config.test_concurrency)
        self.assertEqual(2, config.max_retries)

    def test_default_runtime_config_stays_in_skill_worktree(self):
        runner = load_runner()

        path = runner.default_runtime_config_path()

        self.assertEqual(
            SKILL_ROOT / "assets" / "runtime-config.json",
            path,
        )
        self.assertEqual(SKILL_ROOT, path.parent.parent)

    def test_missing_runtime_config_is_a_deployment_error(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "runtime-config.json"

            with self.assertRaisesRegex(ValueError, "技能部署配置缺失"):
                require_attr(runner, "load_runtime_config")(config_path)

    def test_agent_documents_are_loaded_as_separate_fields(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir)
            (run_dir / "business-rules.md").write_text("固定业务规则", encoding="utf-8")
            (run_dir / "core-input.md").write_text("核心输入", encoding="utf-8")
            (run_dir / "expected-output.md").write_text("核心期望", encoding="utf-8")

            bundle = require_attr(runner, "load_run_inputs")(run_dir)

        self.assertEqual("固定业务规则", bundle.business_rules)
        self.assertEqual("核心输入", bundle.core_input)
        self.assertEqual("核心期望", bundle.expected_output)
        self.assertEqual("", bundle.review_notes)
        self.assertEqual([], bundle.test_cases)

    def test_review_notes_are_loaded_and_sent_to_generation(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir)
            (run_dir / "business-rules.md").write_text("固定业务规则", encoding="utf-8")
            (run_dir / "core-input.md").write_text("核心输入", encoding="utf-8")
            (run_dir / "expected-output.md").write_text("核心期望", encoding="utf-8")
            (run_dir / "review-notes.md").write_text(
                "必须保留 error_code 字段", encoding="utf-8"
            )

            bundle = require_attr(runner, "load_run_inputs")(run_dir)
            prompt = require_attr(runner, "build_initial_model_prompt")(bundle)

        self.assertEqual("必须保留 error_code 字段", bundle.review_notes)
        self.assertIn("必须保留 error_code 字段", prompt)

    def test_initial_model_prompt_uses_fixed_template_and_keeps_runtime_placeholder(
        self,
    ):
        runner = load_runner()
        bundle = require_attr(runner, "RunInputs")(
            business_rules="规则 A",
            core_input="示例输入 A",
            expected_output="示例输出 A",
            test_cases=[],
        )

        prompt = require_attr(runner, "build_initial_model_prompt")(bundle)

        self.assertIn("规则 A", prompt)
        self.assertIn("示例输入 A", prompt)
        self.assertIn("示例输出 A", prompt)
        self.assertIn("{data_source}", prompt)
        self.assertNotIn("output-contract.md", prompt)
        self.assertIn("<业务规则>\n规则 A\n</业务规则>", prompt)
        self.assertIn("<核心输入>\n示例输入 A\n</核心输入>", prompt)
        self.assertGreater(prompt.rfind("## 输出契约"), prompt.rfind("</期望输出>"))
        self.assertNotIn("<批量样例>", prompt)
        self.assertNotIn("## 批量测试样例", prompt)

    def test_api_client_posts_one_user_message_to_openai_compatible_endpoint(self):
        runner = load_runner()
        captured: dict[str, object] = {}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self):
                return json.dumps(
                    {"choices": [{"message": {"content": "模型结果"}}]}
                ).encode("utf-8")

        def fake_open(request, timeout):
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResponse()

        client = require_attr(runner, "OpenAICompatibleClient")(
            base_url="https://example.test/v1/",
            model="example-model",
            api_key="secret-value",
            timeout=30,
            thinking_mode="disabled",
            opener=fake_open,
        )

        result = client.complete("只发送 user 消息", temperature=0.2, max_tokens=100)

        self.assertEqual("模型结果", result)
        self.assertEqual("https://example.test/v1/chat/completions", captured["url"])
        self.assertEqual(
            [{"role": "user", "content": "只发送 user 消息"}],
            captured["payload"]["messages"],
        )
        self.assertEqual("example-model", captured["payload"]["model"])
        self.assertEqual({"type": "disabled"}, captured["payload"]["thinking"])
        self.assertEqual("Bearer secret-value", captured["headers"]["Authorization"])

    def test_api_client_retries_transient_connection_error(self):
        runner = load_runner()
        attempts = 0
        sleeps = []

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self):
                return json.dumps(
                    {"choices": [{"message": {"content": "重试成功"}}]}
                ).encode("utf-8")

        def flaky_open(request, timeout):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise urllib.error.URLError("temporary")
            return FakeResponse()

        client = runner.OpenAICompatibleClient(
            base_url="https://example.test/v1",
            model="example-model",
            api_key="secret-value",
            timeout=30,
            max_retries=2,
            opener=flaky_open,
            sleep=sleeps.append,
        )

        result = client.complete("测试", temperature=0.2, max_tokens=100)

        self.assertEqual("重试成功", result)
        self.assertEqual(2, attempts)
        self.assertEqual([1.0], sleeps)

    def test_api_client_does_not_retry_non_retryable_http_error(self):
        runner = load_runner()
        attempts = 0

        def rejected_open(request, timeout):
            nonlocal attempts
            attempts += 1
            raise urllib.error.HTTPError(
                request.full_url,
                400,
                "bad request",
                hdrs=None,
                fp=io.BytesIO(b"bad request"),
            )

        client = runner.OpenAICompatibleClient(
            base_url="https://example.test/v1",
            model="example-model",
            api_key="secret-value",
            timeout=30,
            max_retries=2,
            opener=rejected_open,
            sleep=lambda _: None,
        )

        with self.assertRaisesRegex(RuntimeError, "HTTP 400"):
            client.complete("测试", temperature=0.2, max_tokens=100)

        self.assertEqual(1, attempts)

    def test_thinking_mode_omits_unsupported_temperature(self):
        runner = load_runner()
        captured = {}

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self):
                return json.dumps(
                    {"choices": [{"message": {"content": "模型结果"}}]}
                ).encode("utf-8")

        def fake_open(request, timeout):
            captured.update(json.loads(request.data.decode("utf-8")))
            return FakeResponse()

        client = runner.OpenAICompatibleClient(
            base_url="https://example.test/v1",
            model="example-model",
            api_key="secret-value",
            timeout=30,
            thinking_mode="enabled",
            opener=fake_open,
        )

        client.complete("测试", temperature=0.3, max_tokens=100)

        self.assertEqual({"type": "enabled"}, captured["thinking"])
        self.assertNotIn("temperature", captured)

    def test_direct_proxy_mode_builds_an_opener_without_system_proxies(self):
        runner = load_runner()

        opener = require_attr(runner, "build_http_opener")("direct")
        proxy_handlers = [
            handler
            for handler in opener.handlers
            if isinstance(handler, urllib.request.ProxyHandler)
        ]

        self.assertEqual([], proxy_handlers)

    def test_batch_testing_uses_at_most_three_concurrent_model_calls(self):
        runner = load_runner()

        class ConcurrentClient:
            def __init__(self):
                self.lock = threading.Lock()
                self.active = 0
                self.max_active = 0

            def complete(self, prompt, *, temperature, max_tokens):
                with self.lock:
                    self.active += 1
                    self.max_active = max(self.max_active, self.active)
                time.sleep(0.03)
                with self.lock:
                    self.active -= 1
                return f"结果：{prompt[-1]}"

        test_cases = [
            runner.TestCase(user_input=str(index), expected_output=f"期望 {index}")
            for index in range(6)
        ]
        client = ConcurrentClient()

        results = require_attr(runner, "run_test_batch")(
            "## 数据源\n{data_source}",
            test_cases,
            client,
            max_workers=3,
        )

        self.assertEqual(3, client.max_active)
        self.assertEqual(list(range(1, 7)), [item["index"] for item in results])
        self.assertTrue(all(item["status"] == "completed" for item in results))

    def test_batch_resume_skips_completed_items_and_retries_failed_items(self):
        runner = load_runner()

        class RecordingClient:
            def __init__(self):
                self.prompts = []

            def complete(self, prompt, *, temperature, max_tokens):
                self.prompts.append(prompt)
                return "重试成功"

        test_cases = [
            runner.TestCase(user_input="输入 1", expected_output="期望 1"),
            runner.TestCase(user_input="输入 2", expected_output="期望 2"),
        ]
        existing = [
            {
                "index": 1,
                "prompt_digest": runner.prompt_digest("## 数据源\n{data_source}"),
                "status": "completed",
                "user_input": "输入 1",
                "expected_output": "期望 1",
                "generated_output": "已有结果",
                "error": None,
            },
            {
                "index": 2,
                "status": "failed",
                "user_input": "输入 2",
                "expected_output": "期望 2",
                "generated_output": "",
                "error": "临时错误",
            },
        ]
        client = RecordingClient()

        results = runner.run_test_batch(
            "## 数据源\n{data_source}",
            test_cases,
            client,
            existing_results=existing,
        )

        self.assertEqual(1, len(client.prompts))
        self.assertIn("输入 2", client.prompts[0])
        self.assertEqual("已有结果", results[0]["generated_output"])
        self.assertEqual("重试成功", results[1]["generated_output"])

    def test_runtime_config_rejects_blank_api_key(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "runtime-config.json"
            config_path.write_text(
                json.dumps(
                    {
                        "base_url": "https://example.test/v1",
                        "model": "example-model",
                        "api_key": "",
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "api_key"):
                runner.load_runtime_config(config_path)

    def test_excel_rows_feed_initial_generation_and_core_case_is_tested_first(self):
        runner = load_runner()
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest("openpyxl is not installed")

        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir)
            (run_dir / "business-rules.md").write_text("固定业务规则", encoding="utf-8")
            (run_dir / "core-input.md").write_text("核心输入", encoding="utf-8")
            (run_dir / "expected-output.md").write_text("核心期望", encoding="utf-8")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                workbook = Workbook()
                sheet = workbook.active
                sheet.append(["user_input", "expected_output"])
                sheet.append(["批量输入 1", "批量期望 1"])
                sheet.append(["批量输入 2", "批量期望 2"])
                sheet.append(["核心输入", "核心期望"])
                workbook.save(run_dir / "test-cases.xlsx")

            bundle = runner.load_run_inputs(run_dir)
            initial_prompt = runner.build_initial_model_prompt(bundle)

        test_cases = runner._build_test_cases(bundle)

        self.assertEqual(3, len(bundle.test_cases))
        self.assertEqual(3, len(test_cases))
        self.assertEqual("核心输入", test_cases[0].user_input)
        self.assertEqual("批量输入 1", test_cases[1].user_input)
        self.assertIn("批量输入 1", initial_prompt)
        self.assertIn("批量期望 2", initial_prompt)
        self.assertIn("<批量样例>", initial_prompt)
        self.assertIn("</批量样例>", initial_prompt)


class WorkflowTests(unittest.TestCase):
    VALID_PROMPT_1 = """\
## 角色
审核助手
## 任务目标
完成审核
## 数据源
{data_source}
## 任务要求
执行规则 A
## 输出格式
输出 JSON
"""
    VALID_PROMPT_2 = VALID_PROMPT_1.replace("执行规则 A", "执行规则 A，并补充边界 B")

    class SequenceClient:
        def __init__(self, responses):
            self.responses = list(responses)
            self.prompts: list[str] = []

        def complete(self, prompt: str, *, temperature: float, max_tokens: int) -> str:
            self.prompts.append(prompt)
            if not self.responses:
                raise AssertionError("unexpected model call")
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

    def create_run_dir(self, root: str) -> Path:
        run_dir = Path(root) / "prompt-run"
        run_dir.mkdir()
        (run_dir / "business-rules.md").write_text("业务规则 A", encoding="utf-8")
        (run_dir / "core-input.md").write_text("测试订单 A", encoding="utf-8")
        (run_dir / "expected-output.md").write_text("期望结果 A", encoding="utf-8")
        return run_dir

    @staticmethod
    def evaluation(score: float, suffix: str, focus: list[str] | None = None) -> str:
        return json.dumps(
            {
                "schema_version": 1,
                "score": score,
                "evidence": [f"测试 1：证据 {suffix}"],
                "strengths_to_preserve": [f"保留 {suffix}"],
                "suggestions": [f"建议 {suffix}"],
                "boundary_conditions": [f"边界 {suffix}"],
                "risks": [f"风险 {suffix}"],
                "overfitting_signals": [f"过拟合 {suffix}"],
                "additional_test_suggestions": [f"补测 {suffix}"],
                "next_round_focus": [f"焦点 {suffix}"] if focus is None else focus,
            },
            ensure_ascii=False,
        )

    def test_two_round_workflow_writes_minimal_result_package(self):
        runner = load_runner()
        client = self.SequenceClient(
            [
                self.VALID_PROMPT_1,
                "模型输出 1",
                self.evaluation(7.5, "A"),
                self.VALID_PROMPT_2,
                "模型输出 2",
                self.evaluation(8.2, "B"),
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)

            checkpoint = require_attr(runner, "execute_workflow")(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=2,
                client=client,
                resume=False,
            )

            stored = json.loads(
                (run_dir / "task-state.json").read_text(encoding="utf-8")
            )
            report = (run_dir / "report.md").read_text(encoding="utf-8")
            latest = (run_dir / "latest-prompt.md").read_text(encoding="utf-8")
            round_files_exist = all(
                (run_dir / "rounds" / "round-001" / filename).is_file()
                for filename in (
                    "round-state.json",
                    "prompt.md",
                    "test-results.json",
                    "evaluation.json",
                    "change-set.json",
                )
            )
            round_two_diff = (
                run_dir / "rounds" / "round-002" / "prompt.diff"
            ).read_text(encoding="utf-8")
            round_two_changes = json.loads(
                (run_dir / "rounds" / "round-002" / "change-set.json").read_text(
                    encoding="utf-8"
                )
            )
            selection_notes = (run_dir / "selection-notes.md").read_text(
                encoding="utf-8"
            )

        self.assertEqual("completed", checkpoint["status"])
        self.assertEqual(2, checkpoint["completed_rounds"])
        self.assertEqual(2, len(stored["rounds"]))
        self.assertNotIn("api_key", stored)
        self.assertEqual("example-model", stored["model"])
        self.assertTrue(round_files_exist)
        self.assertEqual(self.VALID_PROMPT_2.strip(), latest.strip())
        self.assertIn("## 第 1 轮", report)
        self.assertIn("## 第 2 轮", report)
        self.assertIn("## 轮次对比摘要", report)
        self.assertIn("模型输出 1", report)
        self.assertIn("边界 B", report)
        self.assertIn("测试 1：证据 B", report)
        self.assertIn("保留 B", report)
        self.assertIn("过拟合 B", report)
        self.assertIn("补测 B", report)
        self.assertIn("焦点 B", report)
        self.assertIn("相对上一轮的实际变更", report)
        self.assertIn("-执行规则 A", round_two_diff)
        self.assertTrue(round_two_changes["changed"])
        self.assertEqual(["焦点 A"], round_two_changes["focus"])
        self.assertIn("第 1 轮", selection_notes)
        self.assertIn("第 2 轮", selection_notes)
        self.assertIn("````markdown", report)
        self.assertIn("````text\n模型输出 1\n````", report)
        self.assertNotIn("{data_source}", client.prompts[1])
        self.assertIn("测试订单 A", client.prompts[1])
        self.assertNotIn("prompt_digest", client.prompts[3])
        self.assertNotIn("artifact_digest", client.prompts[3])

    def test_batch_cache_is_bound_to_prompt_and_valid_output(self):
        runner = load_runner()
        cases = [runner.TestCase(user_input="输入 A", expected_output="期望 A")]
        first = runner.run_test_batch(
            self.VALID_PROMPT_1, cases, self.SequenceClient(["旧输出"])
        )
        for candidate, existing in (
            (self.VALID_PROMPT_2, first),
            (self.VALID_PROMPT_1, [dict(first[0], index="错误序号")]),
            (self.VALID_PROMPT_1, [dict(first[0], generated_output=None)]),
            (self.VALID_PROMPT_1, [dict(first[0], prompt_digest=None)]),
        ):
            with self.subTest(existing=existing):
                client = self.SequenceClient(["新输出"])
                result = runner.run_test_batch(
                    candidate, cases, client, existing_results=existing
                )
                self.assertEqual("新输出", result[0]["generated_output"])
                self.assertEqual([], client.responses)

    def test_nonfinite_evaluation_scores_are_rejected(self):
        runner = load_runner()
        for score in (float("nan"), float("inf"), float("-inf"), True):
            with self.subTest(score=score), self.assertRaisesRegex(ValueError, "score"):
                runner.parse_evaluation(self.evaluation(score, "A"))

    def test_resume_changed_candidate_retests_before_evaluating(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            with self.assertRaisesRegex(RuntimeError, "评估中断"):
                runner.execute_workflow(
                    run_dir=run_dir,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=1,
                    resume=False,
                    client=self.SequenceClient(
                        [self.VALID_PROMPT_1, "旧提示词输出", RuntimeError("评估中断")]
                    ),
                )
            paths = runner.round_artifact_paths(run_dir, 1)
            paths["prompt"].write_text(self.VALID_PROMPT_2, encoding="utf-8")
            client = self.SequenceClient(["新提示词输出", self.evaluation(8.0, "新")])
            state = runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=None,
                resume=True,
                client=client,
            )
            self.assertEqual(1, state["completed_rounds"])
            self.assertEqual(2, len(client.prompts))
            self.assertIn("新提示词输出", client.prompts[1])
            self.assertNotIn("旧提示词输出", client.prompts[1])

    def test_resume_corrupt_partial_tests_retries_tests(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            with self.assertRaises(RuntimeError):
                runner.execute_workflow(
                    run_dir=run_dir,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=1,
                    resume=False,
                    client=self.SequenceClient(
                        [self.VALID_PROMPT_1, "旧输出", RuntimeError("评估中断")]
                    ),
                )
            runner.round_artifact_paths(run_dir, 1)["tests"].write_text(
                "[", encoding="utf-8"
            )
            client = self.SequenceClient(["恢复输出", self.evaluation(8.0, "恢复")])
            state = runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=None,
                resume=True,
                client=client,
            )
            self.assertEqual("completed", state["status"])
            self.assertEqual(2, len(client.prompts))

    def test_resume_completed_run_repairs_corrupt_evaluation(self):
        runner = load_runner()
        for damage in ("{", None):
            with self.subTest(damage=damage), tempfile.TemporaryDirectory() as temp_dir:
                run_dir = self.create_run_dir(temp_dir)
                runner.execute_workflow(
                    run_dir=run_dir,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=1,
                    resume=False,
                    client=self.SequenceClient(
                        [self.VALID_PROMPT_1, "完整输出", self.evaluation(7.5, "A")]
                    ),
                )
                path = runner.round_artifact_paths(run_dir, 1)["evaluation"]
                if damage is None:
                    path.unlink()
                else:
                    path.write_text(damage, encoding="utf-8")
                client = self.SequenceClient([self.evaluation(8.0, "恢复")])
                state = runner.execute_workflow(
                    run_dir=run_dir,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=None,
                    resume=True,
                    client=client,
                )
                self.assertEqual("completed", state["status"])
                self.assertEqual(1, len(client.prompts))
                self.assertIn("完整输出", client.prompts[0])
                self.assertIn(
                    "证据 恢复", (run_dir / "report.md").read_text(encoding="utf-8")
                )

    def test_changed_test_evidence_invalidates_cached_evaluation(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=1,
                resume=False,
                client=self.SequenceClient(
                    [self.VALID_PROMPT_1, "旧证据", self.evaluation(7.5, "旧")]
                ),
            )
            path = runner.round_artifact_paths(run_dir, 1)["tests"]
            tests = json.loads(path.read_text(encoding="utf-8"))
            tests[0]["generated_output"] = "变更后的证据"
            path.write_text(json.dumps(tests, ensure_ascii=False), encoding="utf-8")
            client = self.SequenceClient([self.evaluation(8.0, "新")])
            runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=None,
                resume=True,
                client=client,
            )
            self.assertEqual(1, len(client.prompts))
            self.assertIn("变更后的证据", client.prompts[0])

    def test_failed_evaluation_recovery_preserves_original_error(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=1,
                resume=False,
                client=self.SequenceClient(
                    [self.VALID_PROMPT_1, "完整输出", self.evaluation(7.5, "A")]
                ),
            )
            runner.round_artifact_paths(run_dir, 1)["evaluation"].write_text(
                "{", encoding="utf-8"
            )
            with self.assertRaisesRegex(RuntimeError, "模型不可用"):
                runner.execute_workflow(
                    run_dir=run_dir,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=None,
                    resume=True,
                    client=self.SequenceClient([RuntimeError("模型不可用")]),
                )
            state = json.loads(
                (run_dir / "task-state.json").read_text(encoding="utf-8")
            )
            self.assertEqual("模型不可用", state["last_error"])
            self.assertEqual(1, state["completed_rounds"])

    def test_report_distinguishes_focus_from_actual_changes(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=2,
                resume=False,
                client=self.SequenceClient(
                    [
                        self.VALID_PROMPT_1,
                        "输出 1",
                        self.evaluation(7.5, "A"),
                        self.VALID_PROMPT_1,
                        "输出 2",
                        self.evaluation(8.0, "B"),
                    ]
                ),
            )
            table = (
                (run_dir / "report.md")
                .read_text(encoding="utf-8")
                .split("### 待业务确认事项")[0]
            )
            self.assertIn("初版生成", table)
            self.assertIn("无文本变更", table)
            self.assertIn("修改目标", table)
            self.assertIn("焦点 A", table)

    def test_successive_forks_preserve_previous_feedback(self):
        runner = load_runner()
        forker = load_forker()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = self.create_run_dir(root)
            notes = root / "review.md"
            notes.write_text("空输入返回错误", encoding="utf-8")
            for directory, suffix in ((source, "A"), (root / "derived", "B")):
                if suffix == "B":
                    forker.fork_prompt_run(
                        source_run_dir=source,
                        target_run_dir=directory,
                        review_notes_file=notes,
                    )
                runner.execute_workflow(
                    run_dir=directory,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=1,
                    resume=False,
                    client=self.SequenceClient(
                        [self.VALID_PROMPT_1, "输出", self.evaluation(7.5, suffix)]
                    ),
                )
            old_notes = (directory / "review-notes.md").read_text(encoding="utf-8")
            notes.write_text("修订：空输入返回空数组", encoding="utf-8")
            final = root / "final"
            forker.fork_prompt_run(
                source_run_dir=directory, target_run_dir=final, review_notes_file=notes
            )
            combined = (final / "review-notes.md").read_text(encoding="utf-8")
            self.assertIn("空输入返回错误", combined)
            self.assertIn("修订：空输入返回空数组", combined)
            self.assertLess(combined.index("空输入返回错误"), combined.index("修订："))
            self.assertEqual(
                old_notes, (directory / "review-notes.md").read_text(encoding="utf-8")
            )

    def test_fork_rejects_missing_required_input_without_creating_target(self):
        runner = load_runner()
        forker = load_forker()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = self.create_run_dir(root)
            runner.execute_workflow(
                run_dir=source,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=1,
                resume=False,
                client=self.SequenceClient(
                    [self.VALID_PROMPT_1, "输出", self.evaluation(7.5, "A")]
                ),
            )
            (source / "core-input.md").unlink()
            notes = root / "review.md"
            notes.write_text("补充规则", encoding="utf-8")
            target = root / "derived"
            with self.assertRaisesRegex(ValueError, "core-input.md"):
                forker.fork_prompt_run(
                    source_run_dir=source,
                    target_run_dir=target,
                    review_notes_file=notes,
                )
            self.assertFalse(target.exists())

    def test_diff_counts_content_starting_with_header_markers(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            changes = runner.write_round_change_artifacts(
                Path(temp_dir),
                2,
                self.VALID_PROMPT_1 + "+++\n",
                previous_prompt=self.VALID_PROMPT_1 + "---\n",
                focus=["修改分隔符"],
            )
            self.assertEqual(1, changes["added_lines"])
            self.assertEqual(1, changes["removed_lines"])

    def test_review_signal_pauses_and_resume_continues(self):
        runner = load_runner()
        first_client = self.SequenceClient(
            [
                self.VALID_PROMPT_1,
                "模型输出 1",
                self.evaluation(7.5, "A"),
                "unused",
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            progress: list[dict[str, object]] = []
            checkpoint = runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=3,
                client=first_client,
                resume=False,
                pause_on_review_signals=True,
                on_progress=progress.append,
            )

            self.assertEqual("review_required", checkpoint["status"])
            self.assertEqual(1, checkpoint["completed_rounds"])
            self.assertEqual("review", checkpoint["current_stage"])
            self.assertIn("test", {event["stage"] for event in progress})
            self.assertIn("evaluate", {event["stage"] for event in progress})

            resumed = runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=None,
                client=self.SequenceClient(
                    [
                        self.VALID_PROMPT_2,
                        "模型输出 2",
                        self.evaluation(8.2, "B"),
                    ]
                ),
                resume=True,
            )
            self.assertEqual("review_required", resumed["status"])
            self.assertEqual(2, resumed["completed_rounds"])
            self.assertTrue(resumed["pause_on_review_signals"])
            self.assertTrue((run_dir / "selection-notes.md").is_file())

    def test_plain_boundary_and_test_suggestion_do_not_force_review(self):
        runner = load_runner()

        self.assertFalse(
            runner._has_review_signals(
                {
                    "boundary_conditions": ["边界 A"],
                    "risks": ["无明显风险"],
                    "overfitting_signals": ["暂无"],
                    "additional_test_suggestions": ["补测 B"],
                }
            )
        )
        self.assertTrue(
            runner._has_review_signals(
                {
                    "boundary_conditions": ["字段含义待确认"],
                    "risks": [],
                    "overfitting_signals": [],
                }
            )
        )

    def test_fork_run_copies_inputs_and_records_business_feedback(self):
        runner = load_runner()
        forker = load_forker()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = self.create_run_dir(root)
            runner.execute_workflow(
                run_dir=source,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=1,
                client=self.SequenceClient(
                    [self.VALID_PROMPT_1, "模型输出 1", self.evaluation(7.5, "A")]
                ),
                resume=False,
            )
            notes = root / "review.md"
            notes.write_text("补充：空输入必须返回明确错误", encoding="utf-8")
            target = root / "derived-run"

            metadata = forker.fork_prompt_run(
                source_run_dir=source,
                target_run_dir=target,
                review_notes_file=notes,
            )

            self.assertEqual(source.name, metadata["parent_run_id"])
            self.assertEqual(
                "补充：空输入必须返回明确错误",
                (target / "review-notes.md").read_text(encoding="utf-8").strip(),
            )
            self.assertEqual(
                (source / "business-rules.md").read_text(encoding="utf-8"),
                (target / "business-rules.md").read_text(encoding="utf-8"),
            )
            self.assertTrue((target / "parent-run.json").is_file())

    def test_two_consecutive_empty_focus_rounds_stop_without_optimizer_call(self):
        runner = load_runner()
        client = self.SequenceClient(
            [
                self.VALID_PROMPT_1,
                "模型输出 1",
                self.evaluation(8.0, "A", focus=[]),
                "模型输出 2",
                self.evaluation(8.0, "B", focus=[]),
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)

            checkpoint = runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=5,
                client=client,
                resume=False,
            )

            round_one_prompt = (
                run_dir / "rounds" / "round-001" / "prompt.md"
            ).read_text(encoding="utf-8")
            round_two_prompt = (
                run_dir / "rounds" / "round-002" / "prompt.md"
            ).read_text(encoding="utf-8")

        self.assertEqual(2, checkpoint["completed_rounds"])
        self.assertEqual("converged", checkpoint["completion_reason"])
        self.assertEqual(round_one_prompt, round_two_prompt)
        self.assertEqual([], client.responses)
        self.assertFalse(any("上一轮候选提示词" in prompt for prompt in client.prompts))

    def test_resume_regenerates_invalid_previous_evaluation_before_optimization(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=1,
                client=self.SequenceClient(
                    [
                        self.VALID_PROMPT_1,
                        "模型输出 1",
                        self.evaluation(7.5, "A"),
                    ]
                ),
                resume=False,
            )
            evaluation_path = run_dir / "rounds" / "round-001" / "evaluation.json"
            evaluation_path.write_text('{"score": 7.5}', encoding="utf-8")
            resume_client = self.SequenceClient(
                [
                    self.evaluation(7.5, "A2"),
                    self.VALID_PROMPT_2,
                    "模型输出 2",
                    self.evaluation(8.2, "B"),
                ]
            )

            checkpoint = runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=2,
                client=resume_client,
                resume=True,
            )

        self.assertEqual(2, checkpoint["completed_rounds"])
        self.assertIn("当前轮测试结果", resume_client.prompts[0])
        self.assertIn("上一轮候选提示词", resume_client.prompts[1])

    def test_selection_notes_are_not_overwritten(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            state = runner.execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=1,
                client=self.SequenceClient(
                    [
                        self.VALID_PROMPT_1,
                        "模型输出 1",
                        self.evaluation(7.5, "A"),
                    ]
                ),
                resume=False,
            )
            notes_path = run_dir / "selection-notes.md"
            notes_path.write_text("业务已选择第 1 轮", encoding="utf-8")

            runner.write_result_views(run_dir, state)

            saved = notes_path.read_text(encoding="utf-8")

        self.assertEqual("业务已选择第 1 轮", saved)

    def test_resume_continues_from_next_round(self):
        runner = load_runner()
        execute_workflow = require_attr(runner, "execute_workflow")
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            first_client = self.SequenceClient(
                [
                    self.VALID_PROMPT_1,
                    "模型输出 1",
                    self.evaluation(7.5, "A"),
                ]
            )
            execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=1,
                client=first_client,
                resume=False,
            )
            resume_client = self.SequenceClient(
                [
                    self.VALID_PROMPT_2,
                    "模型输出 2",
                    self.evaluation(8.2, "B"),
                ]
            )

            checkpoint = execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=2,
                client=resume_client,
                resume=True,
            )

        self.assertEqual(2, checkpoint["completed_rounds"])
        self.assertEqual(3, len(resume_client.prompts))
        self.assertIn("当前轮评估", resume_client.prompts[0])
        self.assertIn("建议 A", resume_client.prompts[0])

    def test_failure_preserves_last_complete_round(self):
        runner = load_runner()
        execute_workflow = require_attr(runner, "execute_workflow")
        client = self.SequenceClient(
            [
                self.VALID_PROMPT_1,
                "模型输出 1",
                self.evaluation(7.5, "A"),
                RuntimeError("model unavailable"),
            ]
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)

            with self.assertRaisesRegex(RuntimeError, "model unavailable"):
                execute_workflow(
                    run_dir=run_dir,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=2,
                    client=client,
                    resume=False,
                )

            stored = json.loads(
                (run_dir / "task-state.json").read_text(encoding="utf-8")
            )

        self.assertEqual("failed", stored["status"])
        self.assertEqual(1, stored["completed_rounds"])
        self.assertEqual(2, len(stored["rounds"]))
        self.assertEqual("failed", stored["rounds"][1]["status"])
        self.assertEqual("generate", stored["rounds"][1]["stage"])
        self.assertEqual("model unavailable", stored["last_error"])

    def test_resume_rejects_changed_input_documents(self):
        runner = load_runner()
        execute_workflow = require_attr(runner, "execute_workflow")
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=1,
                client=self.SequenceClient(
                    [
                        self.VALID_PROMPT_1,
                        "模型输出 1",
                        self.evaluation(7.5, "A"),
                    ]
                ),
                resume=False,
            )
            (run_dir / "business-rules.md").write_text(
                "已修改业务规则", encoding="utf-8"
            )

            with self.assertRaisesRegex(ValueError, "输入文档已发生变化"):
                execute_workflow(
                    run_dir=run_dir,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=2,
                    client=self.SequenceClient([]),
                    resume=True,
                )

    def test_resume_rejects_round_target_below_completed_rounds(self):
        runner = load_runner()
        execute_workflow = require_attr(runner, "execute_workflow")
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = self.create_run_dir(temp_dir)
            execute_workflow(
                run_dir=run_dir,
                base_url="https://example.test/v1",
                model="example-model",
                rounds=2,
                client=self.SequenceClient(
                    [
                        self.VALID_PROMPT_1,
                        "模型输出 1",
                        self.evaluation(7.5, "A"),
                        self.VALID_PROMPT_2,
                        "模型输出 2",
                        self.evaluation(8.2, "B"),
                    ]
                ),
                resume=False,
            )

            with self.assertRaisesRegex(ValueError, "不能小于已完成轮数"):
                execute_workflow(
                    run_dir=run_dir,
                    base_url="https://example.test/v1",
                    model="example-model",
                    rounds=1,
                    client=self.SequenceClient([]),
                    resume=True,
                )


if __name__ == "__main__":
    unittest.main()
