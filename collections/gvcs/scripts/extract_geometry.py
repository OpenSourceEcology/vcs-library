"""FreeCAD worker: retain source geometry without rebuilding legacy addons.

Uses stored source shapes and saved visibility. Never recomputes the imported
documents. Imported shapes remain fixed geometry, not new parametric designs.
"""
import hashlib
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile
import math

import FreeCAD as App

root=Path(os.environ.get('GVCS_SOURCE_DIR','/home/cct/code/work/gvcs-2026-09-06/sources'))
out=root/'geometry'
out.mkdir(exist_ok=True)
inspection=json.loads((root/'geometry-inspection.json').read_text())
records=[]

def shape_equivalent(left,right):
    if len(left.Solids)!=len(right.Solids): return False
    if not math.isclose(left.Volume,right.Volume,rel_tol=1e-10,abs_tol=1e-6): return False
    lb=left.BoundBox;rb=right.BoundBox
    bounds=lambda b:(b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax)
    if any(not math.isclose(a,b,rel_tol=0,abs_tol=1e-6) for a,b in zip(bounds(lb),bounds(rb))): return False
    if left.isSame(right): return True
    tolerance=max(1e-6,left.Volume*1e-10)
    return left.cut(right).Volume+right.cut(left).Volume<=tolerance

def attributed_compound_children(obj,children,links):
    """Return children with labels only when geometry proves a unique link."""
    linked_shapes=[]
    for link in links:
        linked=link.Shape.copy()
        linked.Placement=obj.Placement.multiply(linked.Placement)
        linked_shapes.append(linked)
    candidates=[]
    for child in children:
        candidates.append([i for i,linked in enumerate(linked_shapes) if shape_equivalent(child,linked)])
    link_use={i:sum(i in choices for choices in candidates) for i in range(len(links))}
    result=[]
    for index,(child,choices) in enumerate(zip(children,candidates),1):
        if len(choices)==1 and link_use[choices[0]]==1:
            link=links[choices[0]]
            result.append((child.copy(),link.Label,f'{obj.Name}/{link.Name}','verified_link_geometry'))
        else:
            result.append((child.copy(),f'Component {index}',f'{obj.Name}/child_{index:03d}','uncertain_link_attribution'))
    return result

for inspected in inspection:
    path=root/inspected['filename']
    entry_id=path.stem
    source_sha256=hashlib.sha256(path.read_bytes()).hexdigest()
    if inspected.get('source_sha256')!=source_sha256:
        raise ValueError('Inspection/source hash mismatch: '+path.name)
    doc=App.openDocument(str(path))
    try:
        record={'source_file':path.name,'source_sha256':source_sha256,'parts':[]}
        with zipfile.ZipFile(path) as z:
            xml=ET.fromstring(z.read('Document.xml'))
            for prop in ['License','LicenseURL','CreatedBy','LastModifiedBy']:
                node=xml.find("./Properties/Property[@name='%s']/String" % prop)
                record[prop]=node.attrib.get('value') if node is not None else None
        shapes=[]
        for saved in inspected['objects']:
            if not saved['visible'] or not saved.get('solids'): continue
            obj=doc.getObject(saved['name'])
            shape=obj.Shape
            # A visible source compound's direct child shapes carry its full
            # placement. Link labels are accepted only after geometric matching.
            links=getattr(obj,'Links',[])
            children=shape.childShapes() if obj.TypeId=='Part::Compound' else []
            if links and len(children)==len(links) and all(c.Solids for c in children):
                shapes.extend(attributed_compound_children(obj,children,links))
            else: shapes.append((shape.copy(),obj.Label,obj.Name,'source_object'))
        if not shapes: raise ValueError('No visible solids')
        for shape,label,source_object,attribution in shapes:
            if not shape.isValid() or not shape.isClosed() or shape.Volume<=0:
                raise ValueError('Invalid source shape '+source_object)
        bbox=shapes[0][0].BoundBox
        for shape,_,_,_ in shapes[1:]: bbox.add(shape.BoundBox)
        record['source_bbox_mm']=[bbox.XMin,bbox.YMin,bbox.ZMin,bbox.XMax,bbox.YMax,bbox.ZMax]
        record['bounds_mm']=[bbox.XLength,bbox.YLength,bbox.ZLength]
        folder=out/entry_id
        folder.mkdir(exist_ok=True)
        for index,(shape,label,source_object,attribution) in enumerate(shapes):
            shape.translate(App.Vector(-bbox.XMin,-bbox.YMin,-bbox.ZMin))
            name=f'part_{index+1:03d}'
            file=folder/(name+'.brp')
            shape.exportBrep(str(file))
            record['parts'].append({'id':name,'label':label,'source_object':source_object,'source_object_attribution':attribution,'file':file.relative_to(root).as_posix(),'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'volume_mm3':shape.Volume,'solid_count':len(shape.Solids)})
        records.append(record)
    finally: App.closeDocument(doc.Name)
(root/'geometry-manifest.json').write_text(json.dumps(records,indent=2)+'\n')
print('EXTRACTED',[(r['source_file'],len(r['parts']),r['bounds_mm']) for r in records])
