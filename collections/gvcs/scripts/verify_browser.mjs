// Install Playwright separately and set PLAYWRIGHT_MODULE to override its module path.
import assert from 'node:assert/strict';
import { mkdir, writeFile, readFile } from 'node:fs/promises';
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const receiptPath = process.env.GVCS_BUILD_RECEIPT || new URL('../reports/build-receipt.json', import.meta.url);
const receipt = JSON.parse(await readFile(receiptPath, 'utf8'));
assert.equal(receipt.status, 'passed', 'Expected a passing GVCS build receipt');
assert.match(receipt.build_id, /^[0-9a-f]{16}$/);
const releasePath = `assets/gvcs/releases/${receipt.build_id}/`;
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
assert.deepEqual(catalog.entries.map(entry => entry.id).sort(), [...receipt.entries].sort(),
  'Served entries differ from the build receipt');
for (const entry of catalog.entries) {
  assert.ok(entry.parts.length, `${entry.id} has no assets`);
  for (const part of entry.parts) {
    for (const asset of [part.mesh, part.brep]) {
      const url = new URL(asset, base);
      assert.equal(url.origin, new URL(base).origin, `Unexpected asset origin for ${entry.id}`);
      assert.ok(url.pathname.startsWith(`/${releasePath}`), `Wrong asset release for ${entry.id}`);
    }
  }
  assert.equal(entry.validation.assembly_review,
    receipt.output_validation[entry.id] === 'review_required' ? 'required' : 'not_required',
    `Served review status differs from the receipt for ${entry.id}`);
}
await page.waitForFunction(
  count => document.querySelector('#catalog-status').textContent.startsWith(`${count} source entries`),
  receipt.entries.length,
);
const checkedEntries = [];
const largeEntry = 'soil_mixer_hammer_mill';
const reviewEntry = receipt.entries.find(id =>
  ![largeEntry, 'power_cube_1708', 'ceb_drawer_guide'].includes(id) &&
  receipt.output_validation[id] === 'review_required');
assert.ok(reviewEntry, 'The receipt must include a new entry marked for review');
for (const id of [largeEntry, reviewEntry]) {
  const entry = catalog.entries.find(item => item.id === id);
  assert.ok(entry, `Missing browser test entry ${id}`);
  await page.locator('#new-workspace').click();
  await page.locator('#catalog-filter').fill(id);
  const card = page.locator('#catalog-list button').filter({
    has: page.getByText(`Place ${entry.title}`, { exact: true }),
  });
  if (receipt.output_validation[id] === 'review_required') {
    await card.getByText('Source intersections need review', { exact: true }).waitFor();
  }
  await card.click();
  await page.waitForFunction(count => document.querySelectorAll('#component-list .component-row').length === count,
    entry.parts.length);
  await page.locator('#viewport[data-preview-state="ready"][data-rendered-instances="1"]').waitFor({ timeout: 60000 });
  assert.equal(await page.locator('#empty-state').isVisible(), false);
  checkedEntries.push({ id, component_rows: entry.parts.length, review: entry.validation.assembly_review });
}
await page.locator('#catalog-filter').fill('');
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
const report={passed:errors.length===0&&external.length===0&&!overflow,build_id:receipt.build_id,preview_url:base,browser_version:browser.version(),checked_at:new Date().toISOString(),checks,checked_entries:checkedEntries,errors,external_requests:external,canvas_fills_viewport:true,all_demos_rendered:true,loaded_demos_hide_empty_state:true,save_load_transform:true,invalid_load_preserves_workspace:true,undo_redo:true,xyz_rotation:true,exports:['JSON','component CSV','FreeCAD'],mobile_horizontal_overflow:overflow};
await writeFile(`${output}/browser-checks.json`,JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(report));
if(!report.passed||report.mobile_horizontal_overflow)process.exitCode=1;
} finally { await browser.close(); }
