import json
from pathlib import Path

import pytest

from scripts.build_release import ReleaseError, require_code_reports, require_output_reports
from scripts.install_demo import REQUIRED_DEMO_IDS, classify_output_report, install, reviewable_overlap_ids


def output_report(entry_id, *, failed=()):
    return {
        'id': entry_id,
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


def test_only_pinned_source_overlap_failures_are_reviewable(tmp_path):
    reports = tmp_path / 'reports'
    write_reports(reports, [
        output_report('axis_idler_spacer'),
        output_report('power_cube_1708', failed={'overlap'}),
    ])
    _, statuses = require_output_reports(
        reports, ['axis_idler_spacer', 'power_cube_1708'],
        reviewable_overlap_ids(Path(__file__).resolve().parents[1]),
    )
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
    tmp_path, entry_id, failed, error
):
    reports = tmp_path / 'reports'
    write_reports(reports, [output_report(entry_id, failed=failed)])
    with pytest.raises(ReleaseError, match=error):
        require_output_reports(reports, [entry_id])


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
        overlap_failed = entry_id in {'power_cube_1708', 'ceb_drawer_guide'}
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


def test_install_publishes_versioned_assets_then_catalog_with_distinct_assembly_status(tmp_path):
    dist = release_fixture(tmp_path)
    web = tmp_path / 'web'
    install(dist, web)

    installed = json.loads((web / 'data/gvcs-machines.json').read_text())
    by_id = {entry['id']: entry for entry in installed['entries']}
    assert by_id['power_cube_1708']['validation']['assembly'] == 'failed'
    assert by_id['power_cube_1708']['validation']['assembly_review'] == 'required'
    assert by_id['axis_idler_spacer']['validation']['assembly'] == 'passed'
    assert by_id['axis_idler_spacer']['license_review_note'] == 'detailed unresolved license note'
    assert (web / 'assets/gvcs/releases/abc123/axis_idler_spacer/part.brp').is_file()


def test_blocked_install_preserves_previously_published_catalog(tmp_path):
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
        install(dist, web)
    assert json.loads(published.read_text()) == {'release': 'previous'}
    assert not (web / 'assets').exists()


def test_prepare_catalog_rejects_missing_validation_check():
    report = output_report('power_cube_1708', failed={'overlap'})
    report['checks'].pop()
    with pytest.raises(ValueError, match='Incomplete output validation checks'):
        classify_output_report('power_cube_1708', report)


def test_batch_field_controls_overlap_during_validation_and_installation(tmp_path):
    import_root = tmp_path / 'import'
    import_root.mkdir()
    batch = import_root / 'batch-0.json'
    original = Path(__file__).resolve().parents[1] / 'import' / batch.name
    data = json.loads(original.read_text())
    entry_id = 'power_cube_1708'
    entry = next(item for item in data['entries'] if item['id'] == entry_id)
    reports = tmp_path / 'reports'
    write_reports(reports, [output_report(entry_id, failed={'overlap'})])
    dist = release_fixture(tmp_path)

    batch.write_text(json.dumps(data))
    marked = reviewable_overlap_ids(tmp_path)
    _, statuses = require_output_reports(reports, [entry_id], marked)
    assert statuses[entry_id] == 'review_required'
    install(dist, tmp_path / 'web', marked)

    del entry['source_intersections']
    batch.write_text(json.dumps(data))
    unmarked = reviewable_overlap_ids(tmp_path)
    with pytest.raises(ReleaseError, match='Unexpected overlap'):
        require_output_reports(reports, [entry_id], unmarked)
    with pytest.raises(ValueError, match='Unexpected overlap'):
        install(dist, tmp_path / 'web', unmarked)
