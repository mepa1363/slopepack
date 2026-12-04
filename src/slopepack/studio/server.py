"""Same-origin HTTP service for locally launched Studio."""

import base64
import binascii
import errno
import hmac
import json
import math
import mimetypes
import re
import secrets
import shutil
import webbrowser
from collections.abc import Callable
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import Field, StringConstraints, ValidationError, model_validator

from slopepack import objects as design_objects
from slopepack.image_experiments import ImageProvider
from slopepack.options import OptionsError
from slopepack.pack_structures import MAX_EAVE_M, MIN_EAVE_M
from slopepack.scene_contract import Camera
from slopepack.sources import llm
from slopepack.studio import (
    capture,
    chat,
    delivery,
    design,
    engine,
    make_real,
    oplog,
    options_edit,
    photos,
    starter_offer,
)
from slopepack.studio import drawing as studio_drawing
from slopepack.studio import objects as studio_objects
from slopepack.studio.core import (
    CreateProject,
    Identifier,
    Jobs,
    Label,
    Projects,
    Request,
    StudioError,
    preview_path,
    studio_dir,
    trusted,
)
from slopepack.writer import lot_writer

DIST = Path(__file__).resolve().parents[3] / "viewer" / "studio-dist"
ASSETS = Path(__file__).resolve().parents[3] / "assets"
UUID_PATH = r"[a-f0-9]{32}"
HEX32 = UUID_PATH
JSON_LIMIT = 2_000_000
PASSES_LIMIT = 16_000_000  # four base64 passes at 1024 by 768
PREVIEW_FILES = {"index.html", "pack.json", "terrain.bin", "terrain.bin.gz"}
Revision = Annotated[int, Field(strict=True, ge=0)]


class RevisionRequest(Request):
    expected_revision: Revision


class ResolveRequest(RevisionRequest):
    parcel_id: Label | None = None
    address: Label | None = None


class BuildRequest(RevisionRequest):
    kind: Literal["build"] = "build"
    candidate_id: Identifier | None = None
    terrain_id: Label | None = None
    dem_upload: Identifier | None = None
    projection_upload: Identifier | None = None
    vertical_datum: Label | None = None


class DraftRequest(RevisionRequest):
    action: Literal["edit", "undo", "redo", "import"] = "edit"
    draft: design.Draft | None = None
    source_options_sha: str | None = None


class DesignOpsRequest(RevisionRequest):
    """Design ops to append to the log. `base_cursor` truncates the log first (undo and redo)."""

    base_cursor: Annotated[int, Field(strict=True, ge=0)] | None = None
    ops: list[dict] = Field(max_length=200)


class CheckRequest(RevisionRequest):
    kind: Literal["check"] = "check"


class AdoptRequest(RevisionRequest):
    kind: Literal["adopt"]


class CaptureRequest(RevisionRequest):
    kind: Literal["fuse", "align"]
    scan: Identifier
    metadata: Identifier
    initial: Identifier | None = None
    ground: Identifier | None = None
    checkpoints: Identifier | None = None
    gps: Label | None = None


class QARequest(RevisionRequest):
    kind: Literal["qa"]
    reference: Identifier
    role: Literal["checkpoints", "reference"]
    vertical_datum: Label | None = None
    anchors: Identifier | None = None
    surface: Literal["base", "fused"] = "base"
    calibrate: list[Literal["measured", "inferred"]] = Field(default_factory=list, max_length=2)


class ArchiveRequest(RevisionRequest):
    archived: bool


class SurfaceRequest(RevisionRequest):
    surface: Literal["base", "fused"]


class EaveRequest(RevisionRequest):
    """The homeowner's eave height of one building. height_m null clears it; with no footprint
    it clears every stored confirmation (including ones that match no building any more)."""

    footprint: Annotated[int, Field(strict=True, ge=0, le=1000)] | None = None
    height_m: Annotated[float, Field(ge=MIN_EAVE_M, le=MAX_EAVE_M)] | None

    @model_validator(mode="after")
    def _a_height_needs_a_building(self) -> "EaveRequest":
        if self.height_m is not None and self.footprint is None:
            raise ValueError("a height needs the footprint it belongs to")
        return self


