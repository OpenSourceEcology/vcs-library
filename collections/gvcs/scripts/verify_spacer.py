"""FreeCAD verification: compare reconstructed spacer to pinned source shape."""
import json
import hashlib
import os
from pathlib import Path
import sys

import FreeCAD as App
import Part

root=Path(os.environ['GVCS_LIBRARY_ROOT'])
sys.path.insert(0,str(root))
from gvcs_geometry import checked_source, compile_spacer
namespace={}
exec((root/'library/parts/axis_idler_spacer/schema.py').read_text(),{'__builtins__':{}},namespace)
schema=namespace['SCHEMA']
doc=App.newDocument('SpacerVerification')
obj=compile_spacer(schema,doc)[0]
doc.recompute()
source=Part.Shape()
source_part=schema['source_parts'][0]
source_path=checked_source(source_part['file'],source_part['sha256'])
source.read(str(source_path))
shape=obj.Shape
result={'source_brep_sha256':hashlib.sha256(source_path.read_bytes()).hexdigest(),'parameters':{key:schema[key] for key in ['outer_diameter_in','inner_diameter_in','thickness_in']},'valid':shape.isValid(),'closed':shape.isClosed(),'solids':len(shape.Solids),'source_valid':source.isValid(),'source_closed':source.isClosed(),'source_solids':len(source.Solids),'volume_mm3':shape.Volume,'source_volume_mm3':source.Volume,'symmetric_difference_mm3':shape.cut(source).Volume+source.cut(shape).Volume}
result['passed']=bool(result['valid'] and result['closed'] and result['solids']==1 and result['source_valid'] and result['source_closed'] and result['source_solids']==1 and result['symmetric_difference_mm3']<1e-6)
out=root/'reports';out.mkdir(exist_ok=True)
(out/'spacer-source-parity.json').write_text(json.dumps(result,indent=2)+'\n')
print('SPACER_PARITY',json.dumps(result))
App.closeDocument(doc.Name)
if not result['passed']: raise RuntimeError('Spacer geometry differs from source')
