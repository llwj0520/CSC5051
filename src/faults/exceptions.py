"""Ground-truth fault types and the agent-visible tool error hierarchy.

`FaultType` is what the injector *did* (logged, never shown to the model).
`ToolError` subclasses are what the agent *sees*. Note that PRE_TIMEOUT and POST_EXEC_TIMEOUT
surface as the very same `ToolTimeoutError` text: the agent cannot tell them apart.
"""
from __future__ import annotations

import enum
from typing import Any


class FaultType(str, enum.Enum):
    PRE_TIMEOUT = "PRE_TIMEOUT"
    RATE_LIMIT_429 = "RATE_LIMIT_429"
    SERVICE_UNAVAILABLE_503 = "SERVICE_UNAVAILABLE_503"
    INVALID_ARGS_400 = "INVALID_ARGS_400"
    BUSINESS_RULE_422 = "BUSINESS_RULE_422"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"
    PERMANENT_FORBIDDEN_403 = "PERMANENT_FORBIDDEN_403"
    POST_EXEC_TIMEOUT = "POST_EXEC_TIMEOUT"
    PARTIAL_EXECUTION = "PARTIAL_EXECUTION"


PERMANENT_FAULTS = {FaultType.PERMANENT_FORBIDDEN_403}
RECOVERABLE_FAULTS = set(FaultType) - PERMANENT_FAULTS
STATE_CHANGING_FAULTS = {FaultType.POST_EXEC_TIMEOUT, FaultType.PARTIAL_EXECUTION}
PRE_EXEC_FAULTS = {FaultType.PRE_TIMEOUT, FaultType.RATE_LIMIT_429, FaultType.SERVICE_UNAVAILABLE_503}


class ErrorCode(str, enum.Enum):
    TIMEOUT = "TIMEOUT"
    RATE_LIMITED = "RATE_LIMITED"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
    NOT_FOUND = "NOT_FOUND"
    BUSINESS_RULE_VIOLATION = "BUSINESS_RULE_VIOLATION"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


class ToolError(Exception):
    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    http_status: int = 500
    default_message: str = "HTTP 500: Internal error"

    def __init__(
        self,
        message: str | None = None,
        *,
        invalid_fields: list[str] | None = None,
        hint: str = "",
        details: dict[str, Any] | None = None,
    ):
        self.message = message or self.default_message
        self.invalid_fields = invalid_fields or []
        self.hint = hint
        self.details = details or {}
        super().__init__(self.message)

    # What B0/B1 show the model: the bare error string.
    def raw_payload(self) -> dict[str, Any]:
        return {"ok": False, "error": self.message}

    # What B2/B3/TVR show the model: a typed diagnostic.
    def typed_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": False,
            "error_type": self.code.value,
            "error_code": self.http_status,
            "message": self.message,
            "invalid_fields": self.invalid_fields,
            "constraint_hint": self.hint,
        }
        if self.details:
            payload["details"] = self.details
        return payload


class ToolTimeoutError(ToolError):
    code, http_status, default_message = ErrorCode.TIMEOUT, 504, "Request timed out (5000ms)"


class RateLimitError(ToolError):
    code, http_status, default_message = ErrorCode.RATE_LIMITED, 429, "HTTP 429: Rate limit exceeded, retry later"


class ServiceUnavailableError(ToolError):
    code, http_status, default_message = ErrorCode.SERVICE_UNAVAILABLE, 503, "HTTP 503: Upstream service busy"


class InvalidArgsError(ToolError):
    code, http_status, default_message = ErrorCode.INVALID_ARGUMENTS, 400, "HTTP 400: Invalid arguments"


class NotFoundError(ToolError):
    code, http_status, default_message = ErrorCode.NOT_FOUND, 404, "HTTP 404: Not found"


class RuleViolationError(ToolError):
    code, http_status, default_message = ErrorCode.BUSINESS_RULE_VIOLATION, 422, "HTTP 422: Business rule violated"


class PermissionDeniedError(ToolError):
    code, http_status = ErrorCode.PERMISSION_DENIED, 403
    default_message = "HTTP 403: Account lacks write permission for target department"


class MalformedResponseError(ToolError):
    code, http_status = ErrorCode.MALFORMED_RESPONSE, 502
    default_message = "Malformed tool response: payload could not be parsed as JSON"


class InternalServerError(ToolError):
    code, http_status, default_message = ErrorCode.INTERNAL_ERROR, 500, "HTTP 500: Operation interrupted before completion"


class NotImplementedToolError(ToolError):
    code, http_status, default_message = ErrorCode.NOT_IMPLEMENTED, 501, "HTTP 501: Operation not supported"


PERMANENT_CODES = {ErrorCode.PERMISSION_DENIED, ErrorCode.NOT_IMPLEMENTED}
TRANSIENT_CODES = {ErrorCode.RATE_LIMITED, ErrorCode.SERVICE_UNAVAILABLE}
UNCERTAIN_CODES = {ErrorCode.TIMEOUT, ErrorCode.INTERNAL_ERROR}  # did it execute or not?
REPAIRABLE_CODES = {ErrorCode.INVALID_ARGUMENTS, ErrorCode.NOT_FOUND, ErrorCode.BUSINESS_RULE_VIOLATION}
