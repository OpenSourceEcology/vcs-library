from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence

from libtools.code_validator import validate_code
from libtools import compile_entry
from libtools.bake_web import BakeError, validate_asset_prefix
from libtools.export_json import export_entry
from libtools.registry import RegistryError, discover
from libtools.report import write_report


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)

    try:
        return args.func(args)
    except RegistryError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except BakeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError as exc:
        print(str(exc), file=sys.stderr)
        return 2


def validate_code_main(argv: Sequence[str] | None = None) -> int:
    return main(["validate-code", *(sys.argv[1:] if argv is None else argv)])


def validate_output_main(argv: Sequence[str] | None = None) -> int:
    return main(["validate-output", *(sys.argv[1:] if argv is None else argv)])


def generate_slots_main(argv: Sequence[str] | None = None) -> int:
    return main(["generate-slots", *(sys.argv[1:] if argv is None else argv)])


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="libtools")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_code_parser = subparsers.add_parser("validate-code")
    validate_code_parser.add_argument("--root", type=Path, default=Path("."))
    validate_code_parser.add_argument("--reports-dir", type=Path)
    validate_code_parser.add_argument("--all", action="store_true")
    validate_code_parser.add_argument("ids", nargs="*")
    validate_code_parser.set_defaults(func=_validate_code_command)

    validate_output_parser = subparsers.add_parser("validate-output")
    validate_output_parser.add_argument("--root", type=Path, default=Path("."))
    validate_output_parser.add_argument("--reports-dir", type=Path)
    validate_output_parser.add_argument("--out-dir", type=Path)
    validate_output_parser.add_argument("--all", action="store_true")
    validate_output_parser.add_argument("ids", nargs="*")
    validate_output_parser.set_defaults(func=_validate_output_command)

    generate_slots_parser = subparsers.add_parser("generate-slots")
    generate_slots_parser.add_argument("--root", type=Path, default=Path("."))
    generate_slots_parser.add_argument("--reports-dir", type=Path)
    generate_slots_parser.add_argument("--out-dir", type=Path, default=Path("slots"))
    generate_slots_parser.add_argument("--all", action="store_true")
    generate_slots_parser.add_argument("ids", nargs="*")
    generate_slots_parser.set_defaults(func=_generate_slots_command)

    compile_parser = subparsers.add_parser("compile")
    compile_parser.add_argument("--root", type=Path, default=Path("."))
    compile_parser.add_argument("--out-dir", type=Path)
    compile_parser.add_argument("id")
    compile_parser.set_defaults(func=_compile_command)

    export_json_parser = subparsers.add_parser("export-json")
    export_json_parser.add_argument("--root", type=Path, default=Path("."))
    export_json_parser.add_argument("--out-dir", type=Path)
    export_json_parser.add_argument("--all", action="store_true")
    export_json_parser.add_argument("ids", nargs="*")
    export_json_parser.set_defaults(func=_export_json_command)

    bake_web_parser = subparsers.add_parser(
        "bake-web", help="compile deterministic browser mesh/BREP assets and catalog.json"
    )
    bake_web_parser.add_argument("--root", type=Path, default=Path("."))
    bake_web_parser.add_argument("--output", type=Path, required=True)
    bake_web_parser.add_argument("--asset-prefix", default="assets/gvcs")
    bake_web_parser.add_argument("--all", action="store_true")
    bake_web_parser.add_argument("ids", nargs="*")
    bake_web_parser.set_defaults(func=_bake_web_command)

    return parser


def _validate_code_command(args: argparse.Namespace) -> int:
    selected = _select_entries(args.root, args.all, args.ids)
    if isinstance(selected, int):
        return selected
    reports_dir = args.reports_dir if args.reports_dir is not None else args.root / "reports"

    active_failed = False
    for entry in selected:
        report = validate_code(entry)
        write_report(report, reports_dir)
        failed_count = sum(1 for check in report.checks if not check.passed)
        if report.passed:
            print(f"PASS {entry.id}")
        elif entry.status == "wip":
            print(f"WIP-FAIL {entry.id} ({failed_count} failed checks; report-only)")
        else:
            active_failed = True
            print(f"FAIL {entry.id} ({failed_count} failed checks)")

    return 1 if active_failed else 0


