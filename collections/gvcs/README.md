# GVCS machine library

Eight sourced entries for exploring Universal Axis, Power Cube and CEB Press
geometry. This is the canonical public GVCS machine collection in
`vcs-library`. It uses the existing OSE `libtools` entry contract while
remaining outside the housing library's default discovery root.

The source archive, extracted evidence and geometry checks are included. Most
entries retain **fixed source geometry**. `axis_idler_spacer` is a parametric
reconstruction whose default shape matches the original exactly. These are
engineering review demos, not approved fabrication packages.

| Entry | Kind | Source |
|---|---|---|
| `axis_idler_spacer` | Parametric part | Original sketch radii and pad length |
| `axis_carriage` | Fixed source part | Universal CNC Axis carriage |
| `axis_idler_side` | Fixed source part | Universal CNC Axis idler side |
| `axis_2007_carriage` | Fixed source components | Universal Axis v20.07 |
| `axis_2007_idler` | Fixed source part | Universal Axis v20.07 |
| `axis_2007_top_holder` | Fixed source part | Universal Axis v20.07 |
| `power_cube_1708` | Fixed source assembly | v17.08 master, 22 components / 23 solids |
| `ceb_drawer_guide` | Fixed source assembly | CEB Press 6 linked file, 70 components |

The Axis demo is a spaced parts layout. It does not invent rod lengths, mating
transforms, load limits or a completed functional axis. Power Cube and CEB keep
the source assembly transforms; their original intersections are reported.

## Build and inspect

Run these commands from the `vcs-library` repository root. Python 3.11+ and
FreeCAD are required. No language model or external FreeCAD add-on is needed
to compile the checked-in geometry.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q collections/gvcs/tests
.venv/bin/python -m libtools validate-code --root collections/gvcs --all
.venv/bin/python -m libtools validate-output --root collections/gvcs --all
```

`build_release.py` is the browser release gate. It runs code validation, output
validation, the FreeCAD web bake, and installation into an explicit Iconic CAD
checkout in one command:

```sh
.venv/bin/python collections/gvcs/scripts/build_release.py \
  --root collections/gvcs \
  --dist collections/gvcs/web-dist \
  --iconic-web ../iconic-cad/web
