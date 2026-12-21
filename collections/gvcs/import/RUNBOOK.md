# Import and release GVCS batches

Run from the repository root of a clean checkout of this branch. The mirror
must answer anonymously at `127.0.0.1:8088` on its host for the
`wiki.opensourceecology.org` virtual host. Use FreeCAD 1.1.3 to match the batch 1
inspection, with a working `freecadcmd` on PATH. The FreeCAD interpreter must be
able to import PyYAML for libtools. Have a compatible Iconic CAD checkout at
`../iconic-cad`.

1. Set up the environment and run the offline tests.

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -e '.[dev]'
   export PYTHONPATH="$PWD"
   export FREECADCMD="$(command -v freecadcmd)"
   "$FREECADCMD" --version
   .venv/bin/python -m pytest -q -p no:cacheprovider collections/gvcs/tests
   test -f ../iconic-cad/web/machines.html
   ```

   FreeCAD reports its version, the tests pass, and the workbench page exists.
   The tests include byte-for-byte reseeding of all eight legacy entries.

2. Fetch from the wiki mirror.

   ```sh
   .venv/bin/python collections/gvcs/scripts/fetch_sources.py --on-mirror
   ```

   When running on a separate host, use the same command without
   `--on-mirror` to use SSH and rsync through `cct@nimo-blk-ose`.

   The source manifest has 49 file records and covers 14 requested page titles.
   There are 48 pinned downloads, and `power-cube-1710.FCStd` remains marked missing.
   A missing required file, the wrong SHA-256, or a file over 40 MB stops
   the fetch. For `axis_2007_motor_side`, the upload request must use
   `Universal_Axis_Motor_Side.fcstd` with that exact case.

3. Inspect the downloaded FreeCAD documents.

   ```sh
   export GVCS_SOURCE_DIR="$PWD/collections/gvcs/upstream/ose-wiki"
   GVCS_IMPORT_STEP=inspect "$FREECADCMD" "$PWD/collections/gvcs/scripts/inspect_sources.py" </dev/null
   ```

   Look for `INSPECTION_COMPLETE` and a refreshed `geometry-inspection.json`
   with 46 file rows. Every inspected file matches its batch pin.

4. Extract the cached source shapes and generate the library contracts.

   ```sh
   GVCS_IMPORT_STEP=extract "$FREECADCMD" "$PWD/collections/gvcs/scripts/extract_geometry.py" </dev/null
   .venv/bin/python collections/gvcs/scripts/seed_library.py
   ```

   Look for `EXTRACTED` with 46 geometry rows and `Seeded 45 entries and 3
   evidence bundles`. The extra geometry row is the archived Power Cube
   Library source. Batch 1 uses the visible top-level objects in the reviewed
   inspection for each exact file hash and checks the extracted solid count.
   If extraction stops, resolve the reported file and object before seeding.

5. Run the release gate and check the receipt and installed catalog.

   ```sh
   .venv/bin/python collections/gvcs/scripts/build_release.py \
     --root collections/gvcs \
     --dist collections/gvcs/web-dist \
     --iconic-web ../iconic-cad/web \
     --freecadcmd "$FREECADCMD"
   .venv/bin/python - <<'PY'
   import json
   from pathlib import Path

   root = Path('collections/gvcs')
   expected = sorted(entry['id'] for batch in (root / 'import').glob('batch-*.json')
                     for entry in json.loads(batch.read_text())['entries'])
   receipt = json.loads((root / 'reports/build-receipt.json').read_text())
   catalog = json.loads(Path('../iconic-cad/web/data/gvcs-machines.json').read_text())
   assert receipt['status'] == 'passed'
   assert len(expected) == 45 and receipt['entries'] == expected
   assert sorted(entry['id'] for entry in catalog['entries']) == expected
   print(receipt['build_id'], 'passed with', len(expected), 'entries')
   PY
   ```

   All phases pass and installation reports 45 entries and four demos.
   The gate records flagged fixed-source assembly intersections as
   `review_required`. Other overlaps, code, compile, completeness, fit, and
   bake geometry failures block installation. Check stderr and the build
   receipt for the failed phase.