def _validate_output_command(args: argparse.Namespace) -> int:
    selected = _select_entries(args.root, args.all, args.ids)
    if isinstance(selected, int):
        return selected

    reports_dir = args.reports_dir if args.reports_dir is not None else args.root / "reports"
    out_dir = args.out_dir if args.out_dir is not None else args.root / "out"

    active_failed = False
    for entry in selected:
        try:
            _run_driver(entry, args.root, out_dir, reports_dir)
        except FileNotFoundError:
            print(
                f"freecadcmd not found: {os.environ.get('FREECADCMD', 'freecadcmd')}",
                file=sys.stderr,
            )
            return 2

        report_path = reports_dir / f"{entry.id}.json"
        if not report_path.is_file():
            print(f"wrote no report: {entry.id}", file=sys.stderr)
            if entry.status != "wip":
                active_failed = True
            continue

        report = json.loads(report_path.read_text(encoding="utf-8"))
        failed_count = sum(1 for check in report.get("checks", []) if not check.get("passed"))
        if report.get("passed"):
            print(f"PASS {entry.id}")
        elif entry.status == "wip":
            print(f"WIP-FAIL {entry.id} ({failed_count} failed checks; report-only)")
        else:
            active_failed = True
            print(f"FAIL {entry.id} ({failed_count} failed checks)")

    return 1 if active_failed else 0


def _generate_slots_command(args: argparse.Namespace) -> int:
    selected = _select_entries(args.root, args.all, args.ids)
    if isinstance(selected, int):
        return selected

    reports_dir = args.reports_dir if args.reports_dir is not None else args.root / "reports"
    slots_dir = args.out_dir if args.out_dir.is_absolute() else args.root / args.out_dir
    cad_out_dir = args.root / "out"

    active_failed = False
    for entry in selected:
        try:
            _run_driver(entry, args.root, cad_out_dir, reports_dir, slots=True, slots_out_dir=slots_dir)
        except FileNotFoundError:
            print(
                f"freecadcmd not found: {os.environ.get('FREECADCMD', 'freecadcmd')}",
                file=sys.stderr,
            )
            return 2

        report_path = reports_dir / f"{entry.id}.json"
        if not report_path.is_file():
            print(f"wrote no report: {entry.id}", file=sys.stderr)
            if entry.status != "wip":
                active_failed = True
            continue

        report = json.loads(report_path.read_text(encoding="utf-8"))
        failed_count = sum(1 for check in report.get("checks", []) if not check.get("passed"))
        if report.get("passed"):
            bom_path = slots_dir / f"{entry.id}.bom.csv"
            fab_path = slots_dir / f"{entry.id}.fab.svg"
            if bom_path.is_file() and fab_path.is_file():
                print(f"PASS {entry.id}")
            else:
                print(f"missing slot output: {entry.id}", file=sys.stderr)
                if entry.status != "wip":
                    active_failed = True
        elif entry.status == "wip":
            print(f"WIP-FAIL {entry.id} ({failed_count} failed checks; report-only)")
        else:
            active_failed = True
            print(f"FAIL {entry.id} ({failed_count} failed checks)")

    return 1 if active_failed else 0


def _compile_command(args: argparse.Namespace) -> int:
    selected = _select_entries(args.root, False, [args.id])
    if isinstance(selected, int):
        return selected

    out_dir = args.out_dir if args.out_dir is not None else args.root / "out"
    reports_dir = args.root / "reports"
    try:
        return _run_driver(selected[0], args.root, out_dir, reports_dir)
    except FileNotFoundError:
        print(
            f"freecadcmd not found: {os.environ.get('FREECADCMD', 'freecadcmd')}",
            file=sys.stderr,
        )
        return 2