class TreeRequest(RevisionRequest):
    """Confirm or remove a tree candidate (by its fingerprint), or with decision null take the
    decision back; every stored decision is cleared only with an explicit clear_all."""

    fingerprint: Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")] | None = None
    decision: Literal["user-confirmed", "removed"] | None = None
    clear_all: bool = False

    @model_validator(mode="after")
    def _a_decision_needs_a_tree(self) -> "TreeRequest":
        if self.clear_all:
            if self.fingerprint is not None or self.decision is not None:
                raise ValueError("clear_all stands alone: no fingerprint, no decision")
        elif self.fingerprint is None:
            raise ValueError(
                "name the tree (fingerprint), or pass clear_all to clear every decision"
            )
        return self


Easting = Annotated[float, Field(ge=100_000, le=1_000_000)]
Northing = Annotated[float, Field(ge=0, le=10_000_000)]
Heading = Annotated[float, Field(ge=0, lt=360)]


class ObjectAddRequest(RevisionRequest):
    """Place an object where the homeowner clicked (EPSG:2955). A fence takes the dragged end."""

    kind: design_objects.Kind
    option: design.Slot
    x: Easting
    y: Northing
    heading_deg: Heading = 0.0
    end_x: Easting | None = None
    end_y: Northing | None = None

    @model_validator(mode="after")
    def _an_end_is_a_point(self) -> "ObjectAddRequest":
        if (self.end_x is None) != (self.end_y is None):
            raise ValueError("an end point needs both end_x and end_y")
        if self.end_x is not None and self.kind != design_objects.FENCE:
            raise ValueError("only a fence is dragged to an end point")
        if self.end_x is not None:
            length = math.hypot(self.end_x - self.x, self.end_y - self.y)  # type: ignore[operator]
            if length > design_objects.FENCE_MAX_LENGTH_M:
                raise ValueError(f"a fence is at most {design_objects.FENCE_MAX_LENGTH_M:g} m long")
        return self


class ObjectUpdateRequest(RevisionRequest):
    """Move an object (its centre to x, y) and/or turn it to a heading."""

    x: Easting | None = None
    y: Northing | None = None
    heading_deg: Heading | None = None

    @model_validator(mode="after")
    def _a_change(self) -> "ObjectUpdateRequest":
        if (self.x is None) != (self.y is None):
            raise ValueError("a move needs both x and y")
        if self.x is None and self.heading_deg is None:
            raise ValueError("nothing to change: give x and y, or heading_deg")
        return self


class OptionCreateRequest(RevisionRequest):
    """A new option in the first free slot, empty or a copy of another option."""

    name: Label | None = None
    duplicate_of: design.Slot | None = None


class OptionRenameRequest(RevisionRequest):
    name: Label


class ChatRequest(RevisionRequest):
    """One message about the option being edited. The homeowner must have agreed to send it."""

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    option: design.Slot
    acknowledged: bool = False
    propose: bool = False  # return the edit as a pending diff; publish nothing


class PassObject(Request):
    code: Annotated[int, Field(strict=True, ge=1, le=10_000)]
    id: Identifier
    kind: design_objects.Kind


class MakeRealPrepareRequest(RevisionRequest):
    """The passes the browser rendered from the current camera, each base64 encoded."""

    option: design.Slot
    sample: Annotated[int, Field(strict=True, ge=0, le=99)] = 0
    camera: Camera
    rgb_png: str
    clay_png: str
    depth_f32: str
    ids_u32: str
    objects: list[PassObject] = Field(max_length=500)


class MakeRealRunRequest(RevisionRequest):
    request_sha256: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    acknowledged: bool = False


Stroke = Annotated[list[tuple[Easting, Northing]], Field(min_length=3, max_length=2000)]


class DrawingPreviewRequest(RevisionRequest):
    """A stroke the viewer raycast onto the terrain (EPSG:2955); say what cleaning would do."""

    option: design.Slot
    stroke: Stroke
    cleanup: bool = True


class DrawnObjectRequest(DrawingPreviewRequest):
    """Make the drawn shape an object of this kind. The server cleans the raw stroke itself."""

    kind: design_objects.Kind


Height = Annotated[float, Field(ge=-1000, le=10_000)]


class PosePair(Request):
    """An image point (pixels, in the displayed photo) and the model point it shows (EPSG:2955,
    CGVD2013 height)."""

    u: Annotated[float, Field(ge=0, le=100_000)]
    v: Annotated[float, Field(ge=0, le=100_000)]
    point: tuple[Easting, Northing, Height]


