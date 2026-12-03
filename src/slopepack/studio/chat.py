"""Chat edits for a design option (ADR 0025, homeowner P4).

The homeowner's text goes to the provider, which may answer only with typed operations
(`slopepack.editops`). Every number in them is grounded against the homeowner's own words or an
engine fact (`slopepack.grounding`) or the whole message is refused. An accepted message is
applied through the same transaction as a hand edit, so the checks run. Every sentence of the
reply is built here from the engine's values: the model's text is never shown.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from slopepack import design_ops, grounding, object_edits
from slopepack import objects as design_objects
from slopepack.editops import (
    AddObject,
    AskRule,
    Clarify,
    ModelReply,
    MoveObject,
    Refusal,
    RemoveObject,
    ResizeObject,
    RuleAnswer,
)
from slopepack.grounding import GroundingError
from slopepack.project import LotPaths
from slopepack.rules_model import load_rules
from slopepack.sources import llm
from slopepack.studio import design, oplog
from slopepack.studio.core import Job, StudioError, studio_dir, trusted, write_json
from slopepack.studio.design import Draft, Slot, imported_options, read_draft, rules_file
from slopepack.studio.engine import require_revision, state
from slopepack.studio.objects import edit_objects

PROMPT_VERSION = 1
LOG_KEEP = 50
LABEL = {
    "deck": "Deck",
    "pergola": "Pergola",
    "fire_pit": "Fire pit",
    "planting": "Planting",
    "fence": "Fence",
    "planter": "Planter",
    "bench": "Bench",
    "shed_pad": "Shed pad",
    "play_area": "Play area",
}
SENT = [
    "Your message, as you typed it.",
    "The kinds of object and the sizes that can be changed.",
    "Your lot's width and depth and your house's width and depth, each rounded to 0.1 m.",
    "The names of the objects in the option you are editing (for example deck-1), and which "
    "option slots are free.",
]
NOT_SENT = [
    "Your address, parcel number or project name.",
    "Coordinates, terrain, scans or photos.",
    "Other lots, other options or earlier messages.",
]
SYSTEM_PROMPT = (
    "You turn a homeowner's message about their yard into edit operations by calling the "
    "edit_ops tool. Call it exactly once. Rules: copy every number exactly as the homeowner "
    "wrote it, with their own unit (feet stay feet). Never convert units, add, round or work "
    "out a number. For a relative change (wider, shorter) put the change in `by`, negative for "
    "smaller; do not compute the new size. Use source 'fact' only for the house or lot size "
    "given in the facts. If the homeowner gives no size, leave sizes out: the engine uses its "
    "defaults. If they ask what a rule is (setback, rail height, clearance, maximum height), "
    "use ask_rule. If the message is not an edit you can express, use clarify. Refer to "
    "existing objects only by the refs listed."
)
NO_OPTION = "Choose or add an option first: objects belong to an option."
CLARIFY_TEXT = {
    "no_object_named": "Which object do you mean? Name it, for example Deck 1.",
    "ambiguous_object": "More than one object fits. Which one do you mean?",
    "not_an_edit": "I can add, move, resize or remove objects. I could not read that as one.",
    "unsupported_change": "I cannot make that change from text yet.",
}


@dataclass
class Facts:
    sent: dict[str, float | None]  # rounded to 0.1 m: what the provider sees
    engine: dict[str, float | None]  # unrounded: what the engine uses
    free_slots: list[str]
    refs: dict[str, str]  # ref (deck-1) -> object id


def object_refs(draft: Draft, slot: str) -> dict[str, str]:
    """deck-1, fire_pit-2, ...: the object's position in its option, as the panel numbers it."""
    mine = [o for o in draft.objects if o.option == slot]
    return {f"{o.kind}-{i + 1}": o.id for i, o in enumerate(mine)}


def _sides(geometry) -> tuple[float, float]:
    ring = list(geometry.minimum_rotated_rectangle.exterior.coords)
    a = ((ring[1][0] - ring[0][0]) ** 2 + (ring[1][1] - ring[0][1]) ** 2) ** 0.5
    b = ((ring[2][0] - ring[1][0]) ** 2 + (ring[2][1] - ring[1][1]) ** 2) ** 0.5
    return min(a, b), max(a, b)


