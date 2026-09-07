"""Run with FreeCAD's Python; inspect geometry and saved visibility, no macros."""
import hashlib
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import FreeCAD as App

root=Path(os.environ.get('GVCS_SOURCE_DIR','/home/cct/code/work/gvcs-2026-09-06/sources'))
records=[]
for path in sorted(root.glob('*.FCStd')):
    rec={'filename':path.name,'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'objects':[]}
    try:
        visibility={}
        with zipfile.ZipFile(path) as z:
            if 'GuiDocument.xml' in z.namelist():
                xml=ET.fromstring(z.read('GuiDocument.xml'))
                for vp in xml.findall('.//ViewProvider'):
                    el=vp.find(".//Property[@name='Visibility']/Bool")
                    if el is not None: visibility[vp.attrib['name']]=el.attrib.get('value')=='true'
        doc=App.openDocument(str(path))
        for obj in doc.Objects:
            shape=getattr(obj,'Shape',None)
            item={'name':obj.Name,'label':obj.Label,'type':obj.TypeId,'visible':visibility.get(obj.Name,True),'parents':[o.Name for o in obj.InList],'children':[o.Name for o in obj.OutList]}
            if shape is not None and not shape.isNull():
                b=shape.BoundBox
                item.update(valid=shape.isValid(),closed=shape.isClosed(),solids=len(shape.Solids),volume_mm3=shape.Volume,bbox_mm=[b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax])
            rec['objects'].append(item)
        App.closeDocument(doc.Name)
    except Exception as exc: rec['error']=str(exc)
    records.append(rec)
(root/'geometry-inspection.json').write_text(json.dumps(records,indent=2)+'\n')
print('INSPECTION_COMPLETE',[(r['filename'],len(r['objects']),r.get('error')) for r in records])