class PhotoPoseRequest(Request):
    """Match a stored photo to the model and draw this option over it."""

    option: design.Slot
    pairs: list[PosePair] = Field(max_length=50)


class DeliveryRequest(RevisionRequest):
    options: list[design.Slot] = Field(default_factory=list, max_length=3)
    formats: list[delivery.Format] = Field(min_length=1, max_length=4)
    starting_option: design.Slot | None = None
    contractor: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=1600)
    acknowledged: bool = False


JobRequest = BuildRequest | CheckRequest | AdoptRequest | CaptureRequest | QARequest


class JobBody(Request):
    job: Annotated[JobRequest, Field(discriminator="kind")]


class StudioServer(ThreadingHTTPServer):
    jobs: Jobs | None = None  # Unset when binding the port fails, so closing stays safe.

    def __init__(
        self,
        root: Path,
        port: int,
        dist: Path = DIST,
        provider: Callable[[], llm.ChatProvider] = llm.AnthropicProvider,
        image_provider: Callable[[], ImageProvider] = make_real.default_provider,
    ):
        super().__init__(("127.0.0.1", port), Handler)
        self.chat_provider = provider  # built inside the job, so a missing key is a job error
        self.image_provider = image_provider  # the same: no key means no provider, no call
        self.projects = Projects(root)
        self.jobs = Jobs(self.projects)
        self.session = secrets.token_urlsafe(32)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.dist = dist

    def server_close(self) -> None:
        super().server_close()
        if self.jobs:
            self.jobs.pool.shutdown()


