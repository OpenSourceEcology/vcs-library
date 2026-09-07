import hashlib
import json
import math
from pathlib import Path
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from gvcs_geometry import checked_source, spacer_dimensions
from scripts.seed_library import checked_manifest_source

def test_spacer_matches_original_sketch_dimensions():
    outer,inner,thickness=spacer_dimensions({'outer_diameter_in':.78,'inner_diameter_in':.5,'thickness_in':.04})
    assert outer==pytest.approx(19.812)
    assert inner==pytest.approx(12.7)
    assert thickness==pytest.approx(1.016)
    geometry=json.loads((ROOT/'upstream/ose-wiki/geometry-manifest.json').read_text())
    source=next(g for g in geometry if g['source_file']=='axis-idler-spacer.FCStd')
    volume=math.pi*((outer/2)**2-(inner/2)**2)*thickness
    assert volume==pytest.approx(source['parts'][0]['volume_mm3'],rel=1e-10)

@pytest.mark.parametrize('key,value',[('outer_diameter_in',0),('inner_diameter_in',.9),('inner_diameter_in',False),('thickness_in',float('nan')),('thickness_in',float('inf')),('thickness_in',-1)])
def test_invalid_spacer_parameters_fail(key,value):
    schema={'outer_diameter_in':.78,'inner_diameter_in':.5,'thickness_in':.04}
    schema[key]=value
    with pytest.raises(ValueError): spacer_dimensions(schema)

def test_pinned_source_integrity():
    records=json.loads((ROOT/'upstream/ose-wiki/geometry-manifest.json').read_text())
    source_manifest=json.loads((ROOT/'upstream/ose-wiki/source-manifest.json').read_text())
    sources={record['local_filename']:record for record in source_manifest['files']}
    for record in records:
        original=ROOT/'upstream/ose-wiki'/record['source_file']
        assert hashlib.sha256(original.read_bytes()).hexdigest()==record['source_sha256']
        assert checked_manifest_source(ROOT/'upstream/ose-wiki',sources[record['source_file']],record)==record['source_sha256']
        for part in record['parts']:
            path=checked_source('upstream/ose-wiki/'+part['file'],part['sha256'])
            assert path.is_file()
    with pytest.raises(ValueError): checked_source('../outside','bad')
    with pytest.raises(ValueError): checked_source('upstream/ose-wiki/axis-idler-spacer.FCStd','bad')

def test_seed_requires_source_geometry_and_file_hashes_to_match(tmp_path):
    source_path=tmp_path/'part.FCStd'
    source_path.write_bytes(b'pinned source')
    digest=hashlib.sha256(source_path.read_bytes()).hexdigest()
    source={'local_filename':'part.FCStd','sha256':digest}
    geometry={'source_file':'part.FCStd','source_sha256':digest}
    assert checked_manifest_source(tmp_path,source,geometry)==digest
    with pytest.raises(ValueError,match='manifest hash mismatch'):
        checked_manifest_source(tmp_path,source,{**geometry,'source_sha256':'bad'})
    source_path.write_bytes(b'changed source')
    with pytest.raises(ValueError,match='Source file hash mismatch'):
        checked_manifest_source(tmp_path,source,geometry)
