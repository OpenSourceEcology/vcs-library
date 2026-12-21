# GVCS machine library

The import batches define 45 sourced entries across six GVCS machine families.
All 45 entries have checked-in geometry. The [import runbook](import/RUNBOOK.md)
regenerates their geometry and library contracts. The GVCS collection uses
the OSE `libtools` entry contract and lives outside the housing library's
default discovery root.

The original import includes its source archive, extracted evidence and
geometry checks. Most entries retain **fixed source geometry**. `axis_idler_spacer` is a parametric
reconstruction whose default shape matches the original exactly. These are
engineering review demos, not approved fabrication packages.

| Entry | Kind | Title |
|---|---|---|
| `axis_idler_spacer` | Parametric part | Universal Axis idler spacer |
| `axis_carriage` | Fixed source part | Universal Axis carriage |
| `axis_idler_side` | Fixed source part | Universal Axis idler side |
| `axis_2007_carriage` | Fixed source part | Universal Axis v20.07 carriage |
| `axis_2007_idler` | Fixed source part | Universal Axis v20.07 idler |
| `axis_2007_top_holder` | Fixed source part | Universal Axis v20.07 top holder |
| `power_cube_1708` | Fixed source assembly | Power Cube v17.08 |
| `ceb_drawer_guide` | Fixed source assembly | CEB Press drawer-guide assembly |
| `lifetrac_v2012_chassis` | Fixed source assembly | LifeTrac v20.12 chassis and partial drivetrain |
| `lifetrac_v2012_frame_with_drive` | Fixed source assembly | LifeTrac v20.12 frame with wheel and drive |
| `lifetrac_shaft_assembly` | Fixed source assembly | LifeTrac shaft assembly |
| `lifetrac_motor_coupler` | Fixed source assembly | LifeTrac hydraulic motor coupler assembly |
| `lifetrac_square_clamp` | Fixed source assembly | LifeTrac square clamp |
| `lifetrac_dual_track_unit` | Fixed source assembly | LifeTrac dual-purpose Universal Track Unit |
| `lifetrac_track_unit` | Fixed source assembly | LifeTrac track unit without separate idler and sprocket |
| `lifetrac_track_motor_drive` | Fixed source assembly | LifeTrac track motor drive |
| `lifetrac_track_idler` | Fixed source assembly | LifeTrac track idler module |
| `power_cube_1711_frame` | Fixed source assembly | Power Cube v17.11 frame |
| `power_cube_1711_engine_pump` | Fixed source assembly | Power Cube v17.11 engine and pump module |
| `axis_2007_carriage_and_closure` | Fixed source assembly | Universal Axis carriage with closure |
| `axis_2007_belt_pinch` | Fixed source part | Universal Axis belt pinch |
| `axis_2007_carriage_closure` | Fixed source part | Universal Axis carriage closure |
| `axis_2007_motor_side` | Fixed source part | Universal Axis motor side |
| `axis_2007_bottom_z_holder` | Fixed source part | Universal Axis bottom Z-axis holder |
| `d3d_universal_carriage_side_motor` | Fixed source assembly | D3D Universal carriage to side motor module |
| `d3d_universal_rework_controller` | Fixed source assembly | D3D Universal Rework control panel |
| `d3d_universal_rework_y_axis` | Fixed source assembly | D3D Universal Rework Y axis |
| `d3d_universal_rework_z_axis` | Fixed source assembly | D3D Universal Rework Z axis |
| `d3d_universal_rework_partial_extruder` | Fixed source assembly | D3D Universal partial extruder with blower |
| `d3d_universal_spool_holder_assembly` | Fixed source assembly | D3D Universal spool holder assembly |
| `d3d_universal_scaled_dual_z` | Fixed source assembly | D3D Universal scaled dual-Z partial layout |
| `d3d_universal_gearless_extruder_main` | Fixed source part | D3D Universal gearless extruder main body |
| `d3d_universal_gearless_extruder_tensioner` | Fixed source part | D3D Universal gearless extruder tensioner |
| `d3d_universal_endstop_holder` | Fixed source part | D3D Universal endstop holder |
| `d3d_universal_xz_motor_bracket` | Fixed source part | D3D Universal X and Z motor bracket |
| `d3d_universal_raised_y_idler` | Fixed source part | D3D Universal elevated Y-axis idler |
| `d3d_universal_y_idler` | Fixed source part | D3D Universal Y-axis idler |
| `d3d_universal_raised_y_motor_side` | Fixed source part | D3D Universal elevated Y-axis motor side |
| `d3d_universal_y_motor_side` | Fixed source part | D3D Universal Y-axis motor side |
| `d3d_universal_cooling_sensor_plotter_mount` | Fixed source part | D3D Universal cooling, sensor and plotter mount |
| `soil_mixer_hammer_mill` | Fixed source assembly | Soil Mixer hopper, drawer and hammer mill chamber layout |
| `soil_mixer_hammer_mill_chamber` | Fixed source assembly | Soil Mixer hammer mill chamber |
| `soil_mixer_hammer_mill_rotor` | Fixed source assembly | Soil Mixer hammer mill rotor |
| `soil_mixer_hopper` | Fixed source assembly | Soil Mixer hopper assembly |
| `soil_mixer_hopper_stand` | Fixed source assembly | Soil Mixer 2019 A2+ hopper stand |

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
All code, compile, completeness and fit checks must pass. A fixed-source
assembly marked `source_intersections: review` in its import batch can pass the
gate with `validation.assembly: failed` and `assembly_review: required`. The
receipt classifies those entries as `review_required`. This policy covers
intersections within one source object and overlaps between compiled objects.
Every other overlap failure blocks installation. Run extraction and seeding
before building a release to generate the entry-level intersection audits.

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

The earlier eight-entry build (`9bf70980cb2497ec`) recorded six passing Axis
entries and two assemblies with source intersections. Its historical web bake
and verification summary cover eight entries and 99 catalog components.
[Web bake](reports/bake-web.json) · [Verification summary](reports/verification-summary.json)

All entries remain `wip`. See the [build receipt](reports/build-receipt.json)
for the expanded library's release decision.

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
The batch files pin uploaded names and SHA-256 hashes. The legacy Power Cube
v17.10 request remains an expected missing source. See the
[runbook](import/RUNBOOK.md) for the full import and release sequence.

## Browser and FreeCAD verification for the earlier eight-entry build

The historical parity report records 198 checks in FreeCAD for build
`9bf70980cb2497ec`. Each of its 99 catalog components was checked with a legacy Z rotation
and with mixed XYZ rotation (X 27°, Y −35°, Z 73°), plus nonzero translations. All passed source
BREP comparisons for bounds, centroid, volume, solid count and validity; maximum
bounding-box error was below 8e-12 mm. [Parity report](reports/browser-freecad-xyz-parity.json)

Generate a fresh fixture for the expanded library using Iconic CAD's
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
