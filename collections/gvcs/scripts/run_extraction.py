"""Run three bounded local-model jobs using the sibling WikiBot checkout.

Run on nimo after provisioning the documented workspace. Set GVCS_WORK_ROOT
to relocate it. Each job gets one explicit versioned page and one model call.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

root=Path(os.environ.get('GVCS_WORK_ROOT','/home/cct/code/work/gvcs-2026-09-06'))
library=root/'gvcs-library'
wiki='nimo-blk-ose:wiki.opensourceecology.org'
store=library/'evidence/store'
out=library/'evidence/extractions';out.mkdir(parents=True,exist_ok=True)
base=[sys.executable,'-m','ose_agent.cli']
jobs=[('axis','Universal Axis v20.07 3D CAD','v20.07','Universal Axis carriage and idler CAD references'),('power-cube-1708','Power Cube v17.08','v17.08','Frame components and hydraulic fitting sizes'),('ceb-drawer','CEB Press 6','CEB Press 6 drawer guide update','Drawer guide design changes and source CAD')]
results=[]
for bundle,title,variant,component in jobs:
    imported=subprocess.run(base+['cad-import','--bundle',str(library/'evidence/bundles'/f'{bundle}.json'),'--source-wiki',wiki,'--store',str(store)],cwd=root/'wikibot',capture_output=True,text=True,check=True)
    snapshot=imported.stdout.split('snapshot=',1)[1].split()[0]
    cmd=base+['cad-extract','--store',str(store),'--source-wiki',wiki,'--snapshot',snapshot,'--variant',variant,'--page',title,'--component',component,'--output',str(out/f'{bundle}.json'),'--llm-url','http://127.0.0.1:8002/v1','--model','Qwen3.8-Flash-Next-UD-Q3_K_XL','--max-llm-calls','1']
    result=subprocess.run(cmd,cwd=root/'wikibot',capture_output=True,text=True,timeout=240)
    receipt={'bundle':bundle,'snapshot':snapshot,'exit_code':result.returncode,'stdout':result.stdout,'stderr':result.stderr}
    results.append(receipt)
    print(json.dumps(receipt),flush=True)
    (out/'run-receipt.json').write_text(json.dumps(results,indent=2)+'\n')
if any(result['exit_code'] for result in results):
    raise SystemExit('One or more extraction jobs failed; inspect run-receipt.json')
