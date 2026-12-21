"""Run with FreeCAD's Python; inspect geometry and saved visibility, no macros."""
import hashlib
import json
import os
import sys
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import FreeCAD as App

sys.path.insert(0,str(Path(__file__).resolve().parent))
from batch_data import ROOT, load_batches
from fetch_sources import write_atomic

def inspect(root, sources):
    records=[]
    for filename,spec in sorted(sources.items()):
        if not spec['geometry_selection']:
            continue
        path=root/filename
        rec={'filename':path.name,'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'objects':[]}
        if rec['source_sha256']!=spec['sha256']:
            raise ValueError('Batch/source hash mismatch: '+filename)
        visibility={}
        with zipfile.ZipFile(path) as z:
            if 'GuiDocument.xml' in z.namelist():
                xml=ET.fromstring(z.read('GuiDocument.xml'))
                for vp in xml.findall('.//ViewProvider'):
                    el=vp.find(".//Property[@name='Visibility']/Bool")
                    if el is not None:
                        visibility[vp.attrib['name']]=el.attrib.get('value')=='true'
        doc=App.openDocument(str(path))
        try:
            for obj in doc.Objects:
                shape=getattr(obj,'Shape',None)
                item={'name':obj.Name,'label':obj.Label,'type':obj.TypeId,'visible':visibility.get(obj.Name,True),'parents':[o.Name for o in obj.InList],'children':[o.Name for o in obj.OutList]}
                if shape is not None and not shape.isNull():
                    b=shape.BoundBox
                    item.update(valid=shape.isValid(),closed=shape.isClosed(),solids=len(shape.Solids),volume_mm3=shape.Volume,bbox_mm=[b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax])
                rec['objects'].append(item)
        finally:
            App.closeDocument(doc.Name)
        records.append(rec)
    write_atomic(root/'geometry-inspection.json', (json.dumps(records,indent=2)+'\n').encode())
    print('INSPECTION_COMPLETE',[(r['filename'],len(r['objects']),r.get('error')) for r in records])


def main():
    root=Path(os.environ.get('GVCS_SOURCE_DIR', ROOT/'upstream/ose-wiki'))
    _,sources,_,_=load_batches()
    inspect(root,sources)


if __name__=='__main__' or os.environ.get('GVCS_IMPORT_STEP')=='inspect':
    main()
