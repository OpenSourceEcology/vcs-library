// Install Playwright separately; pass its module path when not on Node's search path.
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
import { mkdir, writeFile, readFile } from 'node:fs/promises';
const output=process.env.GVCS_BROWSER_OUTPUT || new URL('../reports/browser', import.meta.url).pathname;
const base=process.env.GVCS_PREVIEW_URL || 'http://127.0.0.1:18765';
const hostname=new URL(base).hostname;
await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH,args:['--enable-webgl','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const page=await browser.newPage({viewport:{width:1500,height:980},acceptDownloads:true});
const errors=[],requests=[];
page.on('pageerror',e=>errors.push(e.message));
page.on('request',r=>requests.push(r.url()));
await page.route('**/*',route=>new URL(route.request().url()).hostname===hostname?route.continue():route.abort());
try {
const catalogResponse = page.waitForResponse(`${base}/data/gvcs-machines.json`);
await page.goto(`${base}/machines.html`);
const catalog = await (await catalogResponse).json();
await page.waitForFunction(
  count => document.querySelector('#catalog-status').textContent.startsWith(`${count} source entries`),
  catalog.entries.length,
);
const checks=[];
for(const [name,stem,count] of [['Universal Axis parts','axis',4],['Power Cube v17.08','power-cube',22],['CEB Press drawer guide','ceb',70],['Parametric idler spacer','spacer',1]]){
  await page.locator('#demo-list button').filter({has:page.locator('.card-title',{hasText:name})}).click();
  await page.waitForFunction(n=>document.querySelectorAll('#component-list .component-row').length===n,count);
  await page.waitForFunction(()=>document.querySelector('#viewport').dataset.previewState==='ready',{},{timeout:60000});
  await page.waitForTimeout(150);
  if(await page.locator('#empty-state').isVisible())throw new Error('Loaded demo shows empty state');
  const fills=await page.evaluate(()=>{const canvas=document.querySelector('#viewport canvas').getBoundingClientRect(), panel=document.querySelector('.viewport-panel').getBoundingClientRect();return Math.abs(canvas.height-panel.height)<2&&Math.abs(canvas.width-panel.width)<2;});
  if(!fills)throw new Error('Canvas does not fill viewport');
  await page.screenshot({path:`${output}/${stem}.png`,fullPage:true});
  checks.push({demo:name,component_rows:await page.locator('#component-list .component-row').count(),message:await page.locator('#message').innerText()});
}
await page.locator('#position-x').fill('125');await page.locator('#position-y').fill('-250');await page.locator('#position-z').fill('75');await page.locator('#rotation-z').fill('73');await page.locator('#rotation-x').fill('27');await page.locator('#rotation-y').fill('-35');
await page.locator('#apply-transform').click();
await page.locator('#undo-workspace').click();
if(await page.locator('#rotation-x').inputValue()!=='0')throw new Error('Undo transform failed');
await page.locator('#redo-workspace').click();
if(await page.locator('#rotation-y').inputValue()!=='-35')throw new Error('Redo transform failed');
await page.locator('#duplicate-instance').click();
let downloaded=page.waitForEvent('download');await page.locator('#save-workspace').click();let download=await downloaded;await download.saveAs(`${output}/browser-save.json`);
const saved=JSON.parse(await readFile(`${output}/browser-save.json`,'utf8'));
if(saved.instances.length!==2||saved.instances[0].rotation_deg!==73||saved.instances[0].rotation_x_deg!==27||saved.instances[0].rotation_y_deg!==-35||saved.instances[0].position_mm[0]!==125)throw new Error('Save transform failed');
await page.locator('#new-workspace').click();
await page.locator('#load-file').setInputFiles(`${output}/browser-save.json`);
await page.waitForFunction(()=>document.querySelector('#message').textContent==='Machine workspace loaded.');
await page.locator('#load-file').setInputFiles({name:'bad.json',mimeType:'application/json',buffer:Buffer.from('{"version":1,"units":"mm","instances":{}}')});
await page.waitForFunction(()=>document.querySelector('#message').textContent.startsWith('Could not load workspace'));
downloaded=page.waitForEvent('download');await page.locator('#save-workspace').click();download=await downloaded;await download.saveAs(`${output}/browser-after-invalid.json`);
if(await readFile(`${output}/browser-save.json`,'utf8')!==await readFile(`${output}/browser-after-invalid.json`,'utf8'))throw new Error('Failed load changed live workspace');
downloaded=page.waitForEvent('download');await page.locator('#export-bom').click();download=await downloaded;await download.saveAs(`${output}/browser-component-bom.csv`);
downloaded=page.waitForEvent('download');await page.locator('#export-fcstd').click();download=await downloaded;await download.saveAs(`${output}/browser-download.FCStd`);
await page.setViewportSize({width:390,height:844});await page.screenshot({path:`${output}/mobile.png`,fullPage:true});
const external=requests.filter(x=>new URL(x).hostname!==hostname);
const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
const report={passed:errors.length===0&&external.length===0&&!overflow,preview_url:base,browser_version:browser.version(),checked_at:new Date().toISOString(),checks,errors,external_requests:external,canvas_fills_viewport:true,all_demos_rendered:true,loaded_demos_hide_empty_state:true,save_load_transform:true,invalid_load_preserves_workspace:true,undo_redo:true,xyz_rotation:true,exports:['JSON','component CSV','FreeCAD'],mobile_horizontal_overflow:overflow};
await writeFile(`${output}/browser-checks.json`,JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report));
if(!report.passed||report.mobile_horizontal_overflow)process.exitCode=1;
} finally { await browser.close(); }
