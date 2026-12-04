"""Design ops: parse (and, from M1-03, validate and apply) the hand-edit op log (ADR 0029)."""

import copy
import json
from typing import Any

from pydantic import ValidationError

from slopepack import objects as _objects
from slopepack import paint as _paint
from slopepack import stamps as _stamps
from slopepack.design_ops_models import DesignOp


class OpInvalid(ValueError):
    """The value is not a design op under schema/design_ops.schema.json."""


def _has_null(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, dict):
        return any(_has_null(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_null(v) for v in value)
    return False


def parse_op(raw: Any) -> dict:
    """The op as plain JSON data, or OpInvalid. The same accept/reject as the TypeScript
    validator: no coercion (a string is not a number), no NaN or infinity, no null (the schema
    has no null; leave an optional field out). The raw JSON is what the log keeps, not a model
    dump, so numbers and key order are not rewritten."""
    if _has_null(raw):
        raise OpInvalid("null is not allowed; leave an optional field out")
    try:
        text = json.dumps(raw, allow_nan=False)
        DesignOp.model_validate_json(text)
    except (ValidationError, ValueError, TypeError) as err:
        raise OpInvalid(str(err)) from err
    return json.loads(text)


# ---------------------------------------------------------------------------------------------
# validate and apply (M1-03). The same semantics as viewer/src/yard/doc/apply.ts; the parity
# fixtures in tests/fixtures/yard/ops run through both. Documents are plain JSON data (a Draft
# v3 as a dict) so the two languages build the same bytes. Python also runs Draft.model_validate
# on the result, which checks more than TypeScript does; parity fixtures hold only ops both accept.
# ---------------------------------------------------------------------------------------------

CODES = (
    "unknown_id",
    "removed_id",
    "id_reused",
    "no_option",
    "not_a_param",
    "missing_geometry",
    "ungrounded_number",
    "not_supported",
    "not_implemented",
    "bed_in_use",
    "invalid",
)
OBJECT_KINDS = tuple(_objects.KINDS)
_LISTS = ("features", "objects", "stamps", "brushes", "plants")
SIZE_PARAMS = ("length_m", "width_m", "diameter_m")


class OpRefused(Exception):
    """An op that cannot be applied. `code` is one of CODES; the document is left unchanged."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code: str, message: str) -> OpRefused:
    return OpRefused(code, message)


def _grounding_problems(op: dict) -> bool:
    """A chat number must come with the user's own words (ADR 0025). `user` is a hand edit."""
    leaves = op["ops"] if op["op"] == "batch" else [op]
    for leaf in leaves:
        if leaf["origin"] != "chat":
            continue
        for value in leaf.get("values", {}).values():
            if value["src"] == "user" or (value["src"] == "text" and "text" not in value):
                return True
    return False


def validate(op: Any) -> dict:
    """The op as JSON data when it is a valid design op, else OpRefused."""
    try:
        data = parse_op(op)
    except OpInvalid as err:
        raise _refuse("invalid", str(err)) from err
    if data["op"] == "batch" and any(leaf["origin"] != data["origin"] for leaf in data["ops"]):
        raise _refuse("invalid", "Every op in a batch has the batch's origin.")
    if _grounding_problems(data):
        raise _refuse(
            "ungrounded_number", "A chat number needs the user's own words (src `text` and `text`)."
        )
    return data


def _method(op: dict) -> str:
    return op.get("note") or f"design op ({op['origin']})"


def _provenance(op: dict) -> dict:
    return {
        "source": "studio",
        "method": _method(op),
        "acquired": op["at"],
        "status": "designed",
        "sigma_v_m": None,
    }


def _param(value: dict) -> dict:
    return {"value": value["v"], "source": "default" if value["src"] == "default" else "user-set"}


def _live_ids(doc: dict) -> set[str]:
    return {item["id"] for name in _LISTS for item in doc[name]}


def _find(doc: dict, ident: str) -> tuple[str, dict]:
    if ident in doc["tombstones"]:
        raise _refuse("removed_id", "That item was removed.")
    for name in _LISTS:
        for item in doc[name]:
            if item["id"] == ident:
                if name == "features":
                    raise _refuse(
                        "not_supported", "Ops do not change terrace, wall or keep features."
                    )
                return name, item
    raise _refuse("unknown_id", "That item is not in this design.")


def _check_geometry_bounds(geometry: dict) -> None:
    """The same bounds as design._coordinates_are_projected: EPSG:2955 metres."""
    coordinates = geometry["coordinates"]
    points = (
        [coordinates]
        if geometry["type"] == "Point"
        else coordinates
        if geometry["type"] == "LineString"
        else [p for ring in coordinates for p in ring]
    )
    for east, north in points:
        if not (100_000 <= east <= 1_000_000 and 0 <= north <= 10_000_000):
            raise _refuse("invalid", "Use projected EPSG:2955 metre coordinates.")


def _require_option(doc: dict, slot: str) -> None:
    if slot not in doc["options"]:
        raise _refuse("no_option", f"Option {slot} does not exist.")


def _geometry_fits(target: str, kind: str, geometry: dict) -> bool:
    if target == "plant":
        return geometry["type"] == "Point"
    if target == "stamp":
        line = kind in _stamps.LINE_KINDS
        return geometry["type"] == ("LineString" if line else "Polygon")
    if target == "brush":
        return geometry["type"] == "LineString"
    return geometry["type"] == ("LineString" if kind == _objects.FENCE else "Polygon")


def _kind_params(kind: str) -> dict[str, Any]:
    return _objects.default_params(kind)


def _check_value_type(kind: str, name: str, value: Any, like: Any) -> None:
    if isinstance(like, bool):
        ok = isinstance(value, bool)
    elif isinstance(like, str):
        ok = isinstance(value, str) and bool(value.strip())
    else:
        ok = (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and 0 < value <= _objects.OBJECT_MAX_VALUE_M
        )
    if not ok:
        raise _refuse("invalid", f"{kind} param `{name}` has the wrong type or range.")


def _check_param(kind: str, name: str, value: Any, strict: bool = True) -> None:
    if message := _stamps.value_problem(kind, name, value, strict):
        raise _refuse("invalid", message)


def _problems(problems: list[str]) -> None:
    if problems:
        raise _refuse("invalid", problems[0])


def _add_stamp(doc: dict, op: dict) -> None:
    kind, values, geometry = op["kind"], op["values"], op["geometry_projected"]
    if kind == _stamps.TERRACE:
        for name in values:
            if name not in _stamps.PARAMS[_stamps.TERRACE]:
                raise _refuse("not_a_param", f"`{name}` is not a terrace param.")
        if "level_m" not in values:
            raise _refuse("invalid", "A terrace stamp needs `level_m`.")
        for name, value in values.items():
            _check_param(_stamps.TERRACE, name, value["v"])
        _problems(_stamps.outline_problems(geometry))
        params = _stamps.default_terrace_params(_stamps.edge_count(geometry["coordinates"][0]))
        params.update({name: _param(value) for name, value in values.items()})
        _problems(_stamps.terrace_problems(params, geometry))
    else:
        table = _stamps.PARAMS[kind]
        for name in values:
            if name not in table:
                raise _refuse("not_a_param", f"`{name}` is not a {kind} param.")
        for name in table:
            if name not in values:
                raise _refuse("invalid", f"{kind} param `{name}` is missing.")
            _check_param(kind, name, values[name]["v"])
        _problems(_stamps.line_problems(geometry))
        params = {name: _param(values[name]) for name in table}
    doc["stamps"].append(
        {
            "id": op["id"],
            "kind": kind,
            "option": op["option"],
            "geometry_projected": geometry,
            "params": params,
            "status": "designed",
            "provenance": _provenance(op),
        }
    )
    _check_stamp_caps(doc)


def _check_stamp_caps(doc: dict) -> None:
    if len(doc["stamps"]) > _stamps.MAX_STAMPS:
        raise _refuse("invalid", f"A design has at most {_stamps.MAX_STAMPS} stamps.")


def _check_brush_caps(doc: dict) -> None:
    points = sum(len(b["geometry_projected"]["coordinates"]) for b in doc["brushes"])
    if len(doc["brushes"]) > _stamps.MAX_BRUSHES or points > _stamps.MAX_BRUSH_POINTS_TOTAL:
        raise _refuse(
            "invalid",
            f"A design has at most {_stamps.MAX_BRUSHES} brush strokes and "
            f"{_stamps.MAX_BRUSH_POINTS_TOTAL} brush points in all.",
        )


def _add_brush(doc: dict, op: dict) -> None:
    values = op["values"]
    table = _stamps.PARAMS[_stamps.BRUSH]
    for name in values:
        if name not in table:
            raise _refuse("not_a_param", f"`{name}` is not a brush param.")
    if values.get("mode", {}).get("v") == "smooth":
        raise _refuse("not_implemented", "The smooth brush is not built yet.")
    for name in table:
        if name not in values:
            raise _refuse("invalid", f"Brush param `{name}` is missing.")
        _check_param(_stamps.BRUSH, name, values[name]["v"])
    doc["brushes"].append(
        {
            "id": op["id"],
            "kind": _stamps.BRUSH,
            "option": op["option"],
            "geometry_projected": op["geometry_projected"],
            "params": {name: _param(values[name]) for name in table},
            "status": "designed",
            "provenance": _provenance(op),
        }
    )
    _check_brush_caps(doc)


def _add(doc: dict, op: dict) -> None:
    target, ident, kind = op["target"], op["id"], op["kind"]
    _require_option(doc, op["option"])
    if ident in doc["tombstones"] or ident in _live_ids(doc):
        raise _refuse("id_reused", "That id is already used or was removed.")
    if target == "stamp" and kind not in (_stamps.TERRACE, *_stamps.LINE_KINDS):
        raise _refuse("not_supported", f"A {kind} stamp is not supported yet.")
    if target == "brush" and kind != _stamps.BRUSH:
        raise _refuse("not_supported", f"`{kind}` is not a brush kind.")
    if target == "object" and kind not in OBJECT_KINDS:
        raise _refuse("not_supported", f"`{kind}` is not an object kind.")
    if not _geometry_fits(target, kind, op["geometry_projected"]):
        raise _refuse("missing_geometry", f"A {target} needs a geometry of the right type.")
    _check_geometry_bounds(op["geometry_projected"])
    values = op["values"]
    if target == "object":
        defaults = _kind_params(kind)
        for name in values:
            if name not in defaults:
                raise _refuse("not_a_param", f"`{name}` is not a {kind} param.")
        for name, like in defaults.items():
            if name not in values:
                raise _refuse("invalid", f"{kind} param `{name}` is missing.")
            _check_value_type(kind, name, values[name]["v"], like["value"])
        doc["objects"].append(
            {
                "id": ident,
                "kind": kind,
                "option": op["option"],
                "heading_deg": op.get("heading_deg", 0),
                "geometry_projected": op["geometry_projected"],
                "params": {name: _param(values[name]) for name in defaults},
                "status": "designed",
                "provenance": _provenance(op),
            }
        )
    elif target == "stamp":
        _add_stamp(doc, op)
    elif target == "brush":
        _add_brush(doc, op)
    else:
        if values:
            raise _refuse("not_a_param", "A plant has no params yet.")
        bed = op.get("bed_id")
        if bed is not None and not any(
            o["id"] == bed and o["kind"] == "planting" and o["option"] == op["option"]
            for o in doc["objects"]
        ):
            raise _refuse("invalid", "A plant's bed must be a planting bed in the same option.")
        doc["plants"].append(
            {
                "id": ident,
                "option": op["option"],
                "species": kind,
                "geometry_projected": op["geometry_projected"],
                "bed_id": bed,
                "params": {},
                "status": "designed",
                "provenance": _provenance(op),
            }
        )


def _update(doc: dict, op: dict) -> None:
    name, item = _find(doc, op["id"])
    values = op.get("values", {})
    if not any(key in op for key in ("option", "geometry_projected", "heading_deg", "bed_id")) and (
        not values
    ):
        raise _refuse("invalid", "An update must change something.")
    if "option" in op:
        _require_option(doc, op["option"])
        in_bed = name == "plants" and item.get("bed_id") is not None
        has_plants = name == "objects" and any(p.get("bed_id") == item["id"] for p in doc["plants"])
        if op["option"] != item["option"] and (in_bed or has_plants):
            raise _refuse("invalid", "A bed and its plants stay in one option.")
        item["option"] = op["option"]
    if "geometry_projected" in op:
        if name == "stamps":
            kind = item["kind"]
        elif name == "plants":
            kind = "plant"
        else:
            kind = item.get("kind", "")
        target = {"stamps": "stamp", "plants": "plant", "objects": "object", "brushes": "brush"}[
            name
        ]
        if not _geometry_fits(target, kind, op["geometry_projected"]):
            raise _refuse("missing_geometry", "That geometry does not fit this item.")
        _check_geometry_bounds(op["geometry_projected"])
        item["geometry_projected"] = op["geometry_projected"]
        item["provenance"] = {
            **item["provenance"],
            "sigma_v_m": None,
        }  # a new place: no ground sigma
    if "heading_deg" in op:
        if name != "objects":
            raise _refuse("invalid", "Only an object has a heading.")
        item["heading_deg"] = op["heading_deg"]
    if "bed_id" in op:
        if name != "plants":
            raise _refuse("invalid", "Only a plant has a bed.")
        bed = op["bed_id"]
        if not any(
            o["id"] == bed and o["kind"] == "planting" and o["option"] == item["option"]
            for o in doc["objects"]
        ):
            raise _refuse("invalid", "A plant's bed must be a planting bed in the same option.")
        item["bed_id"] = bed
    sizes = [k for k in values if k.removeprefix("delta_") in SIZE_PARAMS]
    if name == "objects" and sizes and "geometry_projected" not in op:
        raise _refuse("invalid", "A new size needs the new footprint in the same op.")
    for key in list(values):
        base = key[len("delta_") :] if key.startswith("delta_") else key
        if base != key and base in values:
            raise _refuse("invalid", f"`{base}` and `{key}` in one update.")
        if base not in item["params"]:
            raise _refuse("not_a_param", f"`{base}` is not a param of this item.")
        old = item["params"][base]["value"]
        new = values[key]["v"]
        if key.startswith("delta_"):
            if isinstance(old, bool) or not isinstance(old, (int, float)):
                raise _refuse("invalid", f"`{base}` is not a number.")
            if isinstance(new, bool) or not isinstance(new, (int, float)):
                raise _refuse("invalid", f"`{key}` must be a number.")
            new = old + new
        if name == "objects":
            _check_value_type(item["kind"], base, new, old)
        elif name in ("stamps", "brushes"):
            if name == "brushes" and base == "mode" and new == "smooth":
                raise _refuse("not_implemented", "The smooth brush is not built yet.")
            _check_param(item["kind"], base, new, strict=True)
        elif isinstance(new, bool) or not isinstance(new, (int, float)):
            raise _refuse("invalid", f"`{base}` must be a number.")
        item["params"][base] = {
            "value": new,
            "source": "default" if values[key]["src"] == "default" and key == base else "user-set",
        }
    if name == "stamps":
        if item["kind"] == _stamps.TERRACE:
            strict = "geometry_projected" in op or "edges" in values  # an old long outline stays
            _problems(_stamps.terrace_problems(item["params"], item["geometry_projected"], strict))
        else:
            _problems(_stamps.line_problems(item["geometry_projected"]))
    elif name == "brushes":
        _check_brush_caps(doc)
    if "note" in op:  # the method text of a changed item is the op's note, as on creation
        item["provenance"] = {**item["provenance"], "method": op["note"], "acquired": op["at"]}


def _remove(doc: dict, op: dict) -> None:
    name, item = _find(doc, op["id"])
    if name == "objects" and any(p.get("bed_id") == item["id"] for p in doc["plants"]):
        raise _refuse("bed_in_use", "Remove the plants in this bed first.")
    doc[name] = [i for i in doc[name] if i["id"] != item["id"]]
    doc["tombstones"].append(item["id"])


def _set_option(doc: dict, op: dict) -> None:
    action, slot = op["action"], op["slot"]
    if action == "create":
        if slot in doc["options"] or not op.get("name", "").strip():
            raise _refuse("invalid", "Create needs a free slot and a name.")
        doc["options"][slot] = op["name"]
    elif action == "rename":
        _require_option(doc, slot)
        if not op.get("name", "").strip():
            raise _refuse("invalid", "Rename needs a name.")
        doc["options"][slot] = op["name"]
    elif action == "delete":
        _require_option(doc, slot)
        for name in _LISTS:
            gone = [i["id"] for i in doc[name] if i.get("option") == slot]
            doc[name] = [i for i in doc[name] if i.get("option") != slot]
            doc["tombstones"].extend(gone)
        del doc["options"][slot]
    else:  # copy
        source = op.get("from_slot")
        if source is None:
            raise _refuse("invalid", "Copy needs `from_slot`.")
        _require_option(doc, source)
        if slot in doc["options"]:
            raise _refuse("invalid", f"Option {slot} already exists.")
        id_map = op.get("id_map", {})
        originals = [(n, i) for n in _LISTS for i in doc[n] if i.get("option") == source]
        if set(id_map) != {i["id"] for _, i in originals}:
            raise _refuse("invalid", "`id_map` must name every copied item once.")
        taken = _live_ids(doc) | set(doc["tombstones"])
        fresh = list(id_map.values())
        if len(set(fresh)) != len(fresh) or taken & set(fresh):
            raise _refuse("id_reused", "A copied item needs a new, unused id.")
        doc["options"][slot] = op.get("name") or f"{doc['options'][source]} copy"[:256]
        for name, item in originals:
            clone = copy.deepcopy(item)
            clone["id"], clone["option"] = id_map[item["id"]], slot
            if name == "plants" and clone.get("bed_id") in id_map:
                clone["bed_id"] = id_map[clone["bed_id"]]
            doc[name].append(clone)
        _check_stamp_caps(doc)
        _check_brush_caps(doc)


def _apply_leaf(doc: dict, op: dict) -> None:
    kind = op["op"]
    if kind == "paint":
        if op["origin"] == "chat":
            raise _refuse(
                "ungrounded_number",
                "Chat cannot paint yet: a stroke's numbers have no grounding rule.",
            )
        stroke = op["stroke"]
        try:
            doc["paint"] = _paint.paint_stroke(
                doc["paint"],
                stroke["points"],
                stroke["radius_m"],
                stroke["paint_class"],
                stroke.get("mode", "brush"),
            )
        except _paint.PaintRefused as err:
            raise _refuse("invalid", str(err)) from err
        return
    {"add": _add, "update": _update, "remove": _remove, "set_option": _set_option}[kind](doc, op)


def apply(doc: dict, op: Any) -> dict:
    """The document after `op`, as a new dict; `doc` is not changed. A batch applies all of its
    ops or none. Raises OpRefused (see CODES)."""
    data = validate(op)
    work = copy.deepcopy(doc)
    for leaf in data["ops"] if data["op"] == "batch" else [data]:
        _apply_leaf(work, leaf)
    from slopepack.studio.design import Draft  # here: design imports much, this module little

    try:
        Draft.model_validate(work)
    except ValidationError as err:
        raise _refuse(
            "invalid", str(err).splitlines()[1] if len(str(err).splitlines()) > 1 else str(err)
        ) from err
    return work
