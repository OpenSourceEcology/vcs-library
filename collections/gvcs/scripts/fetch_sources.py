"""Fetch explicit public OSE wiki source files through its private mirror.

The remote script uses anonymous read APIs only. Artifact names are fixed by
this manifest, never executed. Source revisions are mirror-local identities.
"""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
REMOTE = r'''
import hashlib,json,time,urllib.parse,urllib.request
from pathlib import Path
root=Path('/home/cct/code/work/gvcs-2026-09-06/sources')
root.mkdir(parents=True,exist_ok=True)
base='http://127.0.0.1:8088'
headers={'Host':'wiki.opensourceecology.org','User-Agent':'OSE-GVCS-library/0.1'}
def query(**params):
    req=urllib.request.Request(base+'/api.php?'+urllib.parse.urlencode(dict(format='json',**params)),headers=headers)
    with urllib.request.urlopen(req,timeout=45) as f: result=json.load(f)
    if 'error' in result: raise RuntimeError(result['error'])
    return result
files={
 'File:Universal8mmaxis.zip':'universal-8mm-axis.zip',
 'File:Idlerspacer.fcstd':'axis-idler-spacer.FCStd',
 'File:Universal axis carriage side.fcstd':'axis-carriage.FCStd',
 'File:Universal axis idler side.fcstd':'axis-idler-side.FCStd',
 'File:Drawerguideassy.FCStd':'ceb-drawer-guide.FCStd',
 'File:PC1708 Master.fcstd':'power-cube-1708.FCStd',
 'File:Power Cube v17.10.fcstd':'power-cube-1710.FCStd',
 'File:Powercubelibrary.fcstd':'power-cube-library.FCStd',
 'File:Power Cube VII BOM.pdf':'power-cube-vii-bom.pdf',
 'File:Topholder.fcstd':'axis-2007-top-holder.FCStd',
 'File:Newidler.fcstd':'axis-2007-idler.FCStd',
 'File:Simplified carriage side.fcstd':'axis-2007-carriage.FCStd',
}
out={'source_wiki':'nimo-blk-ose:wiki.opensourceecology.org','fetched_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'files':[]}
out['rightsinfo']=query(action='query',meta='siteinfo',siprop='rightsinfo')
for title,name in files.items():
    result=query(action='query',titles=title,prop='imageinfo|revisions',rvprop='ids|timestamp|content',rvslots='main',iiprop='url|size|sha1|timestamp|user|extmetadata')
    page=next(iter(result['query']['pages'].values()))
    record={'requested_title':title,'local_filename':name,'page':page}
    info=(page.get('imageinfo') or [{}])[0]
    if not info.get('url'): record['status']='missing'
    elif info['size']>40_000_000: record['status']='over_size_limit'
    else:
        parsed=urllib.parse.urlsplit(info['url'])
        if parsed.hostname!='wiki.opensourceecology.org' or not parsed.path.startswith('/images/'):
            raise ValueError('Unexpected file location')
        req=urllib.request.Request(base+parsed.path,headers=headers)
        with urllib.request.urlopen(req,timeout=90) as f: data=f.read(40_000_001)
        sha1=hashlib.sha1(data).hexdigest()
        if len(data)!=info['size'] or sha1!=info['sha1']: raise ValueError('Asset integrity mismatch: '+title)
        (root/name).write_bytes(data)
        record.update(status='downloaded',sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))
    out['files'].append(record)
    time.sleep(.2)
titles=['Universal CNC Axis','Universal Axis v20.07 3D CAD','Power Cube Library','Power Cube v17.08','Power Cube v17.10','Power Cube VII','CEB Press 6']
out['pages']=query(action='query',titles='|'.join(titles),prop='revisions',redirects=1,rvprop='ids|timestamp|user|content',rvslots='main')
(root/'source-manifest.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps({'files':[{k:v for k,v in i.items() if k!='page'} for i in out['files']],'rightsinfo':out['rightsinfo']}))
'''
if __name__=='__main__':
    r=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','cct@nimo-blk-ose','python3 -'],input=REMOTE,text=True,capture_output=True,timeout=360,check=True)
    print(r.stdout)
    subprocess.run(['rsync','-a','cct@nimo-blk-ose:/home/cct/code/work/gvcs-2026-09-06/sources/',str(ROOT/'upstream/ose-wiki')+'/'],check=True)
