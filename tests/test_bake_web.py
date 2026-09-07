import json
from dataclasses import replace
from pathlib import Path

import pytest

from libtools.bake_web import BakeError, bake_entry, select_compiled_objects
from libtools.cli import main
from libtools.registry import discover


FIXTURE_ROOT = Path(__file__).parent / "fixtures"


class Box:
    def __init__(self, xmin, ymin, zmin, xmax, ymax, zmax):
        self.XMin, self.YMin, self.ZMin = xmin, ymin, zmin
        self.XMax, self.YMax, self.ZMax = xmax, ymax, zmax


class Shape:
    def __init__(self, minimum, maximum, *, valid=True, closed=True, solids=True):
        self.BoundBox = Box(*minimum, *maximum)
        self.Solids = [object()] if solids else []
        self.Volume = max(0, maximum[0] - minimum[0]) * max(0, maximum[1] - minimum[1]) * max(0, maximum[2] - minimum[2])
        self._valid = valid
        self._closed = closed
        x0, y0, z0 = minimum
        x1, y1, z1 = maximum
        self._points = [(x0, y0, z0), (x1, y0, z0), (x0, y1, z0), (x0, y0, z1)]
        self._facets = [(0, 1, 2), (0, 1, 3)]
        self.translation = (0, 0, 0)

    def isNull(self):
        return False

    def isValid(self):
        return self._valid

    def isClosed(self):
        return self._closed

    def tessellate(self, deflection):
        assert deflection == 0.5
        return self._points, self._facets

    def copy(self):
        copied = Shape(
            (self.BoundBox.XMin, self.BoundBox.YMin, self.BoundBox.ZMin),
            (self.BoundBox.XMax, self.BoundBox.YMax, self.BoundBox.ZMax),
        )
        return copied

    def translate(self, vector):
        self.translation = tuple(vector)

    def exportBrep(self, path):
        Path(path).write_text("translation=" + ",".join(str(v) for v in self.translation), encoding="utf-8")


class View:
    def __init__(self, visible=True, color=None):
        self.Visibility = visible
        if color is not None:
            self.ShapeColor = color


class Obj:
    def __init__(self, name, shape, *, visible=True, color=None):
        self.Name = name
        self.Label = name
        self.Shape = shape
        self.ViewObject = View(visible, color)


def fixture_entry():
    return next(entry for entry in discover(FIXTURE_ROOT) if entry.id == "good_entry")


def test_select_compiled_objects_prefers_returned_and_excludes_hidden():
    fallback = Obj("fallback", Shape((0, 0, 0), (1, 1, 1)))
    shown = Obj("shown", Shape((0, 0, 0), (1, 1, 1)))
    hidden = Obj("hidden", Shape((0, 0, 0), (1, 1, 1)), visible=False)
    doc = type("Doc", (), {"Objects": [fallback]})()

    assert select_compiled_objects(doc, [hidden, shown]) == [shown]
    assert select_compiled_objects(doc, None) == [fallback]
    explicitly_empty = select_compiled_objects(doc, [])
    assert explicitly_empty == []
    with pytest.raises(BakeError, match="no visible shape objects"):
        bake_entry(fixture_entry(), explicitly_empty, Path("unused"), "assets/gvcs")


def test_bake_entry_part_ids_match_catalog_schema_and_resolve_slug_collisions(tmp_path):
    labels = ["01 bracket", "__2 hose", "机", "A+B", "A B"]
    objects = [
        Obj(label, Shape((index * 2, 0, 0), (index * 2 + 1, 1, 1)))
        for index, label in enumerate(labels)
    ]

    result = bake_entry(
        fixture_entry(),
        objects,
        tmp_path,
        "assets/gvcs",
        vector_factory=lambda x, y, z: (x, y, z),
    )

    assert [part["id"] for part in result["parts"]] == [
        "part_01-bracket",
        "part_2-hose",
        "part",
        "a-b",
        "a-b-2",
    ]
    assert all(
        part["id"][0].isascii() and part["id"][0].isalpha()
        for part in result["parts"]
    )


def test_bake_entry_preserves_provenance_and_review_metadata(tmp_path):
    entry = fixture_entry()
    entry = replace(entry, meta={
        **entry.meta,
        "license": "CC-BY-SA-4.0",
        "geometry_mode": "source-derived",
        "provenance": {
            "source": "https://example.test/model",
            "source_revision": "sha256:abc123",
            "artifact_hash": "sha256:def456",
            "license_review": "pending",
        },
    })

    result = bake_entry(
        entry,
        [Obj("part", Shape((0, 0, 0), (1, 1, 1)))],
        tmp_path,
        "assets/gvcs",
        vector_factory=lambda x, y, z: (x, y, z),
    )

    assert result["source_url"] == "https://example.test/model"
    assert result["source_revision"] == "sha256:abc123"
    assert result["provenance"]["artifact_hash"] == "sha256:def456"
    assert result["license"] == "CC-BY-SA-4.0"
    assert result["license_review"] == "pending"
    assert result["geometry_mode"] == "source-derived"


