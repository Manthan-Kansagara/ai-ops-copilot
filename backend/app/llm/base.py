from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel

_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


class LLMUnavailableError(Exception):
    """Raised when the LLM call fails, times out, or returns invalid output."""


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMResult:
    content: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: float = 0.0
    parsed: BaseModel | None = None


class LLMClient(Protocol):
    """Abstract interface for LLM text and structured JSON generation."""

    def generate(
        self,
        *,
        system: str,
        messages: list[Message],
        response_schema: type[BaseModel] | None = None,
        timeout_s: float = 30,
    ) -> LLMResult: ...


@lru_cache
def load_prompt(filename: str) -> str:
    """Load a versioned prompt template from backend/app/llm/prompts/."""
    return (_PROMPTS_DIR / filename).read_text(encoding="utf-8").strip()


def sanitize_untrusted_text(value: str, *, tag_name: str) -> str:
    """Neutralize closing XML-like delimiters so untrusted input cannot escape boundaries."""
    return value.replace(f"</{tag_name}>", f"&lt;/{tag_name}&gt;")