def engine_facts(site: dict, draft: Draft, slot: str) -> Facts:
    engine: dict[str, float | None] = dict.fromkeys(
        ("lot_width_m", "lot_depth_m", "house_width_m", "house_depth_m")
    )
    engine["lot_width_m"], engine["lot_depth_m"] = _sides(shape(site["parcel"]["geometry"]))
    if site["footprints"]:
        biggest = max((shape(f["geometry"]) for f in site["footprints"]), key=lambda g: g.area)
        engine["house_width_m"], engine["house_depth_m"] = _sides(biggest)
    sent = {k: None if v is None else round(v, 1) for k, v in engine.items()}
    free = [s for s in ("A", "B", "C") if s not in draft.options]
    return Facts(sent, engine, free, object_refs(draft, slot))


def build_payload(message: str, facts: Facts, slot: str) -> dict:
    """The exact request body sent to the provider. Nothing else leaves the machine."""
    content = {
        "message": message,
        "kinds": {
            k: list(v) for k, v in object_edits.RESIZABLE.items() if k in design_objects.CHAT_KINDS
        },
        "facts": facts.sent | {"free_option_slots": facts.free_slots},
        "active_option": slot,
        "objects": [{"ref": ref, "kind": ref.rsplit("-", 1)[0]} for ref in facts.refs],
    }
    return {
        "model": llm.MODEL,
        "max_tokens": llm.MAX_TOKENS,
        "system": SYSTEM_PROMPT,
        "tools": [
            {
                "name": llm.TOOL_NAME,
                "description": "Return the edit operations for the homeowner's message.",
                "input_schema": ModelReply.model_json_schema(),
            }
        ],
        "tool_choice": {"type": "tool", "name": llm.TOOL_NAME},
        "messages": [{"role": "user", "content": json.dumps(content, ensure_ascii=False)}],
    }


# --- resolving ----------------------------------------------------------------------------


@dataclass
class Sized:
    param: str
    metres: Fraction  # a size, or a change with its sign
    note: str
    text: str
    converted: bool
    source: str = "text"  # `fact`: an engine fact the model named, not the user's words


@dataclass
class Resolved:
    op: AddObject | MoveObject | ResizeObject | RemoveObject
    sizes: list[Sized]
    distance: Fraction | None = None


def _ground(amount, mentions: list, facts: Facts, message: str) -> grounding.Grounded:
    if amount.source == "fact":
        return grounding.ground_fact(amount.value, amount.fact, facts.sent, facts.engine, message)
    return grounding.ground_text(amount.value, amount.unit, mentions)


def _sized(
    param: str, amount, mentions: list, facts: Facts, message: str, *, signed: bool
) -> Sized:
    g = _ground(amount, mentions, facts, message)
    metres = -g.metres if signed and amount.value < 0 else g.metres
    return Sized(param, metres, g.note, g.text, g.converted, g.source)


def resolve(
    reply: ModelReply, message: str, facts: Facts
) -> tuple[list[Resolved], list[AskRule], list[Refusal]]:
    mentions = grounding.parse_mentions(message)
    facts = replace(facts)  # a ref removed earlier in this message stops being usable
    resolved: list[Resolved] = []
    asks: list[AskRule] = []
    refusals: list[Refusal] = []
    for i, op in enumerate(reply.ops):
        try:
            if isinstance(op, AskRule):
                asks.append(op)
            elif isinstance(op, Clarify):
                refusals.append(Refusal(op_index=i, code="clarify", message=CLARIFY_TEXT[op.why]))
            else:
                item = _resolve_op(op, mentions, facts, message)
                resolved.append(item)
                if isinstance(op, RemoveObject):
                    facts.refs = {k: v for k, v in facts.refs.items() if k != op.ref}
        except GroundingError as err:
            refusals.append(
                Refusal(op_index=i, code=err.code, message=err.message, quote=err.quote)  # type: ignore[arg-type]
            )
        except object_edits.EditRefused as err:
            refusals.append(Refusal(op_index=i, code=err.code, message=err.message))  # type: ignore[arg-type]
    return resolved, asks, refusals


def _need_ref(ref: str, facts: Facts) -> None:
    if ref not in facts.refs:
        raise object_edits.EditRefused("unknown_object", f"There is no {ref} in this option.")