```

It parses every report instead of trusting the WIP-aware validator exit code.
All code, compile, completeness, and fit checks must pass. The known source
intersections in `power_cube_1708` and `ceb_drawer_guide` remain visible as
`validation.assembly: failed` with `assembly_review: required`; the build
receipt classifies them as `review_required`. An overlap failure in any other
entry blocks installation.

Assets are baked under `assets/gvcs/releases/<build-id>`. Installation copies
and verifies that complete versioned directory before atomically replacing the
browser catalog, so a failed build leaves the prior catalog usable. The default
machine-readable receipt is `reports/build-receipt.json`; it records source
manifest and source-file hashes, the library input hash, Python and FreeCAD
versions, libtools and release-script hashes, phase status, validation
classification, and output hashes. Repeating a build with identical inputs and
toolchain produces the same build ID and asset hashes. Use `--dist`, `--receipt`,
`--freecadcmd`, or `--root` only when relocating those inputs or outputs.

The individual commands remain useful for diagnosis, but do not constitute a
release on their own:

```sh
.venv/bin/python -m pytest collections/gvcs/tests -q
.venv/bin/python -m libtools validate-code --root collections/gvcs --all
.venv/bin/python -m libtools validate-output --root collections/gvcs --all
```

The separately maintained [OSE library site](https://github.com/OpenSourceEcology/ose-library-site)
can browse this collection from its repository subdirectory configuration.
Iconic CAD can consume a pinned release produced by the command above. Editing
a source schema requires rebuilding; a browser does not generate new solids.

`validate-output` reports six passing Axis entries and two assemblies with
source intersections. All entries remain `wip`; that tool's exit status alone
does not establish a pass. Inspect `reports/*.json`. The web bake distinguishes
individual-solid validity from overlap and engineering status.

The spacer default dimensions are OD 19.812 mm, bore 12.7 mm, thickness 1.016 mm.
`gvcs_geometry.spacer_dimensions` checks positive finite dimensions and bore <
OD; it does not infer a physically approved range. The default expectation pins
the source dimensions. A changed part requires new reviewed expectations.

## Evidence extraction

The separate WikiBot implementation provides `cad-import`, `cad-snapshot`,
`cad-search`, `cad-extract` and `cad-status`. These commands never create wiki
edit proposals. See its `docs/cad-evidence-extraction.md` or `cad-extract --help` for the
current CLI contract.

`evidence/bundles/` contains explicit source-page bundles. The three local Qwen
jobs in `evidence/extractions/` produced 17 exact-source facts in 80.886 seconds
and 9,658 total tokens. Candidate status `completed` means the extraction
contract passed, not that the source claim is independently established.
`evidence/review.json` distinguishes file references, proposals, estimates and
source statements. Geometry comes from inspected files, not inferred wiki prose.

`evidence/extraction-cost.json` records the three original requests. Reimporting
identical page content into fresh snapshots completed all three jobs with zero
additional model calls (`evidence/extractions/run-receipt.json`). The raw local
SQLite execution ledger is intentionally excluded from this collection; the
portable bundles, extraction results, review decisions, and receipt are kept.

`scripts/run_extraction.py` records the original extraction procedure: one
local-model request per family, pinning snapshot, page, variant, and component.
Set `GVCS_WORK_ROOT` to a workspace containing a compatible WikiBot checkout
before rerunning it. The script accepts no commands from wiki text.

## Source chain

- `upstream/ose-wiki/source-manifest.json`: anonymous mirror responses, uploader
  attribution, file metadata, source page revisions and artifact SHA-256 hashes.
- Original CAD/PDF/ZIP files are retained byte-for-byte. Uploaders are not
  silently promoted to confirmed design authors.
- `geometry-inspection.json`: object types, saved visibility, bounding boxes
  and original individual-solid checks.
- `geometry-manifest.json`: selected visible shapes, component labels, source
  coordinate origin, normalized BREP paths, hashes, volumes and solid counts.
- `library/*/*/`: data-only schemas, compiler entry points, expectations and
  metadata. `gvcs_geometry.py` verifies every imported BREP's pinned hash.
- `reports/spacer-source-parity.json`: independent FreeCAD symmetric-difference
  check; the reconstructed default spacer differs from the source by 0 mm³.

`scripts/fetch_sources.py`, `inspect_sources.py`, `extract_geometry.py` and
`seed_library.py` document the intake process. `inspect_sources.py` and
`extract_geometry.py` run under FreeCAD. The latter copies cached geometry
without recomputing imported documents or enabling legacy add-ons.
Source filenames explicitly marked missing stay missing; they are not replaced
with an unrelated version.

## Browser and FreeCAD verification

`reports/browser-freecad-xyz-parity.json` records 198 exported components reopened
in FreeCAD: each of the 99 catalog components is checked with a legacy Z rotation
and with mixed XYZ rotation (X 27°, Y −35°, Z 73°), plus nonzero translations. All passed source
BREP comparisons for bounds, centroid, volume, solid count and validity; maximum
bounding-box error was below 8e-12 mm. Generate the fixture using Iconic CAD's
`tests/machine_fcstd_fixture.mjs --output-dir DIR`, then run
`scripts/verify_browser_export.py` under FreeCAD with `GVCS_VALIDATION_ROOT=DIR`
and `GVCS_ICONIC_WEB` pointing to the baked web directory. This checks export
placement; it does not certify engineering or eliminate source intersections.
Consumer-specific screenshots, downloaded browser binaries, and raw browser
test artifacts are intentionally excluded from this source collection.

## Ownership, licensing and release status

This public collection remains under engineering review; maintainer assignment
and engineering approval are pending. Imported assets retain their original
metadata. The wiki's site notice says Creative Commons BY-SA 4.0; several CAD
documents contain embedded “All rights reserved” text. This repository records
both and does not resolve their relationship. Publication preserves the review
record and is not a blanket license clearance. New tooling can be reviewed
separately from those assets. See `LICENSE.md`.

No hydraulic compatibility, pressure capacity, machine operating envelope,
material grade, fit, price or regulatory approval is inferred from geometric
validity. Missing source information remains an explicit gap.