def _export_json_command(args: argparse.Namespace) -> int:
    selected = _select_entries(args.root, args.all, args.ids)
    if isinstance(selected, int):
        return selected

    out_dir = args.out_dir if args.out_dir is not None else args.root / "exported"
    out_dir.mkdir(parents=True, exist_ok=True)

    for entry in selected:
        path = out_dir / f"{entry.id}.json"
        path.write_text(
            json.dumps(export_entry(entry), indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
        print(f"EXPORT {entry.id} {path}")

    return 0


def _bake_web_command(args: argparse.Namespace) -> int:
    selected = _select_entries(args.root, args.all, args.ids)
    if isinstance(selected, int):
        return selected
    prefix = validate_asset_prefix(args.asset_prefix)
    output = args.output if args.output.is_absolute() else args.root / args.output
    output.mkdir(parents=True, exist_ok=True)
    catalog_path = output / "catalog.json"
    # catalog.json is the publication marker. Remove it before doing work so a
    # failed rebake can never serve an older catalog as if it were current.
    catalog_path.unlink(missing_ok=True)

    staging = Path(tempfile.mkdtemp(prefix=".libtools-bake-", dir=output))
    results: list[dict] = []
    catalog_entries: list[dict] = []
    failed = False
    try:
        reports_dir = staging / "reports"
        cad_dir = staging / "cad"
        for entry in selected:
            fragment = staging / "fragments" / f"{entry.id}.json"
            try:
                returncode = _run_driver(
                    entry,
                    args.root,
                    cad_dir,
                    reports_dir,
                    bake=True,
                    bake_out_dir=staging,
                    asset_prefix=prefix.as_posix(),
                    bake_fragment=fragment,
                )
            except FileNotFoundError:
                print(
                    f"freecadcmd not found: {os.environ.get('FREECADCMD', 'freecadcmd')}",
                    file=sys.stderr,
                )
                _write_bake_report(
                    output,
                    results
                    + [{
                        "id": entry.id,
                        "geometry": "failed",
                        "detail": "freecadcmd not found",
                    }],
                )
                return 2

            output_report = _read_json_if_present(reports_dir / f"{entry.id}.json")
            if returncode != 0 or not fragment.is_file():
                failed = True
                detail = _failure_detail(output_report) or (
                    f"freecadcmd exited {returncode} without a catalog fragment"
                )
                results.append({
                    "id": entry.id,
                    "geometry": "failed",
                    "detail": detail,
                    "output_validation": output_report,
                })
                print(f"FAIL {entry.id}: {detail}", file=sys.stderr)
                continue

            catalog_entry = json.loads(fragment.read_text(encoding="utf-8"))
            catalog_entries.append(catalog_entry)
            results.append({
                "id": entry.id,
                "geometry": "passed",
                "detail": "",
                "output_validation": output_report,
            })
            print(f"BAKE {entry.id}")

        _write_bake_report(output, results)
        if failed:
            return 1

        for entry in selected:
            staged_assets = staging.joinpath(*prefix.parts, entry.id)
            target_assets = output.joinpath(*prefix.parts, entry.id)
            target_assets.parent.mkdir(parents=True, exist_ok=True)
            if target_assets.exists():
                shutil.rmtree(target_assets)
            shutil.copytree(staged_assets, target_assets)

        catalog = {
            "version": 1,
            "units": "mm",
            "entries": sorted(catalog_entries, key=lambda item: item["id"]),
        }
        temporary_catalog = output / ".catalog.json.tmp"
        temporary_catalog.write_text(
            json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        os.replace(temporary_catalog, catalog_path)
        print(f"CATALOG {catalog_path}")
        return 0
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _read_json_if_present(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _failure_detail(report) -> str:
    if not isinstance(report, dict):
        return ""
    failed_checks = [
        check for check in report.get("checks", ())
        if isinstance(check, dict) and not check.get("passed")
    ]
    return "; ".join(
        str(check.get("detail") or check.get("name") or "failed")
        for check in failed_checks
    )


def _write_bake_report(output: Path, entries: list[dict]) -> None:
    path = output / "bake-report.json"
    path.write_text(
        json.dumps({"version": 1, "entries": entries}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _select_entries(root: Path, all_entries: bool, ids: Sequence[str]):
    if all_entries and ids:
        print("cannot combine --all with explicit IDs", file=sys.stderr)
        return 2
    if not all_entries and not ids:
        print("must pass --all or at least one ID", file=sys.stderr)
        return 2

    if not root.is_dir():
        print(f"bad root: {root}", file=sys.stderr)
        return 2
    if not (root / "library").is_dir():
        print(f"bad root: {root} has no library directory", file=sys.stderr)
        return 2

    entries = discover(root)
    entries_by_id = {entry.id: entry for entry in entries}

    if all_entries:
        return entries

    unknown = [entry_id for entry_id in ids if entry_id not in entries_by_id]
    if unknown:
        print(f"unknown id: {unknown[0]}", file=sys.stderr)
        return 2
    return [entries_by_id[entry_id] for entry_id in ids]


# Env vars that make freecadcmd's embedded interpreter resolve another
# Python's stdlib (observed as "No module named 'math'" under CI toolcache
# Pythons). The driver child must not inherit them.
_HOSTILE_ENV_VARS = (
    "PYTHONHOME",
    "PYTHONSTARTUP",
    "pythonLocation",
    "Python_ROOT_DIR",
    "Python2_ROOT_DIR",
    "Python3_ROOT_DIR",
    "LD_LIBRARY_PATH",
    "DYLD_LIBRARY_PATH",
    "VIRTUAL_ENV",
)


def _driver_env(
    entry,
    root: Path,
    out_dir: Path,
    reports_dir: Path,
    *,
    slots: bool = False,
    slots_out_dir: Path | None = None,
    bake: bool = False,
    bake_out_dir: Path | None = None,
    asset_prefix: str | None = None,
    bake_fragment: Path | None = None,
) -> dict:
    env = os.environ.copy()
    for name in _HOSTILE_ENV_VARS:
        env.pop(name, None)

    # freecadcmd must import libtools: put the package's parent directory and
    # the library root on PYTHONPATH, nothing else.
    package_parent = Path(compile_entry.__file__).resolve().parent.parent
    pythonpath_parts = [str(package_parent), str(Path(root).resolve())]
    env.update(
        {
            "LIBTOOLS_ROOT": str(root),
            "LIBTOOLS_ENTRY": entry.id,
            "LIBTOOLS_OUT": str(out_dir),
            "LIBTOOLS_REPORTS": str(reports_dir),
            "PYTHONPATH": os.pathsep.join(dict.fromkeys(pythonpath_parts)),
        }
    )
    if slots:
        env["LIBTOOLS_SLOTS"] = "1"
        env["LIBTOOLS_SLOTS_OUT"] = str(slots_out_dir if slots_out_dir is not None else out_dir)
    if bake:
        env["LIBTOOLS_BAKE_WEB"] = "1"
        env["LIBTOOLS_BAKE_OUT"] = str(bake_out_dir if bake_out_dir is not None else out_dir)
        env["LIBTOOLS_ASSET_PREFIX"] = asset_prefix or "assets/gvcs"
        env["LIBTOOLS_BAKE_FRAGMENT"] = str(
            bake_fragment if bake_fragment is not None else Path(out_dir) / f"{entry.id}.bake.json"
        )
    return env


def _run_driver(
    entry,
    root: Path,
    out_dir: Path,
    reports_dir: Path,
    *,
    slots: bool = False,
    slots_out_dir: Path | None = None,
    bake: bool = False,
    bake_out_dir: Path | None = None,
    asset_prefix: str | None = None,
    bake_fragment: Path | None = None,
) -> int:
    freecadcmd = os.environ.get("FREECADCMD", "freecadcmd")
    driver_path = Path(compile_entry.__file__)
    env = _driver_env(
        entry,
        root,
        out_dir,
        reports_dir,
        slots=slots,
        slots_out_dir=slots_out_dir,
        bake=bake,
        bake_out_dir=bake_out_dir,
        asset_prefix=asset_prefix,
        bake_fragment=bake_fragment,
    )
    result = subprocess.run([freecadcmd, str(driver_path)], env=env)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