def _resolve_op(op, mentions: list, facts: Facts, message: str) -> Resolved:
    if isinstance(op, AddObject):
        if op.kind == design_objects.FENCE:
            raise object_edits.EditRefused(
                "not_supported", "To place a fence, drag it along the yard in Place."
            )
        if op.ref:
            _need_ref(op.ref, facts)
        sizes = [_sized(s.param, s.to, mentions, facts, message, signed=False) for s in op.sizes]
        for s in sizes:
            if s.param not in object_edits.RESIZABLE[op.kind]:
                raise object_edits.EditRefused("not_a_param", f"A {op.kind} has no `{s.param}`.")
        return Resolved(op, sizes)
    _need_ref(op.ref, facts)
    if isinstance(op, MoveObject):
        if op.near_ref:
            _need_ref(op.near_ref, facts)
        dist = None
        if op.distance is not None:
            dist = _sized("distance", op.distance, mentions, facts, message, signed=False)
        return Resolved(op, [] if dist is None else [dist], None if dist is None else dist.metres)
    if isinstance(op, ResizeObject):
        c = op.change
        amount = c.to if c.to is not None else c.by
        return Resolved(
            op, [_sized(c.param, amount, mentions, facts, message, signed=c.by is not None)]
        )
    return Resolved(op, [])


# --- rules --------------------------------------------------------------------------------


def answer_rule(topic: str, flat: dict) -> RuleAnswer:
    rule = flat.get(topic)
    if rule is None or topic == "other":
        return RuleAnswer(rule=topic, status="unknown", text="I do not have that rule.")
    if rule.status == "confirmed":
        return RuleAnswer(
            rule=topic,
            status="confirmed",
            text=(
                f"{topic} is {rule.value:g} m, confirmed on {rule.confirmed_on} by "
                f"{rule.confirmed_by} ({rule.citation})."
            ),
        )
    if rule.status == "default":
        return RuleAnswer(
            rule=topic,
            status="default",
            text=f"{topic} is {rule.value:g} m by default. That is not a City rule.",
        )
    return RuleAnswer(
        rule=topic,
        status="unknown",
        text=(
            f"I do not have that rule. {topic} is a placeholder, not a City rule, so its check "
            "stays unknown until you confirm it with a citation, a date and a reviewer."
        ),
    )


# --- applying -----------------------------------------------------------------------------


def _method(kind: str, sized: list[Sized]) -> str:
    base = (
        "Placed from a chat request. Footprint from named default dimensions"
        if not sized
        else "Placed from a chat request. Footprint from named default dimensions and these "
        "sizes from the homeowner's message or engine facts: "
        + "; ".join(f"{s.param} = {s.text} ({s.note})" for s in sized)
    )
    return f"{base}; nothing was measured."


def _resized_method(method: str, params: dict) -> str:
    """The method text rebuilt from the params now marked user-set, so it never grows."""
    base = method.split(" Sizes set in chat:")[0].replace(
        "no dimension was typed or measured", "except the sizes noted below, nothing was typed"
    )
    sizes = ", ".join(
        f"{n} = {float(p['value']):g} m" for n, p in params.items() if p["source"] == "user-set"
    )
    return f"{base} Sizes set in chat: {sizes}."


NOTE_MAX = 400  # the schema's Note limit


def _note(text: str) -> str:
    return text if len(text) <= NOTE_MAX else text[: NOTE_MAX - 1] + "\u2026"


def _json(geometry) -> dict:
    return json.loads(json.dumps(mapping(geometry)))


def _value(entry: dict, sized: dict[str, Sized]) -> dict:
    """One param as an op value: a default stays a default; a size the user (or an engine fact)
    gave carries the words it came from (ADR 0025)."""
    if entry["source"] == "default":
        return {"v": entry["value"], "src": "default"}
    given = sized[entry["name"]]
    return {
        "v": entry["value"],
        "src": "engine" if given.source == "fact" else "text",
        "text": given.text,
    }


