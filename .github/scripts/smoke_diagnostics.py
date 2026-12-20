"""Summarize selected API warnings without forwarding any container log text."""

import re
import sys
from collections.abc import Iterable

_WARNING = re.compile(
    r"\bDemo (letter review|operation|model budget) unavailable: ([A-Za-z]+)\s*$"
)
_CATEGORIES = {
    "RateLimitError": "rate_limited",
    "LLMRateLimitedError": "rate_limited",
    "AuthenticationError": "authentication",
    "PermissionDeniedError": "permission",
    "APIConnectionError": "connection",
    "APITimeoutError": "timeout",
    "ConnectionError": "connection",
    "TimeoutError": "timeout",
    "ValidationError": "validation",
    "JSONDecodeError": "invalid_json",
    "InstructorRetryException": "structured_request_failed",
    "InternalServerError": "provider_error",
}


def summarize(lines: Iterable[str]) -> list[str]:
    labels = set()
    for line in lines:
        match = _WARNING.search(line)
        if match:
            category = _CATEGORIES.get(match[2], "unknown")
            labels.add(f"Demo {match[1]} failure category: {category}")
    return sorted(labels) or ["No classified demo warning available"]


if __name__ == "__main__":
    for label in summarize(sys.stdin):
        print(label)