def test_bake_entry_normalizes_common_origin_and_writes_deterministic_assets(tmp_path):
    entry = fixture_entry()
    second = Obj("Z Part", Shape((15, 25, 35), (17, 28, 39)), color=(1.0, 0.0, 0.5))
    first = Obj("A Part", Shape((10, 20, 30), (12, 22, 32)))

    result = bake_entry(
        entry,
        [first, second],
        tmp_path,
        "assets/gvcs",
        vector_factory=lambda x, y, z: (x, y, z),
    )

    assert result["bounds_mm"] == [7, 8, 9]
    assert result["validation"] == {
        "geometry": "passed",
        "engineering": "unreviewed",
        "overlap": "not_checked",
        "report": "not_checked",
    }
    assert [part["id"] for part in result["parts"]] == ["a-part", "z-part"]
    assert result["parts"][1]["color"] == "#ff0080"
    mesh = json.loads((tmp_path / "assets/gvcs/good_entry/a-part.mesh.json").read_text())
    assert mesh["vertices"][:6] == [0, 0, 0, 2, 0, 0]
    assert mesh["triangles"] == [0, 1, 2, 0, 1, 3]
    brep = (tmp_path / "assets/gvcs/good_entry/a-part.brp").read_text()
    assert brep == "translation=-10,-20,-30"


@pytest.mark.parametrize(
    "shape,detail",
    [
        (Shape((0, 0, 0), (1, 1, 1), solids=False), "contains no solids"),
        (Shape((0, 0, 0), (1, 1, 1), valid=False), "invalid shape"),
        (Shape((0, 0, 0), (1, 1, 1), closed=False), "open shape"),
    ],
)
def test_bake_entry_fails_closed_on_bad_geometry(tmp_path, shape, detail):
    with pytest.raises(BakeError, match=detail):
        bake_entry(
            fixture_entry(),
            [Obj("bad", shape)],
            tmp_path,
            "assets/gvcs",
            vector_factory=lambda x, y, z: (x, y, z),
        )


def test_cli_bake_web_writes_catalog_last_with_requested_prefix(monkeypatch, tmp_path):
    output = tmp_path / "web"

    def run_driver(entry, root, out_dir, reports_dir, **kwargs):
        asset_dir = kwargs["bake_out_dir"] / "models" / entry.id
        asset_dir.mkdir(parents=True)
        (asset_dir / "part.mesh.json").write_text("{}\n", encoding="utf-8")
        (asset_dir / "part.brp").write_text("brep", encoding="utf-8")
        kwargs["bake_fragment"].parent.mkdir(parents=True)
        kwargs["bake_fragment"].write_text(json.dumps({
            "id": entry.id,
            "title": entry.meta["title"],
            "family": entry.layer,
            "variant": "",
            "description": entry.meta["title"],
            "source_url": "",
            "source_revision": "",
            "validation": {"geometry": "passed", "engineering": "unreviewed"},
            "bounds_mm": [1, 2, 3],
            "parts": [{"id": "part", "label": "part", "mesh": f"models/{entry.id}/part.mesh.json", "brep": f"models/{entry.id}/part.brp", "color": "#000000"}],
        }), encoding="utf-8")
        return 0

    monkeypatch.setattr("libtools.cli._run_driver", run_driver)
    code = main(["bake-web", "--root", str(FIXTURE_ROOT), "--output", str(output), "--asset-prefix", "models", "good_entry"])

    assert code == 0
    catalog = json.loads((output / "catalog.json").read_text())
    assert catalog["version"] == 1
    assert catalog["units"] == "mm"
    assert [item["id"] for item in catalog["entries"]] == ["good_entry"]
    assert (output / "models/good_entry/part.brp").read_text() == "brep"


def test_cli_bake_web_failure_removes_stale_catalog_and_preserves_report(monkeypatch, tmp_path):
    output = tmp_path / "web"
    output.mkdir()
    (output / "catalog.json").write_text('{"stale":true}', encoding="utf-8")

    def run_driver(entry, root, out_dir, reports_dir, **kwargs):
        reports_dir.mkdir(parents=True)
        (reports_dir / f"{entry.id}.json").write_text(json.dumps({
            "checks": [{"name": "compiles", "passed": False, "detail": "null shape"}]
        }), encoding="utf-8")
        return 1

    monkeypatch.setattr("libtools.cli._run_driver", run_driver)
    code = main(["bake-web", "--root", str(FIXTURE_ROOT), "--output", str(output), "good_entry"])

    assert code == 1
    assert not (output / "catalog.json").exists()
    report = json.loads((output / "bake-report.json").read_text())
    assert report["entries"][0]["geometry"] == "failed"
    assert "null shape" in report["entries"][0]["detail"]
