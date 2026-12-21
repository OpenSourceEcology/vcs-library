"""Install a verified, versioned GVCS bake into an Iconic CAD checkout."""
import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile

import yaml

if __package__:
    from .batch_data import LAYERS, OVERLAP_TOLERANCE_IN3, load_batches
    from .fetch_sources import WIKI
else:
    from batch_data import LAYERS, OVERLAP_TOLERANCE_IN3, load_batches
    from fetch_sources import WIKI


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_DEMO_IDS = {
    'axis_idler_spacer', 'axis_2007_carriage', 'axis_2007_idler',
    'axis_2007_top_holder', 'power_cube_1708', 'ceb_drawer_guide',
}


@dataclass
class ReleaseEntry:
    batch: dict
    meta: dict
    source_overlap: dict | None


def load_release_entries(root, entry_ids):
    batches, _, _, _ = load_batches(root / 'import')
    entries = {}
    for entry_id in entry_ids:
        if entry_id not in batches:
            raise ValueError('Entry missing from import batches: ' + entry_id)
        batch = batches[entry_id]
        directory = root / 'library' / LAYERS[batch['layer']] / entry_id
        meta_path = directory / 'meta.yaml'
        meta = yaml.safe_load(meta_path.read_text(encoding='utf-8')) if meta_path.is_file() else None
        if not isinstance(meta, dict) or meta.get('id') != entry_id:
            raise ValueError('Missing or mismatched entry metadata: ' + entry_id)
        audit_path = directory / 'source-overlap.json'
        audit = json.loads(audit_path.read_text(encoding='utf-8')) if audit_path.is_file() else None
        entries[entry_id] = ReleaseEntry(batch, meta, audit)
    return entries


def internal_overlap_details(entry_id, entry):
    audit = entry.source_overlap
    if (not isinstance(audit, dict) or audit.get('source_sha256') != entry.batch['sha256']
            or not isinstance(audit.get('objects'), list) or not audit['objects']):
        raise ValueError(f'Missing or stale internal overlap audit for {entry_id}. Rerun extraction and seeding.')
    details = []
    for obj in audit['objects']:
        if not isinstance(obj, dict):
            raise ValueError('Invalid internal overlap measurements for ' + entry_id)
        name = obj.get('source_object')
        solids = obj.get('solid_count')
        pairs = obj.get('intersecting_pairs')
        volume = obj.get('max_common_volume_mm3')
        if (not isinstance(name, str) or not name or type(solids) is not int or solids < 1
                or type(pairs) is not int or not 0 <= pairs <= solids * (solids - 1) // 2
                or type(volume) not in (int, float) or not math.isfinite(volume) or volume < 0
                or bool(pairs) != (volume / 25.4**3 > OVERLAP_TOLERANCE_IN3)):
            raise ValueError('Invalid internal overlap measurements for ' + entry_id)
        if pairs:
            details.append(f'{name} ({solids} solids, {pairs} intersecting pairs, max {volume:.6g} mm³)')
    return details


def classify_output_report(entry_id, report, entry, *, baked_mode=None):
    if not isinstance(report, dict) or not isinstance(report.get('checks'), list):
        raise ValueError('Missing or malformed output validation report: ' + entry_id)
    if report.get('id') != entry_id or report.get('tier') != 'output':
        raise ValueError('Output validation identity mismatch: ' + entry_id)
    names = [check.get('name') for check in report['checks']]
    required = {'compiles', 'completeness', 'overlap', 'fit'}
    if len(names) != len(required) or set(names) != required:
        raise ValueError('Incomplete output validation checks: ' + entry_id)
    failed = [check for check in report['checks'] if not check.get('passed')]
    if report.get('passed') != bool(not failed):
        raise ValueError('Inconsistent output validation summary: ' + entry_id)
    blocking = [check for check in failed if check.get('name') != 'overlap']
    overlap_failed = any(check.get('name') == 'overlap' for check in failed)
    if blocking:
        names = ', '.join(str(check.get('name')) for check in blocking)
        raise ValueError(f'Blocking output validation for {entry_id}: {names}')
    internal = internal_overlap_details(entry_id, entry)
    if not overlap_failed and not internal:
        return 'passed'
    fixed = 'fixed_source_geometry'
    if (report.get('layer') == entry.batch['layer'] == entry.meta.get('layer') == 'assembly'
            and entry.batch.get('source_intersections') == 'review'
            and entry.batch['geometry_mode'] == entry.meta.get('geometry_mode') == fixed
            and baked_mode in (None, fixed)):
        return 'review_required'
    if internal:
        raise ValueError(f'Blocking internal source intersection for {entry_id}: ' + ', '.join(internal))
    raise ValueError('Unexpected overlap validation failure: ' + entry_id)


