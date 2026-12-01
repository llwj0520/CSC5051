"""Tool registry: specs with MCP-style annotations, JSON-schema export and pydantic validation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from src.core.types import ToolKind
from src.faults.exceptions import InvalidArgsError

# verify(args) -> (query_operation_records args, matcher(record) -> bool)
VerifyFn = Callable[[dict[str, Any]], tuple[dict[str, Any], Callable[[dict[str, Any]], bool]]]


@dataclass
class ToolSpec:
    name: str
    kind: ToolKind
    description: str
    args_model: type[BaseModel]
    func: Callable[..., dict[str, Any]]           # func(sandbox, validated_args, *, partial=False) -> dict
    business_keys: tuple[str, ...] = ()           # used for M4 request_id and logical-call identity
    supports_idempotency: bool = False
    verify: VerifyFn | None = None                # how TVR-M2 checks whether a write already landed

    def openai_schema(self) -> dict[str, Any]:
        params = _strip_titles(self.args_model.model_json_schema())
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": params}}


def _strip_titles(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if k != "title"}
    if isinstance(node, list):
        return [_strip_titles(v) for v in node]
    return node


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def kind_of(self, name: str) -> ToolKind:
        spec = self._tools.get(name)
        return spec.kind if spec else ToolKind.READ_ONLY

    def openai_schemas(self) -> list[dict[str, Any]]:
        return [s.openai_schema() for s in self._tools.values()]

    def validate(self, name: str, args: dict[str, Any]) -> BaseModel:
        spec = self._tools[name]
        try:
            return spec.args_model.model_validate(args)
        except ValidationError as e:
            fields, hints = [], []
            props = spec.args_model.model_json_schema().get("properties", {})
            for err in e.errors():
                field = ".".join(str(p) for p in err["loc"]) or "<root>"
                fields.append(field)
                desc = props.get(str(err["loc"][0]), {}).get("description", "") if err["loc"] else ""
                hints.append(f"{field}: {err['msg']}" + (f" (expected: {desc})" if desc else ""))
            raise InvalidArgsError(
                f"HTTP 400: Invalid arguments for {name}: {', '.join(fields)}",
                invalid_fields=fields,
                hint="; ".join(hints),
            ) from None