class Handler(BaseHTTPRequestHandler):
    server: StudioServer
    protocol_version = "HTTP/1.0"

    def setup(self) -> None:
        self.request.settimeout(30)
        super().setup()

    def log_message(self, *_args) -> None:
        # Request targets can carry private artifact references.
        return

    def _reply(self, status: int, content_type: str, size: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()

    def _json(self, data, status: int = 200) -> None:
        body = json.dumps(data, allow_nan=False).encode()
        self._reply(status, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def _file(self, path: Path) -> None:
        if not path.is_file() or path.is_symlink():
            raise KeyError(path.name)
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as f:
            self._reply(200, ctype, path.stat().st_size)
            shutil.copyfileobj(f, self.wfile)

    def _yard_asset(self, path: str) -> Path:
        parts = path.removeprefix("/yard-assets/").split("/")
        if not parts or any(
            part in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9._-]+", part) for part in parts
        ):
            raise KeyError(path)
        root = ASSETS.resolve()
        target = root.joinpath(*parts)
        if target.is_symlink() or not target.resolve().is_relative_to(root):
            raise KeyError(path)
        return target

    def _size(self, limit: int) -> int:
        size = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,12}", size):
            raise StudioError("size", "A valid Content-Length is required.", status=400)
        length = int(size)
        if length > limit:
            raise StudioError("size", f"The request exceeds the {limit:,} byte limit.", status=413)
        return length

    def _body(self, model: type[Request], limit: int = JSON_LIMIT):
        if self.headers.get_content_type() != "application/json":
            raise StudioError("content_type", "Send an application/json request.", status=400)
        return model.model_validate_json(self.rfile.read(self._size(limit)))

    def _authorized(self) -> None:
        session = self.headers.get("X-Studio-Session", "").encode()
        if not hmac.compare_digest(session, self.server.session.encode()):
            raise StudioError(
                "session",
                "This Studio page isn't connected to the running launcher. "
                "Open Studio again from the launcher.",
                status=403,
            )
        if self.command != "GET" and self.headers.get("Origin") != self.server.origin:
            raise StudioError(
                "origin",
                "Changes are accepted only from the Studio page the launcher opened.",
                status=403,
            )

    def _start(self, lot, kind, action) -> None:
        self._json(self.server.jobs.start(lot, kind, action).read(), HTTPStatus.ACCEPTED)

    def _project(self, lot, tail: str) -> None:
        method = self.command
        folder = studio_dir(lot)
        cfg = self.server.projects
        if not tail and method == "GET":
            self._json(cfg.describe(lot))
        elif tail == "/archive" and method == "PUT":
            req = self._body(ArchiveRequest)
            with lot_writer(lot.root):
                current = engine.require_revision(lot, req.expected_revision)
                engine.save_state(
                    lot,
                    {**current, "archived": req.archived, "revision": req.expected_revision + 1},
                )
                self._json(cfg.describe(lot))
        elif tail == "/resolve" and method == "GET":
            self._json(engine.candidates(lot))
        elif tail == "/resolve" and method == "POST":
            req = self._body(ResolveRequest)
            lookup = req.parcel_id or (None if req.address else cfg.record(lot).lookup_parcel)
            self._start(
                lot,
                "resolve",
                partial(
                    engine.find,
                    lot,
                    parcel_id=lookup,
                    expected=req.expected_revision,
                    address=req.address,
                ),
            )
        elif tail == "/jobs" and method == "GET":
            self._json(self.server.jobs.for_project(cfg.record(lot).id))
        elif tail == "/jobs" and method == "POST":
            self._job(lot, self._body(JobBody).job)
        elif tail == "/draft" and method == "GET":
            self._json(design.draft_state(lot))
        elif tail == "/draft" and method == "PUT":
            req = self._body(DraftRequest)
            with lot_writer(lot.root):
                self._json(
                    design.save_draft(
                        lot, req.expected_revision, req.draft, req.action, req.source_options_sha
                    )
                )
        elif tail == "/design" and method == "GET":
            self._json(design.design_state(lot))
        elif tail == "/design/ops" and method == "POST":
            req = self._body(DesignOpsRequest)
            with lot_writer(lot.root):
                self._json(
                    design.post_ops(
                        lot,
                        req.expected_revision,
                        req.ops,
                        req.base_cursor,
                        origins=("hand", "template"),
                        issued=oplog.issued(lot),
                    )
                )
        elif re.fullmatch(r"/starters/[ABC]", tail) and method == "GET":
            self._json(starter_offer.offer(lot, tail.rsplit("/", 1)[1]))
        elif tail == "/validate-design" and method == "POST":
            req = self._body(CheckRequest)
            self._start(
                lot,
                "validate",
                partial(
                    design.validate,
                    lot,
                    expected=req.expected_revision,
                ),
            )
        elif tail == "/checks" and method == "GET":
            self._json(design.checks(lot))
        elif tail == "/uploads" and method == "POST":
            role = self.headers.get("X-Studio-File-Role", "")
            name = self.headers.get("X-Studio-File-Name", "")
            size = self._size(capture.MAX_UPLOAD)
            self._json(capture.store_upload(lot, role, name, size, self.rfile), HTTPStatus.CREATED)
        elif tail == "/photos" and method == "POST":
            if self.headers.get_content_type() != "image/jpeg":
                raise StudioError("content_type", "Send an image/jpeg request.", status=400)
            size = self._size(photos.MAX_PHOTO)
            if size == 0:
                raise StudioError("size", "The photo is empty.", status=400)
            self._json(photos.store_photo(lot, self.rfile.read(size)), HTTPStatus.CREATED)
        elif method == "GET" and (
            match := re.fullmatch(rf"/photos/({photos.PHOTO_ID})\.jpg", tail)
        ):
            self._file(photos.photo_path(lot, match[1]))
        elif method == "POST" and (
            match := re.fullmatch(rf"/photos/({photos.PHOTO_ID})/pose", tail)
        ):
            req = self._body(PhotoPoseRequest)
            pairs = [p.model_dump() for p in req.pairs]
            self._json(photos.pose(lot, match[1], req.option, pairs))
        elif tail == "/surfaces/mask" and method == "GET":
            self._json(capture.surface_mask(lot))
        elif tail == "/surfaces" and method == "GET":
            self._json(capture.surfaces(lot))
        elif tail == "/active-surface" and method == "PUT":
            req = self._body(SurfaceRequest)
            self._start(
                lot,
                "activate",
                partial(capture.activate, lot, expected=req.expected_revision, surface=req.surface),
            )
        elif tail == "/eave" and method == "PUT":
            req = self._body(EaveRequest)
            self._start(
                lot,
                "eave",
                partial(
                    engine.confirm_eave,
                    lot,
                    expected=req.expected_revision,
                    footprint=req.footprint,
                    height_m=req.height_m,
                ),
            )
        elif tail == "/trees" and method == "PUT":
            req = self._body(TreeRequest)
            self._start(
                lot,
                "trees",
                partial(
                    engine.confirm_tree,
                    lot,
                    expected=req.expected_revision,
                    fingerprint=req.fingerprint,
                    decision=req.decision,
                    clear_all=req.clear_all,
                ),
            )
        elif tail == "/objects" and method == "POST":
            req = self._body(ObjectAddRequest)
            end = None if req.end_x is None else (req.end_x, req.end_y)
            self._start(
                lot,
                "objects",
                partial(
                    studio_objects.add_object,
                    lot,
                    expected=req.expected_revision,
                    kind=req.kind,
                    option=req.option,
                    x=req.x,
                    y=req.y,
                    heading_deg=req.heading_deg,
                    end=end,
                    object_id=uuid4().hex,
                ),
            )
        elif tail == "/drawings/preview" and method == "POST":
            req = self._body(DrawingPreviewRequest)
            self._json(
                studio_drawing.preview(
                    lot,
                    req.expected_revision,
                    option=req.option,
                    stroke=req.stroke,
                    cleanup=req.cleanup,
                )
            )
        elif tail == "/objects/drawn" and method == "POST":
            req = self._body(DrawnObjectRequest)
            self._start(
                lot,
                "objects",
                partial(
                    studio_drawing.add_drawn_object,
                    lot,
                    expected=req.expected_revision,
                    kind=req.kind,
                    option=req.option,
                    stroke=req.stroke,
                    cleanup=req.cleanup,
                    object_id=uuid4().hex,
                ),
            )
        elif re.fullmatch(rf"/objects/{HEX32}", tail) and method == "PUT":
            req = self._body(ObjectUpdateRequest)
            self._start(
                lot,
                "objects",
                partial(
                    studio_objects.update_object,
                    lot,
                    expected=req.expected_revision,
                    object_id=tail.rsplit("/", 1)[1],
                    x=req.x,
                    y=req.y,
                    heading_deg=req.heading_deg,
                ),
            )
        elif re.fullmatch(rf"/objects/{HEX32}", tail) and method == "DELETE":
            req = self._body(RevisionRequest)
            self._start(
                lot,
                "objects",
                partial(
                    studio_objects.remove_object,
                    lot,
                    expected=req.expected_revision,
                    object_id=tail.rsplit("/", 1)[1],
                ),
            )
        elif tail == "/chat" and method == "GET":
            self._json(chat.chat_status(lot))
        elif tail == "/chat" and method == "POST":
            req = self._body(ChatRequest)
            self._start(
                lot,
                "chat",
                partial(
                    chat.run_chat,
                    lot,
                    expected=req.expected_revision,
                    message=req.message,
                    option=req.option,
                    acknowledged=req.acknowledged,
                    propose=req.propose,
                    provider=self.server.chat_provider,
                ),
            )
        elif tail == "/make-real" and method == "GET":
            self._json(make_real.status(lot))
        elif tail == "/make-real/prepare" and method == "POST":
            req = self._body(MakeRealPrepareRequest, PASSES_LIMIT)
            try:
                passes = {
                    "rgb": base64.b64decode(req.rgb_png, validate=True),
                    "clay": base64.b64decode(req.clay_png, validate=True),
                    "depth": base64.b64decode(req.depth_f32, validate=True),
                    "ids": base64.b64decode(req.ids_u32, validate=True),
                }
            except (binascii.Error, ValueError):
                raise StudioError("make_real_input", "A pass is not valid base64.") from None
            self._json(
                make_real.prepare(
                    lot,
                    req.expected_revision,
                    option=req.option,
                    camera=req.camera.model_dump(mode="json"),
                    passes=passes,
                    objects=[item.model_dump() for item in req.objects],
                    sample=req.sample,
                )
            )
        elif tail == "/make-real/run" and method == "POST":
            req = self._body(MakeRealRunRequest)
            self._start(
                lot,
                "make_real",
                partial(
                    make_real.run,
                    lot,
                    expected=req.expected_revision,
                    request_sha256=req.request_sha256,
                    acknowledged=req.acknowledged,
                    provider=self.server.image_provider,
                ),
            )
        elif tail.startswith("/make-real/images/") and method == "GET":
            match = re.fullmatch(r"/make-real/images/([a-f0-9]{64})\.png", tail)
            if not match:
                raise KeyError(tail)
            self._file(folder / "make_real" / "images" / f"{match[1]}.png")
        elif tail == "/options" and method == "POST":
            req = self._body(OptionCreateRequest)
            self._start(
                lot,
                "options",
                partial(
                    options_edit.create_option,
                    lot,
                    expected=req.expected_revision,
                    name=req.name,
                    duplicate_of=req.duplicate_of,
                ),
            )
        elif re.fullmatch(r"/options/[ABC]", tail) and method == "PUT":
            req = self._body(OptionRenameRequest)
            self._start(
                lot,
                "options",
                partial(
                    options_edit.rename_option,
                    lot,
                    expected=req.expected_revision,
                    slot=tail[-1],
                    name=req.name,
                ),
            )
        elif re.fullmatch(r"/options/[ABC]", tail) and method == "DELETE":
            req = self._body(RevisionRequest)
            self._start(
                lot,
                "options",
                partial(
                    options_edit.delete_option,
                    lot,
                    expected=req.expected_revision,
                    slot=tail[-1],
                ),
            )
        elif tail == "/alignment" and method == "GET":
            ident = engine.state(lot).get("alignment_id")
            if not ident:
                raise KeyError(tail)
            self._file(preview_path(lot, ident, private=True) / "index.html")
        elif tail == "/deliveries" and method == "GET":
            self._json(delivery.deliveries(lot))
        elif tail == "/deliveries" and method == "POST":
            req = self._body(DeliveryRequest)
            self._start(
                lot,
                "package",
                partial(
                    delivery.generate,
                    lot,
                    expected=req.expected_revision,
                    slots=list(dict.fromkeys(req.options)),
                    formats=list(dict.fromkeys(req.formats)),
                    selected=req.starting_option,
                    contractor=req.contractor,
                    note=req.note,
                    acknowledged=req.acknowledged,
                ),
            )
        elif tail.startswith("/deliveries/") and method == "GET":
            match = re.fullmatch(rf"/deliveries/({UUID_PATH})/(.+)", tail)
            if not match or match[2] not in delivery.PUBLIC_FILES:
                raise KeyError(tail)
            self._file(folder / "deliveries" / match[1] / match[2])
        elif tail.startswith("/artifacts/") and method == "GET":
            parts = tail.removeprefix("/artifacts/").split("/")
            file = parts[-1]
            if file not in PREVIEW_FILES or len(parts) not in (1, 2):
                raise KeyError(file)
            ident = parts[0] if len(parts) == 2 else engine.state(lot).get("preview_id")
            source = preview_path(lot, ident) if ident else lot.pack
            self._file(source / file)
        else:
            raise KeyError(tail)

    def _job(self, lot, req: JobRequest) -> None:
        expected = req.expected_revision
        match req:
            case BuildRequest():
                tile = capture.upload(lot, "dem", req.dem_upload)
                projection = capture.upload(lot, "projection", req.projection_upload)
                if tile and (not req.vertical_datum or not projection):
                    raise StudioError(
                        "datum", "Provide the City projection file and declared vertical datum."
                    )
                if tile and tile.stem.casefold() != projection.stem.casefold():
                    raise StudioError(
                        "dem_projection",
                        "Use the projection file with the same name as the City grid.",
                    )
                city_dem = (tile, projection, req.vertical_datum) if tile else None
                task = partial(
                    engine.build,
                    lot,
                    expected=expected,
                    candidate_id=req.candidate_id,
                    terrain_id=req.terrain_id,
                    city_dem=city_dem,
                )
            case CheckRequest():
                task = partial(
                    design.recalculate,
                    lot,
                    expected=expected,
                )
            case AdoptRequest():
                task = partial(engine.adopt, lot, expected=expected)
            case CaptureRequest():
                scan = capture.upload(lot, "scan", req.scan)
                metadata = capture.upload(lot, "metadata", req.metadata)
                if req.kind == "align":
                    task = partial(
                        capture.prepare_alignment,
                        lot,
                        expected=expected,
                        scan=scan,
                        metadata=metadata,
                    )
                else:
                    task = partial(
                        capture.fit,
                        lot,
                        expected=expected,
                        scan=scan,
                        metadata=metadata,
                        initial=capture.upload(lot, "initial", req.initial),
                        ground=capture.upload(lot, "ground", req.ground),
                        checkpoints=capture.upload(lot, "checkpoints", req.checkpoints),
                        gps=req.gps,
                    )
            case QARequest():
                task = partial(
                    capture.verify_surface,
                    lot,
                    expected=expected,
                    reference=capture.upload(lot, req.role, req.reference),
                    datum=req.vertical_datum,
                    anchors=capture.upload(lot, "anchors", req.anchors),
                    surface=req.surface,
                    calibrate=req.calibrate,
                )
        self._start(lot, req.kind, task)

    def _route(self) -> None:
        if self.headers.get("Host") != self.server.origin.removeprefix("http://"):
            raise StudioError(
                "host", "Open Studio at the 127.0.0.1 address the launcher opened.", status=403
            )
        path = urlsplit(self.path).path
        method = self.command
        projects = self.server.projects
        if path == "/" and method == "GET":
            self._file(self.server.dist / "studio.html")
            return
        if method == "GET" and re.fullmatch(r"/assets/[A-Za-z0-9._-]+", path):
            self._file(self.server.dist / path.lstrip("/"))
            return
        if path.startswith("/yard-assets/"):
            if method != "GET":
                raise KeyError(path)
            self._file(self._yard_asset(path))
            return
        self._authorized()
        if path == "/api/v1/projects":
            if method == "GET":
                self._json(projects.list())
                return
            if method == "POST":
                new = projects.create(self._body(CreateProject))
                self._json(projects.describe(new), HTTPStatus.CREATED)
                return
        match = re.fullmatch(rf"/api/v1/projects/({UUID_PATH})(/.*)?", path)
        if match:
            lot = projects.get(match[1])
            trusted(lot)
            self._project(lot, match[2] or "")
            return
        match = re.fullmatch(rf"/api/v1/jobs/({UUID_PATH})(/cancel)?", path)
        if match:
            job = self.server.jobs.all[match[1]]
            if method == "GET" and not match[2]:
                self._json(job.read())
                return
            if method == "POST" and match[2]:
                job.cancel()
                self._json(job.read(), HTTPStatus.ACCEPTED)
                return
        raise KeyError(path)

    def _handle(self) -> None:
        try:
            self._route()
        except (BrokenPipeError, ConnectionResetError):
            return
        except StudioError as err:
            self._json(
                {**err.extra, "code": err.code, "message": str(err), "retryable": err.retryable},
                err.status,
            )
        except KeyError:
            self._json(
                {"code": "missing", "message": "This project or artifact is unavailable."}, 404
            )
        except ValidationError as err:
            issues = [
                {"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
                for item in err.errors(include_input=False)
            ]
            self._json(
                {"code": "invalid", "message": "Check the indicated fields.", "issues": issues}, 422
            )
        except OptionsError as err:
            self._json({"code": "options", "message": str(err), "retryable": True}, 409)
        except BlockingIOError:
            self._json(
                {
                    "code": "busy",
                    "message": "Another operation is writing this lot.",
                    "retryable": True,
                },
                409,
            )
        except (OSError, ValueError):
            self._json(
                {
                    "code": "local_error",
                    "message": "Studio could not read or write this local data.",
                },
                500,
            )

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle
    do_DELETE = _handle


def make_server(
    root: Path,
    port: int = 0,
    dist: Path = DIST,
    provider: Callable[[], llm.ChatProvider] = llm.AnthropicProvider,
    image_provider: Callable[[], ImageProvider] = make_real.default_provider,
) -> StudioServer:
    return StudioServer(root, port, dist, provider, image_provider)


def launch(root: Path, port: int, open_browser: bool) -> None:
    if not (DIST / "studio.html").is_file():
        raise StudioError(
            "setup", "Studio is missing its browser build. Run npm run build in viewer/."
        )
    try:
        server = make_server(root, port)
    except OSError as err:
        if err.errno != errno.EADDRINUSE:
            raise
        raise StudioError(
            "port_in_use",
            f"Port {port} is in use, probably by another Studio launcher. "
            "Close that window and open Studio again, or use --port.",
        ) from err
    with server:
        url = f"{server.origin}/#session={server.session}"
        if open_browser:
            webbrowser.open(url)
            print(f"Studio is running on {server.origin}. Close this launcher to stop it.")
        else:
            print(url, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
