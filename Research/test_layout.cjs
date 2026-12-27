// Run the shipped widget in Chromium with the same postMessage handshake as the MCP host.
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const {readFileSync,mkdirSync}=require('node:fs');
const {join}=require('node:path');
const {execFileSync}=require('node:child_process');
const dir=join(process.env.RUNNER_TEMP||require('os').tmpdir(),'berean-layouts');
mkdirSync(dir,{recursive:true});
const html=readFileSync('study.html','utf8');
const fixture=JSON.parse(execFileSync('python3',['-c',`
import server,json
def pack(d):
    r=server.evidence_result(d)
    return dict(structuredContent=r.structuredContent,_meta=r.meta)
luke=server.study_passage('Luke',4,4)
judges=server.study_passage('Judges',6,14)
records=[luke['tokens'][0],server.emmaus_study('cross_refs',book='Luke',chapter=4,start=4)['entries'][0]]
settings=server.list_sources()
settings.pop('coverage',None)
print(json.dumps(dict(luke=pack(luke),judges=pack(judges),settings=pack(settings),
    guided=pack(server.show_evidence([r['citation'] for r in records],['The Greek text opens here.', 'Compare this parallel.'])),
    sources=pack(server.show_evidence([r['citation'] for r in records])))))
`],{encoding:'utf8',maxBuffer:5000000}));
(async()=>{
 const browser=await chromium.launch({executablePath:execFileSync('which',['google-chrome'],{encoding:'utf8'}).trim()});
 try{
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('https://study.test/**',route=>route.fulfill({contentType:'text/html',body:'<style>body{margin:0}iframe{display:block;border:0;width:100%;height:900px}</style><iframe></iframe>'}));
  await page.goto('https://study.test/');
  await page.evaluate(widget=>{
   const frame=document.querySelector('iframe');
   window.deliver=message=>frame.contentWindow.postMessage({jsonrpc:'2.0',...message},'*');
   window.onmessage=({data:m})=>{
    if(m.method==='ui/initialize')deliver({id:m.id,result:{protocolVersion:'2026-01-26',hostContext:{theme:'light'}}});
    if(m.method==='ui/notifications/initialized')window.connected=true;
    if(m.method==='tools/call')deliver({id:m.id,result:{structuredContent:{tokens:[],entries:[]}}});
   };
   frame.srcdoc=widget;
  },html);
  await page.waitForFunction(()=>window.connected);
  const frame=page.frames()[1];
  const show=async(key,theme)=>{
   await page.evaluate(([params,theme])=>{
    deliver({method:'ui/notifications/host-context-changed',params:{theme}});
    deliver({method:'ui/notifications/tool-result',params});
   },[fixture[key],theme]);
   await frame.waitForFunction(([key,theme])=>document.documentElement.dataset.theme===theme&&
      (key==='guided'?!document.querySelector('#walkthrough').hidden:key==='sources'?!document.querySelector('#evidence').hidden:key==='settings'?!document.querySelector('#settings').hidden:
       document.querySelector('#title').textContent.includes(key==='luke'?'Luke':'Judges')&&!document.body.classList.contains('compact')),[key,theme]);
  };
  let checks=0;
  for(const width of [320,375,390,520,660,768,1024]){
   await page.setViewportSize({width,height:900});
   for(const theme of ['light','dark']){
    const check=async name=>{
     const sizes=await frame.evaluate(()=>[document.documentElement.scrollWidth,document.body.offsetHeight,document.querySelector('#lookup').getBoundingClientRect().height]);
     assert.ok(sizes[0]<=width,JSON.stringify({width,theme,name,sizes}));
     assert.equal(sizes[2],0,name);
     if(name==='citations')assert.ok(sizes[1]<=62&&sizes[1]>=44,String(sizes));
     if(width===390||width===768)await page.screenshot({path:join(dir,width+'-'+theme+'-'+name+'.png'),clip:{x:0,y:0,width,height:Math.min(900,sizes[1])}});
     checks++;
    };
    await show('sources',theme);
    await check('citations');
    await frame.click('#evidence>summary');
    await frame.click('#evidence article:first-child summary');
    await frame.waitForSelector('#evidence .entry');
    await check('entry');
    await show('guided',theme);
    assert.equal(await frame.locator('#walkthrough article>p').count(),2);
    assert.equal(await frame.locator('#walkthrough details[open]').count(),0);
    assert.ok(await frame.isHidden('#evidence'));
    await check('inline');
    await frame.click('#walkthrough article:first-child summary');
    await frame.waitForSelector('#walkthrough .entry');
    await check('inline-expanded');
    await show('settings',theme);
    assert.ok(await frame.isHidden('#walkthrough'));
    await check('preferences');
    await frame.click('#extras>summary');
    await frame.click('#extras details summary');
    await frame.click('#settings>details:last-of-type>summary');
    await check('source-list');
    await show('luke',theme);
    await frame.click('#reading section:first-child .fold>summary');
    await check('greek');
    await show('judges',theme);
    await frame.click('#reading section:first-child .fold>summary');
    await check('hebrew');
   }
  }
  assert.deepEqual(errors,[]);
  console.log(checks,'layouts passed');
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
