"""Backend contract shared by configured model providers."""

from dataclasses import dataclass
from typing import Protocol, Sequence

MAIN_MODEL_LABEL = "Gemini Flash-Lite"
OPTIONAL_PROVIDER_LABEL = "OpenRouter free router"


@dataclass(frozen=True)
class BackendSettings:
    provider: str
    model: str
    temperature: float = 0.0
    seed: int | None = None


class ModelBackend(Protocol):
    settings: BackendSettings

    def propose(self, messages: Sequence[dict[str, str]]) -> object:
        """Return one agent Action or plain model text; raise on provider failure."""

