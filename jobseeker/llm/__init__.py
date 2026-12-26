"""Text generation layer.

`get_writer()` returns the best available generator: OpenAI or Claude when a key
is present, otherwise a deterministic template writer that still produces
specific, non generic letters. All of them pass through the same style guard, so
a letter written without an API key obeys exactly the same rules.
"""

from . import provider
from .base import Draft, Writer
from .model_writer import ModelWriter
from .templates import TemplateWriter


def get_writer(prefer: str = "auto") -> Writer:
    """Pick a writer. `prefer` is one of auto, openai, claude, template."""
    if prefer in provider.PROVIDERS:
        return ModelWriter(prefer)
    service = "" if prefer == "template" else provider.active(prefer)
    return ModelWriter(service) if service else TemplateWriter()


__all__ = ["Draft", "Writer", "TemplateWriter", "ModelWriter", "get_writer", "provider"]
