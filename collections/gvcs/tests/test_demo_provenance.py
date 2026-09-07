import json
from pathlib import Path
import runpy

import pytest


def test_changed_bake_does_not_claim_source_parity(tmp_path):
    root = Path(__file__).resolve().parents[1]
    install = runpy.run_path(str(root / 'scripts/install_demo.py'))['install']
    ids = ['axis_idler_spacer', 'axis_2007_carriage', 'axis_2007_idler',
           'axis_2007_top_holder', 'power_cube_1708', 'ceb_drawer_guide']
    dist = tmp_path / 'dist'
    (dist / 'assets/gvcs').mkdir(parents=True)
    catalog = {'entries': [dict(id=eid, bounds_mm=[40, 40, 3],
        validation={'geometry': 'passed', 'report': 'failed', 'overlap': 'passed'},
        license_review='pending; original site and embedded notices differ') for eid in ids]}
    (dist / 'catalog.json').write_text(json.dumps(catalog))
    def report(entry_id):
        return {'id': entry_id, 'tier': 'output', 'passed': entry_id != 'axis_idler_spacer',
                'checks': [{'name': name, 'passed': not (entry_id == 'axis_idler_spacer' and name == 'fit'), 'detail': ''}
                           for name in ('compiles', 'completeness', 'overlap', 'fit')]}
    (dist / 'bake-report.json').write_text(json.dumps({'entries': [
        {'id': entry_id, 'geometry': 'passed', 'output_validation': report(entry_id)}
        for entry_id in ids
    ]}))
    web = tmp_path / 'web'
    with pytest.raises(ValueError, match='Blocking output validation'):
        install(dist, web)
    assert not (web / 'data/gvcs-machines.json').exists()
