"""FreeCAD worker: verify browser-exported placements against original BREPs."""
import json
import hashlib
import os
from pathlib import Path

import FreeCAD as App
import Part

root=Path(os.environ['GVCS_VALIDATION_ROOT'])
web=Path(os.environ['GVCS_ICONIC_WEB'])
expected=json.loads((root/'machine-placement-expected.json').read_text())
doc=App.openDocument(str(root/'machine-placement-fixture.FCStd'))
doc.recompute()
checks=[]
def bounds(s):
    b=s.BoundBox
    return [b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax]
def centroid(s):
    result=App.Vector(0,0,0)
    for solid in s.Solids: result=result+solid.CenterOfMass*solid.Volume
    return result/s.Volume
for item in expected['parts']:
    actual=doc.getObject(item['object_name']).Shape
    source=Part.Shape();source.read(str(web/item['brep_path']))
    placement=item['placement']
    rotation=App.Rotation(App.Vector(0,0,1),placement['rotation_deg']).multiply(App.Rotation(App.Vector(0,1,0),placement.get('rotation_y_deg',0))).multiply(App.Rotation(App.Vector(1,0,0),placement.get('rotation_x_deg',0)))
    transform=App.Placement(App.Vector(*placement['position_mm']),rotation)
    source.Placement=transform.multiply(source.Placement)
    delta=max(abs(a-b) for a,b in zip(bounds(actual),bounds(source)))
    cdelta=(centroid(actual)-centroid(source)).Length
    vdelta=abs(actual.Volume-source.Volume)
    check={'object':item['object_name'],'entry':item['entry_id'],'bbox_delta_mm':delta,'centroid_delta_mm':cdelta,'volume_delta_mm3':vdelta,'valid':actual.isValid(),'closed':actual.isClosed(),'solid_count':len(actual.Solids)}
    check['passed']=bool(check['valid'] and check['closed'] and len(actual.Solids)==len(source.Solids) and delta<1e-5 and cdelta<1e-5 and vdelta<max(1e-5,source.Volume*1e-9))
    checks.append(check)
report={'passed':all(c['passed'] for c in checks),'objects':len(checks),'freecad_version':App.Version(),'fixture_sha256':hashlib.sha256((root/'machine-placement-fixture.FCStd').read_bytes()).hexdigest(),'expected_sha256':hashlib.sha256((root/'machine-placement-expected.json').read_bytes()).hexdigest(),'checks':checks}
(root/'browser-freecad-parity.json').write_text(json.dumps(report,indent=2)+'\n')
print('BROWSER_PARITY',report['passed'],'objects',len(checks),'failures',sum(not c['passed'] for c in checks),'max_bbox_delta_mm',max(c['bbox_delta_mm'] for c in checks))
App.closeDocument(doc.Name)
if not report['passed']: raise RuntimeError('Browser export placement parity failed')
