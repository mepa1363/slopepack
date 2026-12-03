"""Allowlisted fal image endpoints for the synthetic C3 experiment."""

import base64
import json
import re
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from threading import Event

import httpx

from slopepack.image_experiments import (
    Capabilities,
    Control,
    ImageRequest,
    ProviderError,
    ProviderImage,
    png_dimensions,
)
from slopepack.image_providers import SIZE, _references

FLARE = "openai/gpt-image-2.6/flare/edit"
NANO = "fal-ai/nano-banana-2/edit"
NANO_ORIGINAL = "fal-ai/nano-banana/edit"
# Make it real default (M7-02). The endpoint id, payload fields and price are from the plan and
# have not been checked against fal (no network here): the owner confirms them before live use.
FLUX_DEPTH = "fal-ai/flux-pro/v1/depth"
FLUX_SIZE = (1024, 768)
PNG_URI = "data:image/png;base64,"
FIXED_PRICE_MICROUSD = {NANO: 80_000, NANO_ORIGINAL: 39_800, FLUX_DEPTH: 50_000}
LIMITS = {FLARE: (300_000, 1_000_000)} | {
    model: (price, price) for model, price in FIXED_PRICE_MICROUSD.items()
}


def _inline(data: bytes) -> str:
    return PNG_URI + base64.b64encode(data).decode("ascii")


class FalImageProvider:
    def __init__(
        self, http: httpx.Client, key: str, endpoint: str, *, allow_live_nano: bool = False
    ) -> None:
        if endpoint not in LIMITS or not key:
            raise ValueError("expected a supported fal endpoint and a local credential")
        self._http, self._key = http, key
        self._allow_live_nano = allow_live_nano and endpoint in FIXED_PRICE_MICROUSD
        self.last_request_id: str | None = None
        self.last_http_status: int | None = None
        controls = {Control.rgb, Control.clay}
        if endpoint == FLUX_DEPTH:
            controls = {Control.reference_depth}
        if endpoint == FLARE:
            controls.add(Control.native_mask)
        self.capabilities = Capabilities(
            "fal",
            endpoint,
            True,
            frozenset(controls),
            1 if endpoint == FLUX_DEPTH else 2,
            (FLUX_SIZE,) if endpoint == FLUX_DEPTH else (SIZE,),
            "inline media and request history storage disabled; deployment logging may apply",
            endpoint == FLUX_DEPTH,
            LIMITS[endpoint][0],
        )

    def _flux_payload(self, request: ImageRequest) -> dict:
        (depth,) = request.controls  # the capabilities allow exactly one control
        if depth.control is not Control.reference_depth:
            raise ValueError("unsupported fal control")
        if png_dimensions(depth.content) != request.input_size or depth.content[25] != 0:
            raise ValueError("fal depth control requires a grayscale PNG on the input grid")
        data = {
            "prompt": request.prompt,
            "control_image_url": _inline(depth.content),
            "image_size": {"width": FLUX_SIZE[0], "height": FLUX_SIZE[1]},
            "num_images": 1,
            "output_format": "png",
            "sync_mode": True,
            "safety_tolerance": "2",
        }
        if request.seed is not None:
            data["seed"] = request.seed
        return data

    def _payload(self, request: ImageRequest) -> dict:
        if self.capabilities.model == FLUX_DEPTH:
            return self._flux_payload(request)
        refs = _references(request)
        if any(item.control not in self.capabilities.controls for item in request.controls):
            raise ValueError("unsupported fal control")
        data = {
            "prompt": request.prompt,
            "image_urls": [_inline(data) for _, data in refs],
            "num_images": 1,
            "output_format": "png",
            "sync_mode": True,
        }
        if self.capabilities.model == FLARE:
            data.update(
                image_size={"width": 1024, "height": 1024},
                quality="medium",
                reasoning_effort="medium",
            )
            for item in request.controls:
                if item.control == Control.native_mask:
                    if png_dimensions(item.content) != request.input_size or item.content[25] != 0:
                        raise ValueError("fal edit mask requires grayscale, white-edit black-keep")
                    data["mask_url"] = _inline(item.content)
        elif self.capabilities.model == NANO:
            data.update(
                aspect_ratio="1:1",
                resolution="1K",
                limit_generations=True,
                enable_web_search=False,
                enable_image_search=False,
            )
        else:
            data["aspect_ratio"] = "1:1"
        return data

    def validate_request(self, request: ImageRequest) -> None:
        self._payload(request)

    def generate(self, request: ImageRequest, cancelled: Event) -> ProviderImage:
        self.last_request_id = None
        self.last_http_status = None
        if cancelled.is_set():
            raise ProviderError("cancelled")
        if not self._allow_live_nano:
            raise ProviderError("rejected")
        try:
            response = self._http.post(
                "https://fal.run/" + self.capabilities.model,
                json=self._payload(request),
                headers={
                    "Authorization": "Key " + self._key,
                    "X-Fal-Store-IO": "0",
                    "X-Fal-No-Retry": "1",
                    "X-Fal-Request-Start-Timeout": "30",
                    "x-app-fal-disable-fallback": "true",
                    "X-Fal-Object-Lifecycle-Preference": json.dumps(
                        {"expiration_duration_seconds": 3600}
                    ),
                },
                follow_redirects=False,
                timeout=150,
            )
        except httpx.RequestError as exc:
            raise ProviderError("transient") from exc
        self.last_http_status = response.status_code
        request_id = response.headers.get("x-fal-request-id", "")
        if re.fullmatch(r"[a-fA-F0-9-]{36}", request_id):
            self.last_request_id = request_id
        cap, unit = LIMITS[self.capabilities.model]
        cost, basis = cap, "reserved"
        recorded_units = response.headers.get("x-fal-billable-units")
        if recorded_units is not None:
            try:
                units = Decimal(recorded_units)
            except InvalidOperation as exc:
                raise ProviderError("provider_error") from exc
            if not units.is_finite() or units < 0:
                raise ProviderError("provider_error")
            if units > 1000:
                raise ProviderError("over_cap")
            cost = int((units * unit).to_integral_value(rounding=ROUND_CEILING))
            basis = "estimate"
        if cost > cap:
            return ProviderImage(b"", cost, cost_basis=basis)
        if not response.is_success:
            raise ProviderError(
                "transient"
                if response.status_code >= 500 or response.status_code == 429
                else "rejected"
            )
        images = response.json().get("images", [])
        data = images[0].get("url", "") if len(images) == 1 else ""
        content = b""
        if isinstance(data, str) and data.startswith(PNG_URI) and len(data) <= 12_000_000:
            try:
                content = base64.b64decode(data[len(PNG_URI) :], validate=True)
            except ValueError:
                pass
        return ProviderImage(content, cost, cost_basis=basis)