def compile_resolved(
    draft: dict,
    resolved: list[Resolved],
    *,
    facts: Facts,
    slot: str,
    parcel,
    roofs,
    day: date,
    new_id: Callable[[], str],
    new_op_id: Callable[[], str],
    touched: list[dict],
) -> dict:
    """The resolved chat operations of one message as one design op: a `batch` with origin `chat`.
    `design_ops.apply` then makes the draft (spec 4.3). Raises EditRefused when the engine cannot
    make a change, as the hand path does. `touched` receives what the reply sentences describe."""
    objects: list[dict] = [dict(o) for o in draft["objects"]]
    live = {o["id"]: o for o in objects}
    refs = dict(facts.refs)
    at = day.isoformat()
    ops: list[dict] = []

    def leaf(op: str, **fields: Any) -> dict:
        made = {"op": op, "op_id": new_op_id(), "origin": "chat", "at": at, **fields}
        ops.append(made)
        return made

    for item in resolved:
        op = item.op
        by_param = {s.param: s for s in item.sizes}
        if isinstance(op, AddObject):
            params = design_objects.default_params(op.kind)
            geometry = design_objects.build_geometry(op.kind, 0.0, 0.0, 0.0, params)
            for s in item.sizes:
                geometry, params, _ = object_edits.resize(
                    op.kind, geometry, 0.0, params, s.param, to_m=s.metres
                )
            ref_geom = shape(live[refs[op.ref]]["geometry_projected"]) if op.ref else None
            x, y, heading = object_edits.anchor_point(
                op.near,
                kind=op.kind,
                params=params,
                parcel=parcel,
                roofs=roofs,
                ref_geometry=ref_geom,
            )
            geometry = design_objects.build_geometry(op.kind, x, y, heading, params)
            object_id = new_id()
            leaf(
                "add", target="object", id=object_id, kind=op.kind, option=slot,
                geometry_projected=_json(geometry), heading_deg=heading,
                values={n: _value({**p, "name": n}, by_param) for n, p in params.items()},
                note=_note(_method(op.kind, item.sizes)),
            )  # fmt: skip
            live[object_id] = {"id": object_id, "geometry_projected": _json(geometry)}
            touched.append({"id": object_id, "action": "add", "sizes": item.sizes})
            continue
        old = live[refs[op.ref]]
        geometry = shape(old["geometry_projected"])
        heading, params, method = old["heading_deg"], old["params"], old["provenance"]["method"]
        if isinstance(op, RemoveObject):
            leaf("remove", id=old["id"])
            live.pop(old["id"], None)
            touched.append({"id": old["id"], "action": "remove", "label": op.ref})
            continue
        change: dict = {}
        fields: dict[str, Any] = {}
        if isinstance(op, ResizeObject):
            s = item.sizes[0]
            kw = {"by_m": s.metres} if op.change.by is not None else {"to_m": s.metres}
            new_geometry, params, change = object_edits.resize(
                old["kind"], geometry, heading, params, s.param, **kw
            )
            method = _resized_method(method, params)
            change |= {"param": s.param, "sized": s, "relative": op.change.by is not None}
            if s.param in object_edits.FOOTPRINT_PARAMS[old["kind"]]:
                fields["geometry_projected"] = _json(new_geometry)
            fields["values"] = {s.param: _value({**params[s.param], "name": s.param}, by_param)}
            geometry = new_geometry
        else:
            new_heading = heading
            if op.direction is not None:
                geometry = object_edits.move_by(geometry, op.direction, item.distance, roofs)
            else:
                if old["kind"] == design_objects.FENCE:
                    raise object_edits.EditRefused(
                        "not_supported", "A fence moves by direction and distance only."
                    )
                ref_geom = (
                    shape(live[refs[op.near_ref]]["geometry_projected"]) if op.near_ref else None
                )
                x, y, new_heading = object_edits.anchor_point(
                    op.near, kind=old["kind"], params=params, parcel=parcel, roofs=roofs,
                    ref_geometry=ref_geom,
                )  # fmt: skip
                geometry = design_objects.rotate_geometry(geometry, heading, new_heading)
                geometry = design_objects.move_geometry(geometry, x, y)
            if old["kind"] == design_objects.FENCE:
                new_heading = design_objects.line_heading_deg(geometry)
            fields["geometry_projected"] = _json(geometry)
            if new_heading != heading:
                fields["heading_deg"] = new_heading
            heading = new_heading
        if old["kind"] == design_objects.FENCE:
            heading = design_objects.line_heading_deg(geometry)
        fields["note"] = _note(method)  # the change is made today; the method text goes with it
        leaf("update", id=old["id"], **fields)
        live[old["id"]] = {
            **old, "geometry_projected": _json(geometry), "heading_deg": heading,
            "params": params, "provenance": {**old["provenance"], "method": method},
        }  # fmt: skip
        touched.append({"id": old["id"], "action": "change", "label": op.ref, **change})
    return {
        "op": "batch", "op_id": new_op_id(), "origin": "chat", "at": at, "ops": ops,
    }  # fmt: skip


# --- reply text ---------------------------------------------------------------------------


def _label(kind: str, ref: str | None, index: int | None = None) -> str:
    n = ref.rsplit("-", 1)[1] if ref else index
    return f"{LABEL[kind]} {n}"


def _object_check(doc: dict | None, slot: str, object_id: str) -> dict | None:
    if not doc:
        return None
    for option in doc["options"]:
        if option["option"] == slot:
            return next((o for o in option["objects"] if o["id"] == object_id), None)
    return None


