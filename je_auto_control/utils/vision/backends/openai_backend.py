"""OpenAI (GPT-4-vision family) VLM backend."""
import base64
import io
import os
from typing import Optional, Tuple, Type

from je_auto_control.utils.logging.logging_instance import autocontrol_logger
from je_auto_control.utils.vision.backends._parse import (
    LOCATE_PROMPT, parse_coords, read_usage,
)
from je_auto_control.utils.vision.backends.base import VLMBackend, VLMRequestError

_DEFAULT_MODEL = "gpt-4o-mini"
_REQUEST_TIMEOUT_S = 30.0
_MAX_TOKENS = 64


class OpenAIVLMBackend(VLMBackend):
    """Call OpenAI vision-capable chat models via the ``openai`` SDK."""

    name = "openai"

    def __init__(self) -> None:
        self._client = None
        try:
            import openai  # noqa: F401  # nosemgrep: codacy.python.openai.import-without-guardrails  # reason: availability probe only
        except ImportError:
            self.available = False
            return
        if not os.environ.get("OPENAI_API_KEY"):
            self.available = False
            return
        try:
            # Internal client init; the only input is the caller's prompt.
            from openai import OpenAI  # nosemgrep: codacy.python.openai.import-without-guardrails  # reason: see above
            self._client = OpenAI(timeout=_REQUEST_TIMEOUT_S)
            self.available = True
        except (ImportError, ValueError, RuntimeError) as error:
            autocontrol_logger.warning(
                "OpenAI client init failed: %r", error,
            )
            self.available = False

    def resolve_model(self, model: Optional[str] = None) -> str:
        """Resolve the explicit, environment or provider default model before capture."""
        return model or os.environ.get("AUTOCONTROL_VLM_MODEL") or _DEFAULT_MODEL

    def locate(self, image_bytes: bytes, description: str,
               model: Optional[str] = None,
               image_mime: str = "image/png",
               ) -> Optional[Tuple[int, int]]:
        if not self.available or self._client is None:
            return None
        chosen_model = self.resolve_model(model)
        scale = (1.0, 1.0)
        if image_mime == "image/png":
            image_bytes, scale = _fit_openai_png(image_bytes)
        b64 = base64.standard_b64encode(image_bytes).decode("ascii")
        prompt = LOCATE_PROMPT.format(description=description)
        data_url = f"data:{image_mime};base64,{b64}"
        self.last_usage = None
        try:
            response = self._client.chat.completions.create(
                model=chosen_model,
                max_tokens=_MAX_TOKENS,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url",
                         "image_url": {"url": data_url}},
                    ],
                }],
            )
        # The SDK's errors (rate limit, timeout, 5xx) derive from
        # openai.OpenAIError, a bare Exception, so they escaped here while
        # the LLM backend already caught them.
        except _sdk_errors() + (OSError, ValueError, RuntimeError) as error:
            raise VLMRequestError(f"OpenAI VLM request failed: {error!r}") from error
        self.last_usage = read_usage(response, "prompt_tokens", "completion_tokens")
        try:
            text = response.choices[0].message.content or ""
        except (AttributeError, IndexError):
            text = ""
        coords = parse_coords(text)
        if coords is None:
            return None
        return (int(round(coords[0] / scale[0])), int(round(coords[1] / scale[1])))


def _openai_fitted_size(width: int, height: int) -> Tuple[int, int]:
    """Match OpenAI Vision's documented scaling (2048 long edge, 768 short edge)."""
    w, h = float(width), float(height)
    long_edge = max(w, h)
    if long_edge > 2048.0:
        ratio = 2048.0 / long_edge
        w, h = w * ratio, h * ratio
    short_edge = min(w, h)
    if short_edge > 768.0:
        ratio = 768.0 / short_edge
        w, h = w * ratio, h * ratio
    return max(1, int(round(w))), max(1, int(round(h)))


def _fit_openai_png(png: bytes) -> Tuple[bytes, Tuple[float, float]]:
    """Downscale ``png`` to OpenAI Vision's limits and return ``(png, (sx, sy))``."""
    try:
        from PIL import Image
    except ImportError:
        return png, (1.0, 1.0)
    try:
        image = Image.open(io.BytesIO(png))
    except OSError:
        return png, (1.0, 1.0)
    with image:
        width, height = image.size
        target = _openai_fitted_size(width, height)
        if target == (width, height):
            return png, (1.0, 1.0)
        resized = image.resize(target, Image.Resampling.LANCZOS)
        out = io.BytesIO()
        resized.save(out, format="PNG")
    return out.getvalue(), (target[0] / width, target[1] / height)


def _sdk_errors() -> Tuple[Type[BaseException], ...]:
    """``(openai.OpenAIError,)``, the base of every error the SDK raises.

    Evaluated while an exception is being matched, so it must not raise:
    with an injected client and no SDK installed there is nothing of the
    SDK's to catch.
    """
    errors: Tuple[Type[BaseException], ...] = ()
    try:
        import openai  # nosemgrep: codacy.python.openai.import-without-guardrails  # reason: error type only
    except ImportError:
        return errors
    errors += (openai.OpenAIError,)
    return errors