def prepare_catalog(catalog, bake_report, root):
    entries = catalog.get('entries')
    report_entries = bake_report.get('entries') if isinstance(bake_report, dict) else None
    if not isinstance(entries, list) or not isinstance(report_entries, list):
        raise ValueError('Catalog or bake report has no entries list')
    reports = {
        item.get('id'): item
        for item in report_entries if isinstance(item, dict)
    }
    ids = {entry.get('id') for entry in entries if isinstance(entry, dict)}
    if (ids != set(reports) or len(ids) != len(entries)
            or len(reports) != len(report_entries)):
        raise ValueError('Catalog and bake report entry IDs differ')
    missing = REQUIRED_DEMO_IDS - ids
    if missing:
        raise ValueError('Incomplete demo bake: ' + str(sorted(missing)))

    release_entries = load_release_entries(root, sorted(ids))
    statuses = {}
    for entry in entries:
        entry_id = entry['id']
        release_entry = release_entries[entry_id]
        bake_result = reports[entry_id]
        if bake_result.get('geometry') != 'passed':
            raise ValueError('Bake report geometry did not pass: ' + entry_id)
        report = bake_result.get('output_validation')
        assembly = statuses[entry_id] = classify_output_report(
            entry_id, report, release_entry, baked_mode=entry.get('geometry_mode') or '',
        )
        validation = entry['validation']
        if validation.get('geometry') != 'passed':
            raise ValueError('Geometry validation did not pass: ' + entry_id)
        expected_report = 'passed' if report['passed'] else 'failed'
        if (validation.get('report') != expected_report
                or validation.get('overlap') != expected_report):
            raise ValueError('Catalog validation differs from report: ' + entry_id)
        validation['assembly'] = (
            'failed' if assembly == 'review_required' else 'passed'
        )
        validation['report'] = validation['overlap'] = validation['assembly']
        validation['assembly_review'] = (
            'required' if assembly == 'review_required' else 'not_required'
        )
        validation['issues'] = (
            ['Original source intersections need engineering review.']
            if assembly == 'review_required' else []
        )
        entry['license_review_note'] = entry.get('license_review', 'pending')
        entry['license_review'] = 'pending'
        meta = release_entry.meta
        provenance = meta.get('provenance', {})
        entry['review_notes'] = str(meta.get('review_notes') or '')
        for key in ('embedded_license', 'site_license'):
            entry[key] = str(provenance.get(key) or '')
        entry.setdefault('provenance', {})['source_wiki'] = WIKI

    def instance(entry_id, xyz):
        return {'id': entry_id + '-1', 'entry_id': entry_id,
                'position_mm': xyz, 'rotation_deg': 0}

    catalog['demos'] = [
        {'id': 'universal_axis', 'title': 'Universal Axis parts', 'description': 'Three v20.07 source parts, spaced for inspection. This is a parts layout, not a validated axis assembly.', 'instances': [instance('axis_2007_carriage', [0, 0, 0]), instance('axis_2007_idler', [100, 0, 0]), instance('axis_2007_top_holder', [200, 0, 0])]},
        {'id': 'power_cube', 'title': 'Power Cube v17.08', 'description': 'Original 22-component master assembly. Source intersections and hydraulic compatibility need review.', 'instances': [instance('power_cube_1708', [0, 0, 0])]},
        {'id': 'ceb_press', 'title': 'CEB Press drawer guide', 'description': 'Original 70-component drawer-guide source assembly. Source intersections need review.', 'instances': [instance('ceb_drawer_guide', [0, 0, 0])]},
        {'id': 'parametric_spacer', 'title': 'Parametric idler spacer', 'description': 'Parametric reconstruction from the source sketch. Edit the library schema and rebuild to change its dimensions; see the library parity report for the tested configuration.', 'instances': [instance('axis_idler_spacer', [0, 0, 0])]},
    ]
    catalog['library'] = {
        'name': 'GVCS machine library', 'version': '0.1.0',
        'source': 'Open Source Ecology wiki mirror',
        'source_geometry': 'Pinned source files and revision hashes retained in vcs-library/collections/gvcs',
        'engineering': 'unreviewed',
        'license_review': 'Upstream file metadata and wiki licensing notice remain contradictory and require reconciliation.',
    }
    return statuses


def install(dist, web, root=ROOT):
    catalog = json.loads((dist / 'catalog.json').read_text())
    prepare_catalog(
        catalog,
        json.loads((dist / 'bake-report.json').read_text()),
        root,
    )
    release_id, source_release = _catalog_release(catalog, dist)
    target_parent = web / 'assets/gvcs/releases'
    target_parent.mkdir(parents=True, exist_ok=True)
    target_release = target_parent / release_id
    staging = Path(tempfile.mkdtemp(prefix='.install-', dir=target_parent))
    try:
        shutil.copytree(source_release, staging, dirs_exist_ok=True)
        if target_release.exists():
            if _tree_digest(target_release) != _tree_digest(staging):
                raise ValueError('Release ID collision with different assets: ' + release_id)
        else:
            os.replace(staging, target_release)

        data_dir = web / 'data'
        data_dir.mkdir(parents=True, exist_ok=True)
        catalog_path = data_dir / 'gvcs-machines.json'
        fd, temporary_name = tempfile.mkstemp(
            prefix='.gvcs-machines.', suffix='.json', dir=data_dir
        )
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(catalog, stream, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_name, catalog_path)
        finally:
            Path(temporary_name).unlink(missing_ok=True)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    print('Installed', len(catalog['entries']), 'entries and',
          len(catalog['demos']), 'demos in', web)


def _catalog_release(catalog, dist):
    release_ids = set()
    for entry in catalog['entries']:
        for part in entry.get('parts', []):
            for key in ('mesh', 'brep'):
                path = PurePosixPath(part[key])
                if (path.is_absolute() or '..' in path.parts or len(path.parts) < 5
                        or path.parts[:3] != ('assets', 'gvcs', 'releases')):
                    raise ValueError('Unsafe or unversioned asset path: ' + part[key])
                release_ids.add(path.parts[3])
                if not dist.joinpath(*path.parts).is_file():
                    raise ValueError('Missing baked asset: ' + part[key])
    if len(release_ids) != 1:
        raise ValueError('Catalog must reference exactly one asset release')
    release_id = release_ids.pop()
    return release_id, dist / 'assets/gvcs/releases' / release_id


def _tree_digest(root):
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob('*') if item.is_file()):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, default=ROOT / 'web-dist')
    parser.add_argument('--iconic-web', type=Path, required=True)
    args = parser.parse_args()
    install(args.dist, args.iconic_web)
