# Import and release GVCS batches

Run from the repository root of a clean checkout of this branch. The mirror
must answer anonymously at `127.0.0.1:8088` on its host for the
`wiki.opensourceecology.org` virtual host. Use FreeCAD 1.1.3 to match the batch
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

   To fetch from a separate host, use SSH and rsync. Substitute the SSH
   destination and the absolute staging directory on the mirror. Use rsync
   with secluded-argument support (`-s`) on both hosts.

   ```sh
   export GVCS_MIRROR_SSH='<ssh-destination>'
   export GVCS_MIRROR_DIR='<absolute-remote-staging-directory>'
   .venv/bin/python collections/gvcs/scripts/fetch_sources.py
   ```

   The off-mirror command exits with instructions if either setting is missing.
   The source manifest has 118 file records and covers 17 requested page titles.
   There are 117 pinned downloads, and `power-cube-1710.FCStd` remains marked missing.
   A missing required file, the wrong SHA-256, or a file over 40 MB stops
   the fetch.

3. Inspect the downloaded FreeCAD documents.

   ```sh
   export GVCS_SOURCE_DIR="$PWD/collections/gvcs/upstream/ose-wiki"
   GVCS_IMPORT_STEP=inspect "$FREECADCMD" "$PWD/collections/gvcs/scripts/inspect_sources.py" </dev/null
   ```

   Look for `INSPECTION_COMPLETE` and a refreshed `geometry-inspection.json`
   with 115 file rows. Every inspected file matches its batch pin.

4. Extract the cached source shapes and generate the library contracts.

   ```sh
   GVCS_IMPORT_STEP=extract "$FREECADCMD" "$PWD/collections/gvcs/scripts/extract_geometry.py" </dev/null
   .venv/bin/python collections/gvcs/scripts/seed_library.py
   ```

   Look for `EXTRACTED` with 115 geometry rows and `Seeded 114 entries and 3
   evidence bundles`. The extra geometry row is the archived Power Cube
   Library source. Batches 1 and 2 use the visible top-level objects in the
   reviewed inspection for each exact file hash and check the extracted solid
   count. Batch 0 retains saved visibility.
   Each manifest part row includes the selected source object's solid count,
   number of pairs intersecting above 0.001 in³, and largest common volume
   in mm³. Rows split from one compound share its source-object measurements.
   Seeding writes these measurements to `source-overlap.json` in each entry
   directory. The gate and standalone installer require these audits.
   If extraction stops, resolve the reported file and object before seeding.
   When an entry leaves a batch file, delete its `.FCStd` and its `geometry/`
   folder under `upstream/ose-wiki/` and its folder under `library/`: the
   scripts do not prune them.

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
   assert len(expected) == 114 and receipt['entries'] == expected
   assert sorted(entry['id'] for entry in catalog['entries']) == expected
   print(receipt['build_id'], 'passed with', len(expected), 'entries')
   PY
   ```

   All phases pass and installation reports 114 entries and four demos.
   The gate records flagged fixed-source assembly intersections as
   `review_required`. Other overlaps, code, compile, completeness, fit, and
   bake geometry failures block installation. For an internal intersection in
   a part, stderr and the failed receipt show `Blocking internal source intersection`
   with the entry ID, object name, solid count, intersecting-pair count and largest
   common volume in mm³. Check the entry's `source-overlap.json` for the measurements.
   The installed catalog includes the review notes and both source licence fields.
   Iconic CAD needs a separate change to display those strings.

   For a build from an exported checkout, set `GVCS_LIBRARY_GIT_COMMIT` and, if
   libtools is also exported, `GVCS_LIBTOOLS_GIT_COMMIT` to their full commit hashes.

6. Verify the installed release in the browser. With Playwright and Chromium
   installed, serve the Iconic CAD web directory in one terminal.

   ```sh
   .venv/bin/python -m http.server 18765 --bind 127.0.0.1 --directory ../iconic-cad/web
   ```

   Run the check from the library checkout in another terminal.

   ```sh
   GVCS_BROWSER_OUTPUT='<browser-check-output-directory>' \
     node collections/gvcs/scripts/verify_browser.mjs
   ```

   Set `PLAYWRIGHT_MODULE` if Playwright is outside Node's module search path,
   `CHROMIUM_PATH` for a separate Chromium executable, and `GVCS_BUILD_RECEIPT`
   if the gate wrote its receipt to a custom path. The browser checks report
   `passed: true` with the receipt's build ID, four demos, and both new previews.
