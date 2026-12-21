import json
from pathlib import Path

import pytest
import yaml

from scripts.build_release import ReleaseError, require_code_reports, require_output_reports
from scripts.install_demo import REQUIRED_DEMO_IDS, classify_output_report, install, load_release_entries

ASSEMBLY = 'power_cube_1708'
PART = 'axis_2007_carriage'
ASSEMBLY_IDS = {ASSEMBLY, 'ceb_drawer_guide'}


def output_report(entry_id, *, failed=()):
    return {
        'id': entry_id,
        'layer': 'assembly' if entry_id in ASSEMBLY_IDS else 'part',
        'tier': 'output',
        'passed': not failed,
        'checks': [
            {'name': name, 'passed': name not in failed, 'detail': name + ' detail'}
            for name in ('compiles', 'completeness', 'overlap', 'fit')
        ],
    }


def code_report(entry_id, *, passed=True):
    return {
        'id': entry_id,
        'tier': 'code',
        'status': 'wip',
        'passed': passed,
        'checks': [{'name': 'schema', 'passed': passed, 'detail': ''}],
    }


def write_reports(directory, reports):
    directory.mkdir()
    for report in reports:
        (directory / f"{report['id']}.json").write_text(json.dumps(report))


def test_wip_code_failure_blocks_release_even_if_cli_would_return_zero(tmp_path):
    reports = tmp_path / 'reports'
    write_reports(reports, [code_report('entry', passed=False)])
    with pytest.raises(ReleaseError, match='Blocking code validation'):
        require_code_reports(reports, ['entry'])


def test_only_pinned_source_overlap_failures_are_reviewable(tmp_path, release_root):
    reports = tmp_path / 'reports'
    write_reports(reports, [
        output_report('axis_idler_spacer'),
        output_report('power_cube_1708', failed={'overlap'}),
    ])
    ids = ['axis_idler_spacer', ASSEMBLY]
    _, statuses = require_output_reports(reports, ids, load_release_entries(release_root, ids))
    assert statuses == {
        'axis_idler_spacer': 'passed',
        'power_cube_1708': 'review_required',
    }


@pytest.mark.parametrize(
    'entry_id,failed,error',
    [
        ('axis_idler_spacer', {'overlap'}, 'Unexpected overlap'),
        ('power_cube_1708', {'fit'}, 'Blocking output validation'),
    ],
)
def test_unexpected_or_non_overlap_output_failure_blocks_release(
    tmp_path, release_root, entry_id, failed, error
):
    reports = tmp_path / 'reports'
    write_reports(reports, [output_report(entry_id, failed=failed)])
    with pytest.raises(ReleaseError, match=error):
        require_output_reports(reports, [entry_id], load_release_entries(release_root, [entry_id]))


def release_fixture(tmp_path):
    dist = tmp_path / 'dist'
    release_id = 'abc123'
    entries = []
    bake_entries = []
    for entry_id in sorted(REQUIRED_DEMO_IDS):
        relative = Path('assets/gvcs/releases') / release_id / entry_id
        asset_dir = dist / relative
        asset_dir.mkdir(parents=True)
        mesh = asset_dir / 'part.mesh.json'
        brep = asset_dir / 'part.brp'
        mesh.write_text('{}\n')
        brep.write_text('brep')
        overlap_failed = entry_id in ASSEMBLY_IDS
        entries.append({
            'id': entry_id,
            'geometry_mode': 'fixed_source_geometry',
            'validation': {
                'geometry': 'passed',
                'overlap': 'failed' if overlap_failed else 'passed',
                'report': 'failed' if overlap_failed else 'passed',
            },
            'license_review': 'detailed unresolved license note',
            'parts': [{
                'id': 'part', 'label': 'part',
                'mesh': (relative / mesh.name).as_posix(),
                'brep': (relative / brep.name).as_posix(),
            }],
        })
        failed = {'overlap'} if overlap_failed else set()
        bake_entries.append({
            'id': entry_id, 'geometry': 'passed',
            'output_validation': output_report(entry_id, failed=failed),
        })
    (dist / 'catalog.json').write_text(json.dumps({
        'version': 1, 'units': 'mm', 'entries': entries,
    }))
    (dist / 'bake-report.json').write_text(json.dumps({
        'version': 1, 'entries': bake_entries,
    }))
    return dist


