"""Validate, bake, verify, and atomically install one GVCS browser release."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import yaml

if __package__:
    from .install_demo import classify_output_report, install, reviewable_overlap_ids
else:
    from install_demo import classify_output_report, install, reviewable_overlap_ids


ROOT = Path(__file__).resolve().parents[1]


class ReleaseError(Exception):
    pass


def entry_ids(root):
    result = []
    for layer in ('parts', 'modules', 'assemblies', 'structures'):
        directory = root / 'library' / layer
        if directory.is_dir():
            result.extend(path.name for path in directory.iterdir() if path.is_dir())
    return sorted(result)


def require_code_reports(report_dir, expected_ids):
    reports = _load_reports(report_dir, expected_ids)
    failures = {}
    for entry_id, report in reports.items():
        failed = [check.get('name', 'unknown') for check in report.get('checks', [])
                  if not check.get('passed')]
        if (report.get('id') != entry_id or report.get('tier') != 'code'
                or report.get('passed') is not True or not report.get('checks') or failed):
            failures[entry_id] = failed or ['wrong report tier']
    if failures:
        raise ReleaseError('Blocking code validation: ' + json.dumps(failures, sort_keys=True))
    return reports


def require_output_reports(report_dir, expected_ids, reviewable_ids=()):
    reports = _load_reports(report_dir, expected_ids)
    assembly = {}
    for entry_id, report in reports.items():
        try:
            assembly[entry_id] = classify_output_report(entry_id, report, reviewable_ids)
        except ValueError as exc:
            raise ReleaseError(str(exc)) from exc
    return reports, assembly


def build_release(root, dist, iconic_web, receipt_path, freecadcmd):
    expected_ids = entry_ids(root)
    if not expected_ids:
        raise ReleaseError('No library entries found')
    reviewable_ids = set()
    for entry_id in reviewable_overlap_ids(root).intersection(expected_ids):
        path = root / 'library/assemblies' / entry_id / 'meta.yaml'
        if path.is_file():
            meta = yaml.safe_load(path.read_text(encoding='utf-8'))
            if meta.get('geometry_mode') == 'fixed_source_geometry' and meta.get('layer') == 'assembly':
                reviewable_ids.add(entry_id)
    inputs, toolchain = collect_inputs(root, freecadcmd)
    build_id = hashlib.sha256(_canonical_bytes({
        'inputs': inputs,
        'toolchain': {
            'python_version': toolchain['python_version'],
            'freecad_version': toolchain['freecad_version'],
            'libtools_tree_sha256': toolchain['libtools_tree_sha256'],
            'release_script_sha256': toolchain['release_script_sha256'],
            'install_script_sha256': toolchain['install_script_sha256'],
            'batch_loader_sha256': toolchain['batch_loader_sha256'],
        },
    })).hexdigest()[:16]
    receipt = {
        'version': 1, 'build_id': build_id, 'status': 'running',
        'entries': expected_ids, 'inputs': inputs, 'toolchain': toolchain,
        'phases': [],
    }
    dist.parent.mkdir(parents=True, exist_ok=True)
    staging_root = Path(tempfile.mkdtemp(prefix='.gvcs-release-', dir=dist.parent))
    try:
        env = os.environ.copy()
        env['FREECADCMD'] = freecadcmd
        code_reports = staging_root / 'code-reports'
        _run(receipt, 'validate-code', [
            sys.executable, '-m', 'libtools', 'validate-code', '--root', str(root),
            '--reports-dir', str(code_reports), '--all',
        ], env)
        require_code_reports(code_reports, expected_ids)

        output_reports = staging_root / 'output-reports'
        _run(receipt, 'validate-output', [
            sys.executable, '-m', 'libtools', 'validate-output', '--root', str(root),
            '--reports-dir', str(output_reports), '--out-dir', str(staging_root / 'cad'),
            '--all',
        ], env)
        _, assembly = require_output_reports(output_reports, expected_ids, reviewable_ids)
        receipt['output_validation'] = assembly

        baked = staging_root / 'baked'
        _run(receipt, 'bake-web', [
            sys.executable, '-m', 'libtools', 'bake-web', '--root', str(root),
            '--output', str(baked), '--asset-prefix',
            f'assets/gvcs/releases/{build_id}', '--all',
        ], env)
        catalog = json.loads((baked / 'catalog.json').read_text())
        bake_report = json.loads((baked / 'bake-report.json').read_text())
        if sorted(entry['id'] for entry in catalog.get('entries', [])) != expected_ids:
            raise ReleaseError('Baked catalog entry set differs from library')
        report_map = {
            item['id']: item
            for item in bake_report.get('entries', [])
        }
        if set(report_map) != set(expected_ids):
            raise ReleaseError('Bake report entry set differs from library')
        for entry in catalog['entries']:
            if entry.get('validation', {}).get('geometry') != 'passed':
                raise ReleaseError('Baked geometry did not pass: ' + entry['id'])
            baked_result = report_map[entry['id']]
            if baked_result.get('geometry') != 'passed':
                raise ReleaseError('Bake report geometry did not pass: ' + entry['id'])
            classify_output_report(
                entry['id'], baked_result.get('output_validation'), reviewable_ids
            )

        receipt['outputs'] = {
            'catalog_sha256': _file_hash(baked / 'catalog.json'),
            'bake_report_sha256': _file_hash(baked / 'bake-report.json'),
            'assets_tree_sha256': _tree_hash(
                baked / 'assets/gvcs/releases' / build_id
            ),
        }
        _replace_directory(baked, dist)
        install(dist, iconic_web, reviewable_ids)
        receipt['phases'].append({'name': 'install', 'passed': True})
        receipt['status'] = 'passed'
        _write_json_atomic(receipt_path, receipt)
        return receipt
    except Exception as exc:
        receipt['status'] = 'failed'
        receipt['error'] = str(exc)
        _write_json_atomic(receipt_path, receipt)
        raise
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)


def collect_inputs(root, freecadcmd):
    source_root = root / 'upstream/ose-wiki'
    source_manifest_path = source_root / 'source-manifest.json'
    geometry_manifest_path = source_root / 'geometry-manifest.json'
    source_manifest = json.loads(source_manifest_path.read_text())
    geometry_manifest = json.loads(geometry_manifest_path.read_text())
    sources = {item['local_filename']: item for item in source_manifest['files']}
    source_files = []
    for geometry in sorted(geometry_manifest, key=lambda item: item['source_file']):
        name = geometry['source_file']
        expected = geometry['source_sha256']
        if name not in sources or sources[name].get('sha256') != expected:
            raise ReleaseError('Source/geometry manifest mismatch: ' + name)
        if _file_hash(source_root / name) != expected:
            raise ReleaseError('Source file hash mismatch: ' + name)
        source_files.append({'path': name, 'sha256': expected})

    library_paths = [root / 'gvcs_geometry.py', root / 'library']
    inputs = {
        'source_manifest_sha256': _file_hash(source_manifest_path),
        'batches_sha256': _paths_hash(root, list((root / 'import').glob('batch-*.json'))),
        'geometry_manifest_sha256': _file_hash(geometry_manifest_path),
        'library_tree_sha256': _paths_hash(root, library_paths),
        'source_files': source_files,
    }
    spec = importlib.util.find_spec('libtools')
    if spec is None or spec.origin is None:
        raise ReleaseError('libtools is not importable; run with the configured virtualenv')
    libtools_dir = Path(spec.origin).resolve().parent
    version = subprocess.run(
        [freecadcmd, '--version'], capture_output=True, text=True, timeout=30
    )
    if version.returncode != 0:
        raise ReleaseError('Could not read FreeCAD version')
    toolchain = {
        'python_version': sys.version.split()[0],
        'python_executable': str(Path(sys.executable).resolve()),
        'freecadcmd': str(Path(shutil.which(freecadcmd) or freecadcmd).resolve()),
        'freecad_version': (version.stdout + version.stderr).strip(),
        'libtools_tree_sha256': _tree_hash(libtools_dir, suffix='.py'),
        'libtools_git_commit': _git_head(libtools_dir),
        'library_git_commit': _git_head(root),
        'release_script_sha256': _file_hash(Path(__file__)),
        'install_script_sha256': _file_hash(root / 'scripts/install_demo.py'),
        'batch_loader_sha256': _file_hash(root / 'scripts/batch_data.py'),
    }
    return inputs, toolchain


def _run(receipt, name, command, env):
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout, end='')
    if result.stderr:
        print(result.stderr, end='', file=sys.stderr)
    receipt['phases'].append({
        'name': name, 'returncode': result.returncode,
        'passed': result.returncode == 0,
    })
    # WIP-aware validators can return zero for failed reports; report parsing
    # after this call is the publication gate.
    if result.returncode != 0:
        raise ReleaseError(f'{name} failed (exit {result.returncode})')


def _load_reports(report_dir, expected_ids):
    reports = {}
    for entry_id in expected_ids:
        path = report_dir / f'{entry_id}.json'
        if not path.is_file():
            raise ReleaseError('Missing validation report: ' + entry_id)
        reports[entry_id] = json.loads(path.read_text())
    extras = {path.stem for path in report_dir.glob('*.json')} - set(expected_ids)
    if extras:
        raise ReleaseError('Unexpected validation reports: ' + str(sorted(extras)))
    return reports


def _replace_directory(staged, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = target.with_name('.' + target.name + '.previous')
    if backup.exists():
        raise ReleaseError('Stale release backup exists: ' + str(backup))
    had_target = target.exists()
    if had_target:
        os.replace(target, backup)
    try:
        os.replace(staged, target)
    except Exception:
        if had_target:
            os.replace(backup, target)
        raise
    if had_target:
        shutil.rmtree(backup)


def _write_json_atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix='.' + path.name, dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def _file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_hash(root, suffix=None):
    return _paths_hash(root, [root], suffix=suffix)


def _paths_hash(base, roots, suffix=None):
    files = []
    for root in roots:
        if root.is_file():
            files.append(root)
        elif root.is_dir():
            files.extend(path for path in root.rglob('*') if path.is_file())
    digest = hashlib.sha256()
    for path in sorted(set(files)):
        if '__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo'):
            continue
        if suffix is not None and path.suffix != suffix:
            continue
        digest.update(path.relative_to(base).as_posix().encode())
        digest.update(b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def _git_head(path):
    result = subprocess.run(
        ['git', '-C', str(path), 'rev-parse', 'HEAD'],
        capture_output=True, text=True
    )
    return result.stdout.strip() if result.returncode == 0 else ''


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--dist', type=Path, default=ROOT / 'web-dist')
    parser.add_argument('--iconic-web', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, default=ROOT / 'reports/build-receipt.json')
    parser.add_argument('--freecadcmd', default=os.environ.get('FREECADCMD', 'freecadcmd'))
    args = parser.parse_args(argv)
    try:
        build_release(
            args.root.resolve(), args.dist.resolve(), args.iconic_web.resolve(),
            args.receipt.resolve(), args.freecadcmd,
        )
        return 0
    except Exception as exc:
        print('RELEASE FAILED:', exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
