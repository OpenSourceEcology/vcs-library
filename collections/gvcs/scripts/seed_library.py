"""Generate explicit, reviewable entry contracts from pinned source manifests.

No guessed mechanics: imported entries retain fixed geometry. The spacer's
three parameters are read from the original FreeCAD sketch/pad XML.
"""
import argparse
from collections import Counter
import json
import pprint
import xml.etree.ElementTree as ET
from urllib.parse import quote
import zipfile
import hashlib

import yaml

if __package__:
    from .batch_data import LAYERS, OVERLAP_TOLERANCE_IN3, ROOT, load_batches, local_filename
    from .fetch_sources import WIKI, write_atomic
else:
    from batch_data import LAYERS, OVERLAP_TOLERANCE_IN3, ROOT, load_batches, local_filename
    from fetch_sources import WIKI, write_atomic


def literal_pattern(label):
    return ''.join(f'[{char}]' if char in '*?[' else char for char in label)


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

def seed(root, source_root, *, batch=None):
    entries, _, _, bundles = load_batches(root / 'import', batch=batch)
    legacy_entries, _, _, legacy_bundles = load_batches(batch='batch-0')
    # Preserve the archived provenance in the original contracts after a fresh fetch.
    legacy_wiki = json.loads((ROOT / 'evidence/bundles/axis.json').read_text())['source_wiki']
    manifest=json.loads((source_root/'source-manifest.json').read_text())
    geometry={r['source_file']:r for r in json.loads((source_root/'geometry-manifest.json').read_text())}
    files={r['local_filename']:r for r in manifest['files']}
    page_query=manifest['pages']['query']
    pages={p['title']:p for p in page_query['pages'].values() if p.get('revisions')}
    for alias in reversed(page_query.get('normalized', []) + page_query.get('redirects', [])):
        if alias['to'] in pages:
            pages[alias['from']]=pages[alias['to']]
    for eid,entry in entries.items():
        filename=local_filename(entry)
        page_title=entry['wiki_page']
        if filename not in geometry or filename not in files:
            raise ValueError('Missing fetched or extracted source: '+filename)
        if page_title not in pages:
            raise ValueError('Missing source page revision: '+page_title)
        if files[filename].get('sha256')!=entry['sha256']:
            raise ValueError('Batch/source manifest hash mismatch: '+filename)
        checked_manifest_source(source_root,files[filename],geometry[filename])
    for eid,entry in entries.items():
        layer=entry['layer']
        filename=local_filename(entry)
        page_title=entry['wiki_page']
        source=files[filename]; geo=geometry[filename]; page=pages[page_title]; rev=page['revisions'][0]
        reconstruct=entry['geometry_mode']=='parametric_reconstruction'
        directory=root/'library'/LAYERS[layer]/eid
        directory.mkdir(parents=True,exist_ok=True)
        source_parts=[]
        overlap_by_object={}
        for part in geo['parts']:
            source_part=part.copy()
            overlap=source_part.pop('source_object_overlap',None)
            if overlap is not None:
                overlap_by_object[overlap['source_object']]=overlap
            source_part['file']='upstream/ose-wiki/'+part['file']
            source_parts.append(source_part)
        schema={'schema_name':eid,'document_name':eid,'units':'in','source_parts':source_parts}
        if reconstruct:
            with zipfile.ZipFile(source_root/filename) as z:
                doc=ET.fromstring(z.read('Document.xml'))
                radii=sorted(float(c.attrib['Radius']) for c in doc.findall("./ObjectData/Object[@name='Sketch']//Circle"))
                length=float(doc.find("./ObjectData/Object[@name='Pad']/Properties/Property[@name='Length']/Float").attrib['value'])
            schema.update(outer_diameter_in=2*radii[1]/25.4,inner_diameter_in=2*radii[0]/25.4,thickness_in=length/25.4)
        info=source['page']['imageinfo'][0]
        meta={'id':eid,'layer':layer,'title':entry['title'],'owner':'OSE machine library maintainers (unassigned)','license':'LicenseRef-OSE-Source-Review','version':'0.1.0','status':'wip','family':entry['family'],'variant':entry['variant'],'description':entry['why'],
              'provenance':{'author':'Original CAD author unspecified; wiki upload by '+info['user'],'source':'https://wiki.opensourceecology.org/wiki/'+quote(page_title.replace(' ','_'), safe=''),'source_wiki':legacy_wiki if eid in legacy_entries else WIKI,'source_revision':rev['revid'],'source_timestamp':rev['timestamp'],'original_filename':'ose-wiki/'+filename,'source_sha256':source['sha256'],'file_page':source['page']['title'],'file_timestamp':info['timestamp'],'uploader':info['user'],'site_license':manifest['rightsinfo']['query']['rightsinfo']['text'],'embedded_license':geo.get('License'),'license_review':'pending; site notice and embedded file metadata retained without resolving their relationship'},
              'geometry_mode':entry['geometry_mode'],'engineering_status':'unreviewed','slots':{'icon':None,'fab_drawing':None,'bom':None,'cheatsheet':None}}
        if entry['risk']:
            meta['review_notes']=entry['risk']
        bounds=geo['bounds_mm']
        expect={'envelope':{'bbox_in':{axis:[0,b/25.4] for axis,b in zip('xyz',bounds)},'tolerance_in':0.00001},'solids':{'min_count':1 if reconstruct else len(geo['parts'])},'overlap':{'tolerance_in3':OVERLAP_TOLERANCE_IN3},'params':[]}
        if reconstruct:
            expect['solids']['roles']=[{'pattern':'Idler spacer','count':1}]
            # No invented design range. The compiler checks positive finite
            # values and inner<outer; this expectation pins the source demo.
        else:
            labels=Counter(p['label'] for p in geo['parts'])
            expect['solids']['roles']=[{'pattern':literal_pattern(label),'count':count} for label,count in labels.items()]
        (directory/'schema.py').write_text('"""Pinned OSE source geometry; generated by scripts/seed_library.py."""\nSCHEMA = '+pprint.pformat(schema,sort_dicts=False,width=110)+'\n')
        (directory/'meta.yaml').write_text(yaml.safe_dump(meta,sort_keys=False,allow_unicode=True), encoding='utf-8')
        (directory/'expect.yaml').write_text(yaml.safe_dump(expect,sort_keys=False))
        function='compile_spacer' if reconstruct else 'compile_source'
        (directory/'compiler.py').write_text(f'from gvcs_geometry import {function}\n\ndef compile(schema, doc):\n    return {function}(schema, doc)\n')
        overlap_path=directory/'source-overlap.json'
        if geo['parts'] and all('source_object_overlap' in part for part in geo['parts']):
            audit={'source_sha256':entry['sha256'],'objects':list(overlap_by_object.values())}
            write_atomic(overlap_path,(json.dumps(audit,indent=2)+'\n').encode())
        else:
            overlap_path.unlink(missing_ok=True)
    bundle_dir=root/'evidence/bundles';bundle_dir.mkdir(parents=True,exist_ok=True)
    for name,titles in bundles.items():
        bundle={'source_wiki':legacy_wiki if name in legacy_bundles else WIKI,'pages':[]}
        for title in titles:
            page=pages[title];rev=page['revisions'][0]
            bundle['pages'].append({'title':title,'text':rev['slots']['main']['*'],'revid':rev['revid'],'timestamp':rev['timestamp']})
        (bundle_dir/(name+'.json')).write_text(json.dumps(bundle,indent=2)+'\n')
    print('Seeded',len(entries),'entries and',len(bundles),'evidence bundles')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', help='Seed just one manifest, for example batch-0')
    args=parser.parse_args()
    seed(ROOT, ROOT/'upstream/ose-wiki', batch=args.batch)


if __name__=='__main__':
    main()
