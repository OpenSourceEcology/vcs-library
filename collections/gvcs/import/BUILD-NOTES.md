# GVCS batch 1 build notes

## Before the operator build

- Batch 0 captured eight legacy entries, 12 file requests and seven page titles.
  Batch 1 started with 40 candidates. The [operator receipt](../reports/build-receipt.json)
  covers 36 additions, with four [deferrals](deferred.json), including the Power
  Cube v17.11 master and the CEB Press 6 layout.
- Fetch kept the legacy names and verified size, SHA-1 and SHA-256 before writing.
  All 40 candidate pins matched the inspection. Power Cube v17.10 remained expected missing.
- Extraction used hash-pinned visible top-level selections for batch 1 and the
  original visibility rule for batch 0. Seeding copied descriptions and review notes.
- The original offline suite passed 46 tests under Homebrew Python with the
  virtualenv packages, including byte-for-byte checks of all 32 legacy contracts.
  Code validation passed for the original eight entries.
- The 108-, 203- and 129-solid candidates had 8, 12 and 14 visible objects.
  Rounded boxes gave 18, 42 and 15 object pairs before splitting. The bake
  tessellates at 0.5 mm, and overlap runs exact Booleans on intersecting boxes.
  This evidence supported keeping the default bake and overlap settings.

## After review

- Validation and standalone installation share the overlap policy. Review requires an
  assembly report, matching batch and metadata, and the fixed-source review flag.
- Extraction checks internal solid pairs with the release tolerance. Seeding writes
  per-entry audits. The gate blocks parts and records flagged assemblies for review.
- The SSH worker reads its staging directory and fetch inputs from stdin. An offline
  test runs the unmodified script with `python3 -c` and stubbed mirror responses.
- SSH settings come from `GVCS_MIRROR_SSH` and `GVCS_MIRROR_DIR`. New metadata and
  public catalogs use the canonical wiki hostname. Legacy contracts stay byte-identical.
- The installed catalog carries review notes and both licence fields as strings.
  Displaying them requires a separate Iconic CAD change.
- Batch descriptions now describe the pinned uploads. Titles qualify the motor side,
  coupler and partial dual-Z layout. No ID, file or SHA-256 pin changed.
- Licence review remains pending. Distribution clearance needs a maintainer decision.
- Browser verification uses the receipt's IDs and asset release path. It loads the
  129-solid mill and a review entry alongside the four original demos.
- The README identifies the eight-entry bake and its 198 parity checks as historical.
- The runbook shows 12 requested pages, with counts checked by the tests. Machine
  summaries distinguish the deferred layouts and the partial dual-Z export.
- New receipts use executable basenames and accept commit hashes for exported trees.
- LifeTrac variants stay separate. The track units reuse saved components and share
  overall bounds, with 38 versus 28 solids. Account for reuse when combining BOMs.
- Offline suite passed all 63 tests, including all 32 legacy contracts with and
  without the new audits. Browser script syntax passed. Live SSH, FreeCAD extraction,
  the release gate and the expanded browser and parity runs await the operator.

## Open after the second review

- `install_demo.py` checks only the audit objects it is given: an audit with a source object removed can turn
  `review_required` into `passed`. Check object coverage against the geometry manifest before classifying.
- Standalone installation accepts a baked entry whose `provenance.source_sha256` differs from the batch pin and
  attaches this checkout's audit, notes and licence fields to it. Require the hashes to match.
- The receipt's two commit fields are empty when the build runs from an exported tree.
- Showing `review_notes` and the two licence fields on the machines page is a change in Iconic CAD.
- 34 of the 36 new source files carry "All rights reserved" in FreeCAD's licence field beside the wiki's
  CC BY-SA notice. Entries keep both and stay `license_review: pending` until OSE says which applies.