def test_install_publishes_assets_and_metadata_with_distinct_assembly_status(tmp_path, release_root):
    dist = release_fixture(tmp_path)
    web = tmp_path / 'web'
    notes = {}
    for layer, entry_id in [('parts', PART), ('assemblies', ASSEMBLY)]:
        path = release_root / 'library' / layer / entry_id / 'meta.yaml'
        meta = yaml.safe_load(path.read_text())
        notes[entry_id] = f'{entry_id} note with <angle brackets>\nSecond line.'
        meta['review_notes'] = notes[entry_id]
        path.write_text(yaml.safe_dump(meta))
    install(dist, web, release_root)

    installed = json.loads((web / 'data/gvcs-machines.json').read_text())
    by_id = {entry['id']: entry for entry in installed['entries']}
    assert by_id['power_cube_1708']['validation']['assembly'] == 'failed'
    assert by_id['power_cube_1708']['validation']['assembly_review'] == 'required'
    assert by_id['axis_idler_spacer']['validation']['assembly'] == 'passed'
    assert by_id['axis_idler_spacer']['license_review_note'] == 'detailed unresolved license note'
    for entry_id, note in notes.items():
        entry = by_id[entry_id]
        assert entry['review_notes'] == note
        assert entry['license_review'] == 'pending'
        assert entry['embedded_license'] == 'All rights reserved'
        assert entry['site_license'] == 'CreativeCommons by-sa4.0'
        assert entry['provenance']['source_wiki'] == 'wiki.opensourceecology.org'
    assert (web / 'assets/gvcs/releases/abc123/axis_idler_spacer/part.brp').is_file()


def test_blocked_install_preserves_previously_published_catalog(tmp_path, release_root):
    dist = release_fixture(tmp_path)
    bake = json.loads((dist / 'bake-report.json').read_text())
    bake['entries'][0]['output_validation'] = output_report(
        bake['entries'][0]['id'], failed={'fit'}
    )
    (dist / 'bake-report.json').write_text(json.dumps(bake))
    web = tmp_path / 'web'
    (web / 'data').mkdir(parents=True)
    published = web / 'data/gvcs-machines.json'
    published.write_text('{"release":"previous"}\n')

    with pytest.raises(ValueError, match='Blocking output validation'):
        install(dist, web, release_root)
    assert json.loads(published.read_text()) == {'release': 'previous'}
    assert not (web / 'assets').exists()


def test_prepare_catalog_rejects_missing_validation_check():
    report = output_report('power_cube_1708', failed={'overlap'})
    report['checks'].pop()
    with pytest.raises(ValueError, match='Incomplete output validation checks'):
        classify_output_report(ASSEMBLY, report, None)


@pytest.mark.parametrize('case', ['missing_layer', 'wrong_layer', 'unmarked', 'part',
                                  'meta_layer', 'meta_mode', 'mixed_failures'])
def test_invalid_overlap_exemptions_block_validation_and_installation(tmp_path, release_root, case):
    entry_id = PART if case == 'part' else ASSEMBLY
    report = output_report(entry_id, failed={'overlap', 'fit'} if case == 'mixed_failures' else {'overlap'})
    if case == 'missing_layer':
        del report['layer']
    if case == 'wrong_layer':
        report['layer'] = 'part'
    if case == 'unmarked':
        batch = release_root / 'import/batch-0.json'
        data = json.loads(batch.read_text())
        entry = next(item for item in data['entries'] if item['id'] == entry_id)
        del entry['source_intersections']
        batch.write_text(json.dumps(data))
    if case in ('meta_layer', 'meta_mode'):
        path = release_root / 'library/assemblies' / entry_id / 'meta.yaml'
        meta = yaml.safe_load(path.read_text())
        if case == 'meta_layer':
            meta['layer'] = 'part'
        else:
            meta['geometry_mode'] = 'parametric_reconstruction'
        path.write_text(yaml.safe_dump(meta))
    reports = tmp_path / 'reports'
    write_reports(reports, [report])
    dist = release_fixture(tmp_path)
    bake_path = dist / 'bake-report.json'
    bake = json.loads(bake_path.read_text())
    next(item for item in bake['entries'] if item['id'] == entry_id)['output_validation'] = report
    bake_path.write_text(json.dumps(bake))
    error = 'Blocking output validation' if case == 'mixed_failures' else 'Unexpected overlap'
    with pytest.raises(ReleaseError, match=error):
        require_output_reports(reports, [entry_id], load_release_entries(release_root, [entry_id]))
    with pytest.raises(ValueError, match=error):
        install(dist, tmp_path / 'web', release_root)


