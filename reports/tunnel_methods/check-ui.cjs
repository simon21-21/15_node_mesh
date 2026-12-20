const {chromium}=require('playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:['--enable-unsafe-swiftshader']});
 try{
  const page=await browser.newPage({viewport:{width:1536,height:1000}});
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  page.on('console',m=>{if(m.type()==='error')console.error(m.text())});
  const root=path.resolve(__dirname,'../../cave_monitor/dist');
  await page.route('**/*',route=>{
   const url=new URL(route.request().url());
   const filename=path.resolve(root,'.'+url.pathname);
   return url.hostname==='localhost'&&filename.startsWith(root+path.sep)&&fs.existsSync(filename)?
    route.fulfill({path:filename}):route.fulfill({status:404,body:'{}'});
  });
  await page.goto('http://localhost/index.html');
  await page.waitForFunction(()=>window.CaveMonitor?.getDatasetState()?.frame);
  await page.evaluate(()=>window.CaveMonitor.setDatasetTime(174600));
  await page.waitForFunction(()=>window.CaveMonitor.getTheoryState().gpNodes[7]?.peakRisk>.6);
  const state=await page.evaluate(()=>window.CaveMonitor.getTheoryState());
  console.log(state.gpNodes[7],state.synergyNodes[7]);
  assert.equal(state.gpNodes[7].cellCount,39);
  assert.equal(state.gpNodes[6],undefined);
  await page.locator('#open-methods').click();
  await page.waitForSelector('#lab-replay tr:nth-child(4)');
  const dlg=page.locator('#method-dialog');
  assert.match(await dlg.innerText(),/多源互证/);
  await dlg.screenshot({path:path.join(__dirname,'comparison.png')});
  await page.locator('#lab-vibration').fill('5');
  assert.match(await dlg.innerText(),/单源待核验/);
  await page.locator('#lab-close').click();
  await page.locator('#node-grid button[data-id="7"]').click();
  await page.locator('#theory-diagnostics').scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(__dirname,'dashboard.png')});
  await page.locator('#model-max-legacy').click();
  await page.waitForFunction(()=>window.CaveMonitor.getTheoryState().fieldModel==='max_legacy');
  await page.locator('#model-gp-dst').click();
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