def _checks_sentence(entry: dict | None) -> str:
    if entry is None:
        return ""
    checks = entry["checks"]
    count = {s: sum(1 for c in checks if c["status"] == s) for s in ("pass", "fail", "unknown")}
    text = f" Checks: {count['pass']} pass, {count['fail']} fail, {count['unknown']} unknown."
    for c in checks:
        if c["status"] == "unknown" and c.get("rule_status") == "placeholder":
            text += (
                f" {c['name']} is unknown: I do not have that rule ({c['rule']} is a placeholder)."
            )
    return text


def _size_phrase(params: dict, kind: str) -> str:
    v = lambda n: float(params[n]["value"])  # noqa: E731
    user = [n for n, p in params.items() if p["source"] == "user-set"]
    if kind == "fire_pit":
        shape_text = f"{v('diameter_m'):.2f} m across"
    elif kind == "fence":
        shape_text = f"{v('height_m'):.2f} m high"
    else:
        shape_text = f"{v('length_m'):.2f} m by {v('width_m'):.2f} m"
    return f"{shape_text} ({'sizes you set: ' + ', '.join(user) if user else 'default sizes'})"


def reply_text(
    touched: list[dict], draft: Draft, slot: str, doc: dict | None, option_name: str
) -> str:
    by_id = {o.id: o for o in draft.objects}
    ordered = [o.id for o in draft.objects if o.option == slot]
    parts: list[str] = []
    for t in touched:
        o = by_id.get(t["id"])
        if t["action"] == "remove":
            kind, n = t["label"].rsplit("-", 1)
            parts.append(f"I removed {LABEL[kind]} {n}.")
            continue
        label = _label(o.kind, None, ordered.index(o.id) + 1)
        entry = _object_check(doc, slot, o.id)
        if t["action"] == "add":
            parts.append(
                f"I added {label} to {option_name}: {_size_phrase(o.params, o.kind)}."
                + _checks_sentence(entry)
            )
        else:
            ch = t.get("sized")
            if ch is not None:
                conv = f" ({ch.text} at {ch.note})" if ch.converted else ""
                if t["relative"]:
                    delta = float(ch.metres)
                    what = (
                        f"{t['param']} {t['old']:.2f} m {'+' if delta >= 0 else '-'} "
                        f"{abs(delta):.2f} m = {t['new']:.2f} m"
                    )
                else:
                    what = f"{t['param']} to {t['new']:.2f} m"
                parts.append(f"I changed {label}: {what}{conv}." + _checks_sentence(entry))
            else:
                parts.append(f"I moved {label}." + _checks_sentence(entry))
    return " ".join(parts)


# --- running ------------------------------------------------------------------------------


def _refused(refusals: list[Refusal]) -> str:
    return "I did not change anything. " + "; ".join(r.message.rstrip(".") for r in refusals) + "."


def _log(lot: LotPaths, entry: dict) -> None:
    path = studio_dir(lot) / "chat.json"
    try:
        old = json.loads(path.read_text())["log"]
    except (OSError, ValueError, KeyError):
        old = []
    write_json(path, {"log": [*old, entry][-LOG_KEEP:]})


def chat_status(lot: LotPaths) -> dict:
    path = studio_dir(lot) / "chat.json"
    try:
        log = json.loads(path.read_text())["log"][-20:]
    except (OSError, ValueError, KeyError):
        log = []
    available = llm.key_available()
    return {
        "available": available,
        "reason": None if available else f"Chat is off: set {llm.KEY_VARIABLE}.",
        "model": llm.MODEL,
        "sends": SENT,
        "not_sent": NOT_SENT,
        "log": log,
    }


