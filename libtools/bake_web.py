from __future__ import annotations

import json
import math
import re
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable

from libtools.registry import Entry


class BakeError(Exception):
    """A compiled entry cannot be represented as trustworthy web assets."""


_PART_ID_RE = re.compile(r"[^a-z0-9]+")
_DEFAULT_COLORS = (
    "#4f7cac",
    "#c17c3a",
    "#5b8c5a",
    "#9b6a9d",
    "#b6574e",
    "#4d8b8b",
)


def select_compiled_objects(doc: Any, compile_result: Any) -> list[Any]:
    """Prefer explicitly returned compiler objects, falling back to the document."""
    candidates = (
        list(getattr(doc, "Objects", ()))
        if compile_result is None
        else _as_object_list(compile_result)
    )
    visible: list[Any] = []
    seen: set[int] = set()
    for obj in candidates:
        if obj is None or id(obj) in seen:
            continue
        seen.add(id(obj))
        view = getattr(obj, "ViewObject", None)
        if view is not None and getattr(view, "Visibility", True) is False:
            continue
        if not hasattr(obj, "Shape"):
            continue
        visible.append(obj)
    return sorted(visible, key=_object_sort_key)


def bake_entry(
    entry: Entry,
    objects: Iterable[Any],
    output_dir: Path,
    asset_prefix: str,
    *,
    report: Any = None,
    deflection_mm: float = 0.5,
    vector_factory: Callable[[float, float, float], Any] | None = None,
) -> dict[str, Any]:
    """Write normalized mesh/BREP assets and return one catalog entry."""
    objects = list(objects)
    if not objects:
        raise BakeError(f"{entry.id}: compiler produced no visible shape objects")

    checked = [(_object_label(obj), _checked_shape(entry.id, obj)) for obj in objects]
    minimum = (
        min(shape.BoundBox.XMin for _, shape in checked),
        min(shape.BoundBox.YMin for _, shape in checked),
        min(shape.BoundBox.ZMin for _, shape in checked),
    )
    maximum = (
        max(shape.BoundBox.XMax for _, shape in checked),
        max(shape.BoundBox.YMax for _, shape in checked),
        max(shape.BoundBox.ZMax for _, shape in checked),
    )
    bounds = [_clean_number(maximum[i] - minimum[i]) for i in range(3)]
    if any(value <= 0 for value in bounds):
        raise BakeError(f"{entry.id}: compiled entry has a degenerate bounding box")

    prefix = validate_asset_prefix(asset_prefix)
    entry_assets = Path(output_dir).joinpath(*prefix.parts, entry.id)
    entry_assets.mkdir(parents=True, exist_ok=True)
    part_ids: dict[str, int] = {}
    parts: list[dict[str, Any]] = []

    for index, ((label, shape), obj) in enumerate(zip(checked, objects)):
        part_id = _unique_part_id(label, part_ids)
        mesh_rel = prefix / entry.id / f"{part_id}.mesh.json"
        brep_rel = prefix / entry.id / f"{part_id}.brp"
        vertices, triangles = _tessellate(shape, minimum, deflection_mm)
        if not vertices or not triangles:
            raise BakeError(f"{entry.id}/{label}: tessellation produced an empty mesh")
        _write_json(Path(output_dir).joinpath(*mesh_rel.parts), {
            "vertices": vertices,
            "triangles": triangles,
        })
        _write_normalized_brep(
            shape,
            Path(output_dir).joinpath(*brep_rel.parts),
            minimum,
            vector_factory,
        )
        parts.append({
            "id": part_id,
            "label": label,
            "mesh": mesh_rel.as_posix(),
            "brep": brep_rel.as_posix(),
            "color": _object_color(obj, index),
        })

    validation = {
        "geometry": "passed",
        "engineering": "unreviewed",
        "overlap": _report_check_status(report, "overlap"),
        "report": _report_status(report),
    }
    provenance = entry.meta.get("provenance")
    provenance = provenance if isinstance(provenance, dict) else {}
    return {
        "id": entry.id,
        "title": str(entry.meta.get("title") or entry.id),
        "family": str(entry.meta.get("family") or entry.meta.get("machine_family") or entry.layer),
        "variant": str(entry.meta.get("variant") or entry.meta.get("machine_variant") or ""),
        "description": str(entry.meta.get("description") or entry.meta.get("title") or ""),
        "source_url": str(
            entry.meta.get("source_url")
            or provenance.get("source_url")
            or provenance.get("source")
            or ""
        ),
        "source_revision": str(
            entry.meta.get("source_revision")
            or provenance.get("source_revision")
            or provenance.get("revision")
            or ""
        ),
        "provenance": dict(provenance),
        "license": str(entry.meta.get("license") or ""),
        "license_review": str(
            entry.meta.get("license_review") or provenance.get("license_review") or ""
        ),
        "geometry_mode": str(entry.meta.get("geometry_mode") or "unspecified"),
        "validation": validation,
        "bounds_mm": bounds,
        "parts": parts,
    }


