from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from string import Formatter
from typing import Dict, Iterable

import yaml

from app.core.config import settings


class TemplateValidationError(ValueError):
    """模板配置不合法。"""


@dataclass(frozen=True)
class PromptTemplate:
    """单个模板定义。"""

    name: str
    placeholders: set[str]
    user: str


class PromptTemplateStore:
    """加载并渲染按文件拆分的 YAML 提示词模板。"""

    REQUIRED_TEMPLATE_NAMES = {"initial_prompt", "evaluation", "optimization"}

    def __init__(self, template_dir: str | None = None):
        self.template_dir = template_dir or settings.PROMPT_TEMPLATE_DIR
        self.template_path = self._resolve_template_dir(self.template_dir)
        self.templates: Dict[str, PromptTemplate] = {}
        self.reload()

    def _resolve_template_dir(self, template_dir: str) -> Path:
        path = Path(template_dir)
        if path.is_absolute():
            return path
        backend_dir = Path(__file__).resolve().parents[3]
        return backend_dir / template_dir

    def reload(self) -> None:
        if not self.template_path.exists() or not self.template_path.is_dir():
            raise TemplateValidationError(f"模板目录不存在: {self.template_path}")

        files = sorted(self.template_path.glob("*.yaml")) + sorted(self.template_path.glob("*.yml"))
        if not files:
            raise TemplateValidationError(f"模板目录为空: {self.template_path}")

        templates: Dict[str, PromptTemplate] = {}
        for file_path in files:
            name = file_path.stem
            if name in templates:
                raise TemplateValidationError(f"模板名重复: {name}")

            with file_path.open("r", encoding="utf-8") as file:
                payload = yaml.safe_load(file) or {}

            templates[name] = self._validate_template(name, payload)

        missing_templates = self.REQUIRED_TEMPLATE_NAMES - set(templates.keys())
        if missing_templates:
            names = ", ".join(sorted(missing_templates))
            raise TemplateValidationError(f"缺少必需模板: {names}")

        self.templates = templates

    def _validate_template(self, name: str, definition: object) -> PromptTemplate:
        if not isinstance(definition, dict):
            raise TemplateValidationError(f"模板 {name} 必须是对象")

        placeholders = definition.get("placeholders")
        user = definition.get("user")

        if not isinstance(placeholders, list) or not placeholders:
            raise TemplateValidationError(f"模板 {name} 缺少 placeholders 声明")
        if not isinstance(user, str) or not user.strip():
            raise TemplateValidationError(f"模板 {name} 缺少 user 内容")

        declared_placeholders = {str(item).strip() for item in placeholders if str(item).strip()}
        used_placeholders = self._extract_placeholders(user)

        if declared_placeholders != used_placeholders:
            raise TemplateValidationError(
                f"模板 {name} 的占位符声明与实际使用不一致，"
                f"声明={sorted(declared_placeholders)}，实际={sorted(used_placeholders)}"
            )

        return PromptTemplate(
            name=name,
            placeholders=declared_placeholders,
            user=user,
        )

    def _extract_placeholders(self, *values: str) -> set[str]:
        formatter = Formatter()
        placeholders: set[str] = set()
        for value in values:
            for _, field_name, _, _ in formatter.parse(value):
                if field_name:
                    placeholders.add(field_name)
        return placeholders

    def render_messages(self, template_name: str, context: Dict[str, object]) -> list[dict[str, str]]:
        if template_name not in self.templates:
            raise TemplateValidationError(f"未知模板: {template_name}")

        template = self.templates[template_name]
        missing = self._missing_placeholders(template.placeholders, context.keys())
        if missing:
            raise TemplateValidationError(
                f"模板 {template_name} 缺少上下文变量: {', '.join(sorted(missing))}"
            )

        user = template.user.format(**context)
        return [{"role": "user", "content": user}]

    def _missing_placeholders(
        self,
        placeholders: Iterable[str],
        context_keys: Iterable[str],
    ) -> set[str]:
        return set(placeholders) - set(context_keys)