def run_chat(
    lot: LotPaths,
    job: Job,
    expected: int,
    *,
    message: str,
    option: Slot,
    acknowledged: bool,
    provider: Callable[[], llm.ChatProvider],
    today: date | None = None,
    new_id: Callable[[], str] = lambda: uuid4().hex,
    new_op_id: Callable[[], str] = lambda: uuid4().hex,
    propose: bool = False,
) -> dict:
    if not acknowledged:
        raise StudioError(
            "chat_consent", "Say that you agree to send your message before using chat."
        )
    trusted(lot)
    current = require_revision(lot, expected)
    raw = (
        current["draft"] if "draft" in current else imported_options(lot)[0].model_dump(mode="json")
    )
    draft = read_draft(raw)
    if option not in draft.options:
        raise StudioError("no_option", NO_OPTION)
    site = json.loads((lot.work / "site.json").read_text())
    facts = engine_facts(site, draft, option)
    payload = build_payload(message, facts, option)
    try:
        raw_reply = job.step("Read your request", lambda: provider().edit_ops(payload))
    except llm.ProviderUnavailable as err:
        raise StudioError("chat_unavailable", str(err)) from None
    except llm.ProviderError as err:
        raise StudioError("chat_provider", str(err), retryable=True) from None
    day = today or date.today()
    at = day.isoformat()

    def finish(outcome: str, text: str, **extra: Any) -> dict:
        reply = {
            "outcome": outcome,
            "text": text,
            "revision": extra.pop("revision", expected),
            "check_revision": extra.pop("check_revision", None),
            "option": option,
            "refusals": [r.model_dump() for r in extra.pop("refusals", [])],
            "rules": [r.model_dump() for r in extra.pop("rules", [])],
            "objects": extra.pop("objects", []),
        }
        if "batch" in extra:  # a proposal: the batch the client may post, nothing is published
            reply["batch"] = extra.pop("batch")
        _log(
            lot, {"at": at, "message": message, **{k: v for k, v in reply.items() if k != "batch"}}
        )
        return reply

    try:
        parsed = ModelReply.model_validate(raw_reply)
    except ValidationError:
        bad = [Refusal(code="invalid_reply", message="I could not read that as a change I support")]
        return finish("refused", _refused(bad), refusals=bad)
    resolved, asks, refusals = resolve(parsed, message, facts)
    if refusals:
        return finish("refused", _refused(refusals), refusals=refusals)
    flat = load_rules(rules_file(lot)).flat()
    answers = [answer_rule(a.topic, flat) for a in asks]
    answer_text = " ".join(a.text for a in answers)
    if not resolved:
        return finish("answered", answer_text, rules=answers)
    parcel = shape(site["parcel"]["geometry"])
    roofs = (
        unary_union([shape(f["geometry"]) for f in site["footprints"]])
        if site["footprints"]
        else None
    )
    touched: list[dict] = []
    batch: list[dict] = []
    if propose:
        try:
            proposal = compile_resolved(
                draft.model_dump(mode="json"), resolved, facts=facts, slot=option, parcel=parcel,
                roofs=roofs, day=day, new_id=new_id, new_op_id=new_op_id, touched=touched,
            )  # fmt: skip
            after = Draft.model_validate(design_ops.apply(draft.model_dump(mode="json"), proposal))
        except (object_edits.EditRefused, design_ops.OpRefused) as err:
            bad = [Refusal(code="engine_refused", message=str(err).rstrip("."))]
            return finish("refused", _refused(bad), refusals=bad)
        oplog.issue(lot, design_ops.validate(proposal), draft.model_dump(mode="json"))
        text = reply_text(touched, after, option, None, after.options[option])
        note = "Not checked yet: accept it, then run the checks."
        return finish(
            "proposed",
            " ".join(t for t in (text, answer_text, note) if t),
            rules=answers,
            objects=[t["id"] for t in touched],
            batch=proposal,
        )
    before = design.log_before(lot, current)

    def change(d: Draft, surface: object) -> Draft:
        touched.clear()
        batch.clear()
        try:
            op = compile_resolved(
                d.model_dump(mode="json"), resolved, facts=facts, slot=option, parcel=parcel,
                roofs=roofs, day=day, new_id=new_id, new_op_id=new_op_id, touched=touched,
            )  # fmt: skip
            batch.append(op)
            return Draft.model_validate(design_ops.apply(d.model_dump(mode="json"), op))
        except (object_edits.EditRefused, design_ops.OpRefused) as err:
            raise StudioError("engine_refused", str(err)) from None

    try:
        result = edit_objects(lot, job, expected, change, action="chat")
    except StudioError as err:
        if err.code in {"engine_refused", "geometry", "invalid", "no_object"}:
            bad = [Refusal(code="engine_refused", message=str(err).rstrip("."))]
            return finish("refused", _refused(bad), refusals=bad)
        raise
    design.append_chat_batch(lot, before, batch[0])
    after = read_draft(state(lot)["draft"])
    doc = design.checks(lot)["document"]
    text = reply_text(touched, after, option, doc, after.options[option])
    return finish(
        "applied",
        " ".join(t for t in (text, answer_text) if t),
        revision=expected + 1,
        check_revision=result.get("check_revision"),
        rules=answers,
        objects=[t["id"] for t in touched],
    )