@pytest.mark.parametrize('mode', ['parametric_reconstruction', None])
def test_changed_catalog_geometry_mode_blocks_install(tmp_path, release_root, mode):
    dist = release_fixture(tmp_path)
    path = dist / 'catalog.json'
    catalog = json.loads(path.read_text())
    entry = next(item for item in catalog['entries'] if item['id'] == ASSEMBLY)
    entry['geometry_mode'] = mode
    path.write_text(json.dumps(catalog))
    with pytest.raises(ValueError, match='Unexpected overlap'):
        install(dist, tmp_path / 'web', release_root)


@pytest.mark.parametrize('layer,entry_id', [('parts', PART), ('assemblies', ASSEMBLY)])
def test_two_intersecting_solids_in_one_object(tmp_path, release_root, layer, entry_id):
    path = release_root / 'library' / layer / entry_id / 'source-overlap.json'
    audit = json.loads(path.read_text())
    audit['objects'][0].update(solid_count=2, intersecting_pairs=1, max_common_volume_mm3=20)
    path.write_text(json.dumps(audit))
    entries = load_release_entries(release_root, [entry_id])
    report = output_report(entry_id)
    if layer == 'parts':
        with pytest.raises(ValueError, match=r'Blocking internal source intersection.*SourceObject.*1 intersecting pairs.*20 mm³'):
            classify_output_report(entry_id, report, entries[entry_id])
    else:
        assert classify_output_report(entry_id, report, entries[entry_id]) == 'review_required'
        entries[entry_id].batch.pop('source_intersections')
        with pytest.raises(ValueError, match='Blocking internal source intersection'):
            classify_output_report(entry_id, report, entries[entry_id])


def test_release_requires_internal_overlap_audit(release_root):
    (release_root / 'library/parts' / PART / 'source-overlap.json').unlink()
    entries = load_release_entries(release_root, [PART])
    with pytest.raises(ValueError, match='Rerun extraction and seeding'):
        classify_output_report(PART, output_report(PART), entries[PART])


def test_internal_only_overlap_is_recorded_in_the_installed_catalog(tmp_path, release_root):
    path = release_root / 'library/assemblies' / ASSEMBLY / 'source-overlap.json'
    audit = json.loads(path.read_text())
    audit['objects'][0].update(solid_count=2, intersecting_pairs=1, max_common_volume_mm3=20)
    path.write_text(json.dumps(audit))
    dist = release_fixture(tmp_path)
    for filename in ('catalog.json', 'bake-report.json'):
        path = dist / filename
        data = json.loads(path.read_text())
        entry = next(item for item in data['entries'] if item['id'] == ASSEMBLY)
        if filename == 'catalog.json':
            entry['validation'].update(report='passed', overlap='passed')
        else:
            entry['output_validation'] = output_report(ASSEMBLY)
        path.write_text(json.dumps(data))
    web = tmp_path / 'web'
    install(dist, web, release_root)
    catalog = json.loads((web / 'data/gvcs-machines.json').read_text())
    entry = next(item for item in catalog['entries'] if item['id'] == ASSEMBLY)
    assert entry['validation']['assembly_review'] == 'required'
    assert entry['validation']['overlap'] == 'failed'