def _as_object_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (str, bytes, dict)):
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    try:
        return list(value)
    except TypeError:
        return []


def _object_sort_key(obj: Any) -> tuple[str, str]:
    return (str(getattr(obj, "Name", "")), str(getattr(obj, "Label", "")))


def _object_label(obj: Any) -> str:
    return str(getattr(obj, "Label", None) or getattr(obj, "Name", None) or "part")


def _checked_shape(entry_id: str, obj: Any) -> Any:
    label = _object_label(obj)
    shape = getattr(obj, "Shape", None)
    if shape is None:
        raise BakeError(f"{entry_id}/{label}: null shape")
    is_null = getattr(shape, "isNull", None)
    if callable(is_null) and is_null():
        raise BakeError(f"{entry_id}/{label}: null shape")
    solids = getattr(shape, "Solids", None)
    if not solids:
        raise BakeError(f"{entry_id}/{label}: shape contains no solids")
    if not bool(shape.isValid()):
        raise BakeError(f"{entry_id}/{label}: invalid shape")
    if not bool(shape.isClosed()):
        raise BakeError(f"{entry_id}/{label}: open shape")
    if not math.isfinite(float(shape.Volume)) or float(shape.Volume) <= 0:
        raise BakeError(f"{entry_id}/{label}: shape has non-positive volume")
    bbox = shape.BoundBox
    coordinates = (bbox.XMin, bbox.YMin, bbox.ZMin, bbox.XMax, bbox.YMax, bbox.ZMax)
    if not all(math.isfinite(float(value)) for value in coordinates):
        raise BakeError(f"{entry_id}/{label}: non-finite bounding box")
    return shape


def _tessellate(shape: Any, minimum: tuple[float, float, float], deflection_mm: float):
    points, facets = shape.tessellate(deflection_mm)
    vertices: list[int | float] = []
    for point in points:
        coordinates = _point_coordinates(point)
        vertices.extend(_clean_number(coordinates[i] - minimum[i]) for i in range(3))
    triangles: list[int] = []
    for facet in facets:
        if len(facet) != 3:
            raise BakeError("tessellation returned a non-triangular facet")
        triangle = [int(index) for index in facet]
        if any(index < 0 or index >= len(points) for index in triangle):
            raise BakeError("tessellation returned an out-of-range vertex index")
        triangles.extend(triangle)
    return vertices, triangles


def _point_coordinates(point: Any) -> tuple[float, float, float]:
    if all(hasattr(point, axis) for axis in ("x", "y", "z")):
        return float(point.x), float(point.y), float(point.z)
    return float(point[0]), float(point[1]), float(point[2])


def _write_normalized_brep(shape, path, minimum, vector_factory) -> None:
    normalized = shape.copy()
    if vector_factory is None:
        import FreeCAD as App

        vector_factory = App.Vector
    normalized.translate(vector_factory(-minimum[0], -minimum[1], -minimum[2]))
    path.parent.mkdir(parents=True, exist_ok=True)
    result = normalized.exportBrep(str(path))
    if result is False or not path.is_file() or path.stat().st_size == 0:
        raise BakeError(f"failed to export BREP: {path}")


def _unique_part_id(label: str, counts: dict[str, int]) -> str:
    base = _PART_ID_RE.sub("-", label.lower()).strip("-") or "part"
    if not base[0].isalpha() or not base[0].isascii():
        base = f"part_{base}"
    counts[base] = counts.get(base, 0) + 1
    return base if counts[base] == 1 else f"{base}-{counts[base]}"


def _object_color(obj: Any, index: int) -> str:
    view = getattr(obj, "ViewObject", None)
    value = getattr(view, "ShapeColor", None) if view is not None else None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        channels = []
        for channel in value[:3]:
            numeric = float(channel)
            if numeric <= 1.0:
                numeric *= 255.0
            channels.append(max(0, min(255, int(round(numeric)))))
        return "#" + "".join(f"{channel:02x}" for channel in channels)
    return _DEFAULT_COLORS[index % len(_DEFAULT_COLORS)]


def _clean_number(value: float) -> int | float:
    numeric = round(float(value), 6)
    if not math.isfinite(numeric):
        raise BakeError("mesh contains a non-finite coordinate")
    if abs(numeric) < 0.0000005:
        return 0
    if numeric.is_integer():
        return int(numeric)
    return numeric


def validate_asset_prefix(value: str) -> PurePosixPath:
    prefix = PurePosixPath(value)
    if prefix.is_absolute() or not prefix.parts or any(part in ("", ".", "..") for part in prefix.parts):
        raise BakeError(f"invalid asset prefix: {value!r}")
    return prefix


def _report_status(report: Any) -> str:
    if report is None:
        return "not_checked"
    return "passed" if bool(getattr(report, "passed", False)) else "failed"


def _report_check_status(report: Any, name: str) -> str:
    if report is None:
        return "not_checked"
    for check in getattr(report, "checks", ()):
        if getattr(check, "name", None) == name:
            return "passed" if bool(getattr(check, "passed", False)) else "failed"
    return "not_checked"


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
