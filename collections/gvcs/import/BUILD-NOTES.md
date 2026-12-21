# GVCS batch 1 build notes

- Batch 0 now describes the eight legacy entries, four supporting file
  requests, supplemental pages and evidence bundles. Batch 1 keeps all
  40 reviewed entries and adds the intersection review field to its assemblies.
- Fetch derives local names from IDs and checks the mirror size and SHA-1 plus
  the batch SHA-256 before writing. The 12 legacy requests retain their local
  names, and the seven legacy page titles are preserved.
- Extraction uses the reviewed visible top-level object names for the pinned
  batch 1 bytes, checks the solid counts against the batch, and keeps the
  original visible-object rule for batch 0. Seeding carries `why` into
  `description` and nonempty `risk` into `review_notes`.
- The overlap policy is shared by validation and installation. Only flagged
  fixed-source assemblies can receive `review_required` for overlap.
- The requested virtualenv Python failed to start because its symlink points to
  a missing miniconda executable. With Homebrew Python 3.14 and the virtualenv's
  existing packages on `PYTHONPATH` after the checkout root, the requested
  suite reported 46 passed and 0 skipped. The suite checked all 32 legacy
  contract files byte for byte. Code validation passed for all eight entries.
- The large sources are Power Cube v17.11 (108 solids), CEB Press 6 layout
  (203), and Soil Mixer hammer mill (129). The inspections show 8, 12, and 14
  visible top-level shape objects. Before compound splitting, their rounded
  boxes indicate 18, 42, and 15 candidate object pairs for volume checks.
- The web bake tessellates and exports each compiled object at 0.5 mm
  deflection. Its cost depends on shape and mesh complexity. Overlap enumerates
  object pairs quadratically and runs exact intersections only when their
  boxes intersect. Bake runs that validation again. Compound splitting can
  increase the pair counts. These inputs give no clear reason for a cap,
  time limit, or coarser check. All defaults remain in use.
- All 40 pins match the supplied inspection. The v20.07 motor-side upload is
  case-sensitive. The legacy Power Cube v17.10 file is expected missing and has
  no pin. No other batch-data blocker surfaced offline.
- Live mirror responses, FreeCAD closure checks, Boolean runtimes, web asset
  sizes and the final release remain unverified. Use the runbook on the host
  with the mirror and FreeCAD.
