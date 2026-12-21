"""FreeCAD worker: retain source geometry without rebuilding legacy addons.

Uses stored source shapes and saved visibility. Never recomputes the imported
documents. Imported shapes remain fixed geometry, not new parametric designs.
"""
from collections import Counter
import hashlib
from itertools import combinations
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile
import math
import sys
import tempfile

if __package__:
    from .batch_data import OVERLAP_TOLERANCE_IN3, ROOT, load_batches
    from .fetch_sources import write_atomic
else:
    # FreeCAD's embedded interpreter needs an explicit sibling import path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from batch_data import OVERLAP_TOLERANCE_IN3, ROOT, load_batches
    from fetch_sources import write_atomic


def source_object_overlap(shape, name):
    solids = [(solid, solid.BoundBox) for solid in shape.Solids]
    intersecting_pairs = 0
    max_common_volume = 0.0
    for (left, left_box), (right, right_box) in combinations(solids, 2):
        if not all(
            min(getattr(left_box, axis + 'Max'), getattr(right_box, axis + 'Max'))
            > max(getattr(left_box, axis + 'Min'), getattr(right_box, axis + 'Min'))
            for axis in 'XYZ'
        ):
            continue
        volume = left.common(right).Volume
        if not math.isfinite(volume) or volume < 0:
            raise ValueError('Invalid common volume in ' + name)
        max_common_volume = max(max_common_volume, volume)
        if volume / 25.4**3 > OVERLAP_TOLERANCE_IN3:
            intersecting_pairs += 1
    return {
        'source_object': name,
        'solid_count': len(solids),
        'intersecting_pairs': intersecting_pairs,
        'max_common_volume_mm3': max_common_volume,
    }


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

def reviewed_objects(directory):
    """Use reviewed object selections only for the exact inspected source bytes."""
    result={}
    for path in sorted(directory.glob('batch-*-inspection.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            record=json.loads(line)
            names={obj['name'] for obj in record['objects']
                   if obj['visible'] and obj['top'] and obj.get('solids')}
            previous=result.setdefault(record['sha256'],names)
            if previous!=names:
                raise ValueError('Conflicting reviewed object selections for '+record['sha256'])
    return result


def extract(root, sources, staging, reviewed):
    import FreeCAD as App

    inspection={row['filename']:row for row in json.loads((root/'geometry-inspection.json').read_text())}
    records=[]
    for filename,spec in sorted(sources.items()):
        selection=spec['geometry_selection']
        if not selection:
            continue
        inspected=inspection[filename]
        path=root/filename
        source_sha256=hashlib.sha256(path.read_bytes()).hexdigest()
        if inspected.get('source_sha256')!=source_sha256 or spec['sha256']!=source_sha256:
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
            overlaps={}
            selected=set()
            reviewed_names=reviewed.get(source_sha256) if selection=='visible_top' else None
            for saved in inspected['objects']:
                if not saved['visible'] or not saved.get('solids'):
                    continue
                if reviewed_names is not None:
                    if saved['name'] not in reviewed_names:
                        continue
                elif selection=='visible_top' and saved['parents']:
                    continue
                selected.add(saved['name'])
                obj=doc.getObject(saved['name'])
                shape=obj.Shape
                overlaps[obj.Name]=source_object_overlap(shape,obj.Name)
                # A visible source compound's direct child shapes carry its full
                # placement. Link labels are accepted only after geometric matching.
                links=getattr(obj,'Links',[])
                children=shape.childShapes() if obj.TypeId=='Part::Compound' else []
                if links and len(children)==len(links) and all(c.Solids for c in children):
                    shapes.extend(attributed_compound_children(obj,children,links))
                else: shapes.append((shape.copy(),obj.Label,obj.Name,'source_object'))
            if reviewed_names is not None and selected!=reviewed_names:
                raise ValueError('Reviewed solid objects are absent or hidden: '+filename)
            if not shapes:
                raise ValueError('No selected visible solids: '+filename)
            total_solids=sum(len(shape.Solids) for shape,_,_,_ in shapes)
            if 'solids' in spec and total_solids!=spec['solids']:
                raise ValueError(f'{filename}: selected {total_solids} solids, expected {spec["solids"]}')
            for shape,label,source_object,attribution in shapes:
                if not shape.isValid() or not shape.isClosed() or shape.Volume<=0:
                    raise ValueError(f'{filename}: invalid source shape {source_object}')
            bbox=shapes[0][0].BoundBox
            for shape,_,_,_ in shapes[1:]: bbox.add(shape.BoundBox)
            record['source_bbox_mm']=[bbox.XMin,bbox.YMin,bbox.ZMin,bbox.XMax,bbox.YMax,bbox.ZMax]
            record['bounds_mm']=[bbox.XLength,bbox.YLength,bbox.ZLength]
            folder=staging/'geometry'/path.stem
            folder.mkdir(parents=True,exist_ok=True)
            labels=Counter(label for _,label,_,_ in shapes)
            used_labels=set(labels)
            for index,(shape,label,source_object,attribution) in enumerate(shapes):
                shape.translate(App.Vector(-bbox.XMin,-bbox.YMin,-bbox.ZMin))
                name=f'part_{index+1:03d}'
                file=folder/(name+'.brp')
                shape.exportBrep(str(file))
                part={'id':name,'label':label,'source_object':source_object,'source_object_attribution':attribution,'file':file.relative_to(staging).as_posix(),'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'volume_mm3':shape.Volume,'solid_count':len(shape.Solids)}
                part['source_object_overlap']=overlaps[source_object.split('/',1)[0]]
                # The overlap validator keys live shapes by label.
                if labels[label]>1 or not label:
                    unique=f'{label} ({name})'.strip()
                    while unique in used_labels:
                        unique+='_'+name
                    used_labels.add(unique)
                    part.update(label=unique,source_label=label)
                record['parts'].append(part)
            records.append(record)
        finally: App.closeDocument(doc.Name)
    for record in records:
        for part in record['parts']:
            file=part['file']
            target=root/file
            target.parent.mkdir(parents=True,exist_ok=True)
            (staging/file).replace(target)
    write_atomic(root/'geometry-manifest.json', (json.dumps(records,indent=2)+'\n').encode())
    print('EXTRACTED',[(r['source_file'],len(r['parts']),r['bounds_mm']) for r in records])


def main():
    root=Path(os.environ.get('GVCS_SOURCE_DIR', ROOT/'upstream/ose-wiki'))
    _,sources,_,_=load_batches()
    with tempfile.TemporaryDirectory(dir=root) as staging:
        extract(root,sources,Path(staging),reviewed_objects(ROOT/'import'))


if __name__=='__main__' or os.environ.get('GVCS_IMPORT_STEP')=='extract':
    main()
