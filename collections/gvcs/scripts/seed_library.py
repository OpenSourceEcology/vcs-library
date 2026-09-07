"""Generate explicit, reviewable entry contracts from pinned source manifests.

No guessed mechanics: imported entries retain fixed geometry. The spacer's
three parameters are read from the original FreeCAD sketch/pad XML.
"""
import json
from pathlib import Path
import pprint
import sys
import xml.etree.ElementTree as ET
import zipfile
import hashlib

import yaml

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'upstream/ose-wiki'
SPECS=[
 ('axis_idler_spacer','part','axis-idler-spacer.FCStd','Universal Axis idler spacer','Universal Axis','8 mm axis source / 2017 spacer','Universal CNC Axis','Parametric spacer reconstructed from the original two circle radii and pad length.'),
 ('axis_carriage','part','axis-carriage.FCStd','Universal Axis carriage','Universal Axis','8 mm axis source','Universal CNC Axis','Fixed source carriage geometry; two solids retained in one source compound.'),
 ('axis_idler_side','part','axis-idler-side.FCStd','Universal Axis idler side','Universal Axis','8 mm axis source','Universal CNC Axis','Fixed source idler-side geometry.'),
 ('axis_2007_carriage','part','axis-2007-carriage.FCStd','Universal Axis v20.07 carriage','Universal Axis','v20.07','Universal Axis v20.07 3D CAD','Carriage components retained from the v20.07 source compound.'),
 ('axis_2007_idler','part','axis-2007-idler.FCStd','Universal Axis v20.07 idler','Universal Axis','v20.07','Universal Axis v20.07 3D CAD','Fixed source one-piece idler geometry; source contains two solids.'),
 ('axis_2007_top_holder','part','axis-2007-top-holder.FCStd','Universal Axis v20.07 top holder','Universal Axis','v20.07','Universal Axis v20.07 3D CAD','Fixed top-holder shape normalized from its source assembly coordinates.'),
 ('power_cube_1708','assembly','power-cube-1708.FCStd','Power Cube v17.08','Power Cube','v17.08','Power Cube v17.08','Original master assembly: 22 source components, containing 23 solids. Fixed source geometry; hydraulic operation is not validated.'),
 ('ceb_drawer_guide','assembly','ceb-drawer-guide.FCStd','CEB Press drawer-guide assembly','CEB Press','CEB Press 6 page / drawer-guide source','CEB Press 6','Original 70-component drawer-guide assembly. Preserves source placement and known source intersections; not a fabrication-ready press.'),
]

def checked_manifest_source(source_root,source,geometry):
    filename=source['local_filename']
    if geometry.get('source_file')!=filename:
        raise ValueError('Geometry manifest filename mismatch: '+filename)
    expected=source.get('sha256')
    if not expected or geometry.get('source_sha256')!=expected:
        raise ValueError('Source/geometry manifest hash mismatch: '+filename)
    actual=hashlib.sha256((source_root/filename).read_bytes()).hexdigest()
    if actual!=expected:
        raise ValueError('Source file hash mismatch: '+filename)
    return actual

