"""Documented managed image adapters. Calls require the experiment consent gate."""

import base64
import math
import re
from threading import Event
from typing import Any

import httpx

from slopepack.image_experiments import (
    Capabilities,
    Control,
    ImageRequest,
    ProviderError,
    ProviderImage,
    png_dimensions,
)

SIZE = (1024, 1024)
CAP_MICROUSD = 300_000
GEMINI_MAX_OUTPUT_TOKENS = 4096
_REFERENCES = frozenset({Control.rgb, Control.clay})
_MAX_BYTES = 4_000_000


def _references(request: ImageRequest) -> list[tuple[str, bytes]]:
    images = [item for item in request.controls if item.control in _REFERENCES]
    if (
        not 1 <= len(images) <= 2
        or images[0].control is not Control.rgb
        or len(request.prompt) > 4000
        or max(request.input_size) > 1024
        or request.output_size != SIZE
    ):
        raise ValueError(
            "provider requires RGB first, at most two references, and a bounded 1K request"
        )
    output = []
    for item in images:
        if len(item.content) >= _MAX_BYTES or png_dimensions(item.content) != request.input_size:
            raise ValueError("reference PNG does not match the registered grid or byte limit")
        output.append((f"{item.control.value}.png", item.content))
    return output


def _post(
    http: httpx.Client,
    url: str,
    cancelled: Event,
    **request: Any,
) -> dict[str, Any]:
    if cancelled.is_set():
        raise ProviderError("cancelled")
    try:
        response = http.post(url, follow_redirects=False, timeout=70, **request)
    except httpx.RequestError as error:
        raise ProviderError("transient") from error
    if response.status_code in (408, 429) or response.status_code >= 500:
        raise ProviderError("transient")
    if not response.is_success:
        raise ProviderError("rejected")
    content = response.json()
    if not isinstance(content, dict):
        raise ProviderError("provider_error")
    return content


def _counter(data: dict, key: str) -> int:
    value = data[key]
    if type(value) is not int or value < 0:
        raise ValueError("usage counter is missing or invalid")
    return value


def _openai_cost(body: dict) -> int | None:
    try:
        usage = body["usage"]
        details = usage["input_tokens_details"]
        return (
            5 * _counter(details, "text_tokens")
            + 8 * _counter(details, "image_tokens")
            + 30 * _counter(usage, "output_tokens")
        )
    except (KeyError, TypeError, ValueError):
        return None


def _gemini_cost(body: dict) -> int | None:
    try:
        usage = body["usage"]
        modality = usage["output_tokens_by_modality"]
        if not modality or {part["modality"] for part in modality} - {"text", "image"}:
            return None
        if not any(part["modality"] == "image" for part in modality):
            return None
        if sum(_counter(part, "tokens") for part in modality) != _counter(
            usage, "total_output_tokens"
        ):
            return None
        output = sum(
            (60 if part["modality"] == "image" else 3) * _counter(part, "tokens")
            for part in modality
        )
        input_tokens = _counter(usage, "total_input_tokens")
        thoughts = _counter(usage, "total_thought_tokens") if "total_thought_tokens" in usage else 0
        return math.ceil(input_tokens * 0.5 + output + thoughts * 3)
    except (KeyError, TypeError, ValueError):
        return None


def _reported_model(value: object, family: str) -> str | None:
    if isinstance(value, str) and re.fullmatch(family + r"[a-z0-9.-]{1,65}", value):
        return value
    return None


class OpenAIImageProvider:
    capabilities = Capabilities(
        "openai",
        "gpt-image-2.6-flare",
        True,
        _REFERENCES | {Control.native_mask},
        2,
        (SIZE,),
        "default abuse logs up to 30 days",
        False,
        CAP_MICROUSD,
    )

    def __init__(self, http: httpx.Client, api_key: str) -> None:
        if not api_key:
            raise ValueError("OpenAI API credential required")
        self._http = http
        self._key = api_key

    def validate_request(self, request: ImageRequest) -> None:
        _references(request)
        mask = next(
            (item.content for item in request.controls if item.control == Control.native_mask), None
        )
        if mask is not None and (
            len(mask) >= _MAX_BYTES
            or png_dimensions(mask) != request.input_size
            or mask[25] not in (4, 6)
        ):
            raise ValueError("edit mask requires alpha and the registered input grid")

    def generate(self, request: ImageRequest, cancelled: Event) -> ProviderImage:
        refs = _references(request)
        files = [("image[]", (name, data, "image/png")) for name, data in refs]
        mask = next(
            (item.content for item in request.controls if item.control == Control.native_mask), None
        )
        if mask is not None:
            files.append(("mask", ("edit-mask.png", mask, "image/png")))
        model = self.capabilities.model
        body = _post(
            self._http,
            "https://api.openai.com/v1/images/edits",
            cancelled,
            headers={"Authorization": f"Bearer {self._key}"},
            files=files,
            data={
                "model": model,
                "prompt": request.prompt,
                "size": "1024x1024",
                "quality": "medium",
                "complexity": "medium",
                "n": "1",
                "output_format": "png",
            },
        )
        cost = _openai_cost(body)
        images = body.get("data", [])
        return ProviderImage(
            base64.b64decode(images[0]["b64_json"], validate=True) if len(images) == 1 else b"",
            cost if cost is not None else CAP_MICROUSD,
            _reported_model(body.get("model"), "gpt-image-"),
            "estimate" if cost is not None else "reserved",
        )


class GeminiImageProvider:
    capabilities = Capabilities(
        "gemini",
        "gemini-3.1-flash-image",
        True,
        _REFERENCES,
        2,
        (SIZE,),
        "paid tier, 55-day abuse retention",
        False,
        CAP_MICROUSD,
    )

    def __init__(self, http: httpx.Client, api_key: str) -> None:
        if not api_key:
            raise ValueError("Gemini API credential required")
        self._http = http
        self._key = api_key

    def validate_request(self, request: ImageRequest) -> None:
        _references(request)

    def generate(self, request: ImageRequest, cancelled: Event) -> ProviderImage:
        refs = _references(request)
        model = self.capabilities.model
        parts = [{"type": "text", "text": request.prompt}]
        parts.extend(
            {
                "type": "image",
                "mime_type": "image/png",
                "data": base64.b64encode(data).decode(),
            }
            for _, data in refs
        )
        body = _post(
            self._http,
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            cancelled,
            headers={"x-goog-api-key": self._key},
            json={
                "model": model,
                "store": False,
                "input": parts,
                "generation_config": {"max_output_tokens": GEMINI_MAX_OUTPUT_TOKENS},
                "response_format": {
                    "type": "image",
                    "mime_type": "image/png",
                    "aspect_ratio": "1:1",
                    "image_size": "1K",
                },
            },
        )
        cost = _gemini_cost(body)
        images = [
            part
            for step in body.get("steps", [])
            if step.get("type") == "model_output"
            for part in step.get("content", [])
            if part.get("type") == "image"
        ]
        valid = (
            body.get("status") == "completed"
            and len(images) == 1
            and images[0].get("mime_type") == "image/png"
        )
        return ProviderImage(
            base64.b64decode(images[0]["data"], validate=True) if valid else b"",
            cost if cost is not None else CAP_MICROUSD,
            _reported_model(body.get("model"), "gemini-"),
            "estimate" if cost is not None else "reserved",
        )