def main():
    manifest=json.loads((SOURCE/'source-manifest.json').read_text())
    geometry={r['source_file']:r for r in json.loads((SOURCE/'geometry-manifest.json').read_text())}
    files={r['local_filename']:r for r in manifest['files']}
    pages={p['title']:p for p in manifest['pages']['query']['pages'].values()}
    for eid,layer,filename,title,family,variant,page_title,description in SPECS:
        source=files[filename]; geo=geometry[filename]; page=pages[page_title]; rev=page['revisions'][0]
        checked_manifest_source(SOURCE,source,geo)
        directory=ROOT/'library'/({'part':'parts','assembly':'assemblies'}[layer])/eid
        directory.mkdir(parents=True,exist_ok=True)
        schema={'schema_name':eid,'document_name':eid,'units':'in','source_parts':[{**p,'file':'upstream/ose-wiki/'+p['file']} for p in geo['parts']]}
        if eid=='axis_idler_spacer':
            with zipfile.ZipFile(SOURCE/filename) as z:
                doc=ET.fromstring(z.read('Document.xml'))
                radii=sorted(float(c.attrib['Radius']) for c in doc.findall("./ObjectData/Object[@name='Sketch']//Circle"))
                length=float(doc.find("./ObjectData/Object[@name='Pad']/Properties/Property[@name='Length']/Float").attrib['value'])
            schema.update(outer_diameter_in=2*radii[1]/25.4,inner_diameter_in=2*radii[0]/25.4,thickness_in=length/25.4)
        info=source['page']['imageinfo'][0]
        meta={'id':eid,'layer':layer,'title':title,'owner':'OSE machine library maintainers (unassigned)','license':'LicenseRef-OSE-Source-Review','version':'0.1.0','status':'wip','family':family,'variant':variant,'description':description,
              'provenance':{'author':'Original CAD author unspecified; wiki upload by '+info['user'],'source':'https://wiki.opensourceecology.org/wiki/'+page_title.replace(' ','_'),'source_wiki':manifest['source_wiki'],'source_revision':rev['revid'],'source_timestamp':rev['timestamp'],'original_filename':'ose-wiki/'+filename,'source_sha256':source['sha256'],'file_page':source['page']['title'],'file_timestamp':info['timestamp'],'uploader':info['user'],'site_license':manifest['rightsinfo']['query']['rightsinfo']['text'],'embedded_license':geo.get('License'),'license_review':'pending; site notice and embedded file metadata retained without resolving their relationship'},
              'geometry_mode':'parametric_reconstruction' if eid=='axis_idler_spacer' else 'fixed_source_geometry','engineering_status':'unreviewed','slots':{'icon':None,'fab_drawing':None,'bom':None,'cheatsheet':None}}
        bounds=geo['bounds_mm']
        expect={'envelope':{'bbox_in':{axis:[0,b/25.4] for axis,b in zip('xyz',bounds)},'tolerance_in':0.00001},'solids':{'min_count':1 if eid=='axis_idler_spacer' else len(geo['parts'])},'overlap':{'tolerance_in3':0.001},'params':[]}
        if eid=='axis_idler_spacer':
            expect['solids']['roles']=[{'pattern':'Idler spacer','count':1}]
            # No invented design range. The compiler checks positive finite
            # values and inner<outer; this expectation pins the source demo.
        else:
            expect['solids']['roles']=[{'pattern':p['label'],'count':sum(q['label']==p['label'] for q in geo['parts'])} for i,p in enumerate(geo['parts']) if p['label'] not in [q['label'] for q in geo['parts'][:i]]]
        (directory/'schema.py').write_text('"""Pinned OSE source geometry; generated by scripts/seed_library.py."""\nSCHEMA = '+pprint.pformat(schema,sort_dicts=False,width=110)+'\n')
        (directory/'meta.yaml').write_text(yaml.safe_dump(meta,sort_keys=False,allow_unicode=True))
        (directory/'expect.yaml').write_text(yaml.safe_dump(expect,sort_keys=False))
        function='compile_spacer' if eid=='axis_idler_spacer' else 'compile_source'
        (directory/'compiler.py').write_text(f'from gvcs_geometry import {function}\n\ndef compile(schema, doc):\n    return {function}(schema, doc)\n')
    bundle_dir=ROOT/'evidence/bundles';bundle_dir.mkdir(parents=True,exist_ok=True)
    for name,titles in {'axis':['Universal CNC Axis','Universal Axis v20.07 3D CAD'],'power-cube-1708':['Power Cube v17.08'],'ceb-drawer':['CEB Press 6']}.items():
        bundle={'source_wiki':manifest['source_wiki'],'pages':[]}
        for title in titles:
            page=pages[title];rev=page['revisions'][0]
            bundle['pages'].append({'title':title,'text':rev['slots']['main']['*'],'revid':rev['revid'],'timestamp':rev['timestamp']})
        (bundle_dir/(name+'.json')).write_text(json.dumps(bundle,indent=2)+'\n')
    print('Seeded',len(SPECS),'entries and 3 evidence bundles')

if __name__=='__main__': main()
