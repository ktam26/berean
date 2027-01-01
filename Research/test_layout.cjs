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
import server,json,study_export
def pack(d):
    r=server.evidence_result(d)
    return dict(structuredContent=r.structuredContent,_meta=r.meta)
luke=server.study_passage('Luke',4,4)
judges=server.study_passage('Judges',6,14)
records=[luke['tokens'][0],server.emmaus_study('cross_refs',book='Luke',chapter=4,start=4)['entries'][0]]
v3=server.study_passage('Luke',4,3)['tokens']
forms=[next(t for t in v3 if t['surface']==w) for w in ['Εἰ','εἶ','εἰπὲ']]
v2=server.study_passage('Luke',4,2)['tokens']
rows=forms+[next(t for t in v2 if t['surface']=='πειραζόμενος'),
    next(t for t in judges['tokens'] if t['source']=='oshb'),
    server.study_passage('Philippians',2,6)['tokens'][0],records[1]]
study=server.show_evidence([r['citation'] for r in rows],title='Luke 4 · A test of sonship',passage='Luke 4:2–3',sections=[
    dict(title='Luke 4:3 · If you are the Son',kind='Grammar',note='The conditional uses Εἰ with the indicative εἶ. The command εἰπὲ follows.',takeaway='The challenge begins with a condition and ends with a command.',refs=[1,2,3]),
    dict(title='Luke 4:2 · Testing',kind='Observation',note='πειραζόμενος is a present passive participle.',refs=[4]),
    dict(title='Compare the source records',kind='Context',note='Separate examples for checking multiple editions.',refs=[5,6,7])])
study['canShare']=True
assert [v['verse'] for v in study['reading']['verses']]==[2,3]
assert len(study['reading']['verses'][1]['words'])==17
first=study['sections'][0]
assert {study['entries'][i-1]['source'] for i in first['refs']} >= {'macula','abbott-smith','morphgnt'},first
assert first.get('alternatives'),first
assert 'takeaway' in first
settings=server.list_sources()
settings.pop('coverage',None)
web=dict(study,entries=study['entries']+[dict(source='oshb',book='Psalms',chapter=46,verse=11,number=999,surface='x')])
print(json.dumps(dict(closed=study_export.render_study(web,hosted=True,reader=True),
    previews=[study_export.render_study(web,hosted=True,reader=True,preview=str(i)) for i in range(5)],verse=pack(server.study_passage('Luke',4,3,sources=['morphgnt'])),study=pack(study),document=study_export.render_study(study,hosted=True),luke=pack(luke),judges=pack(judges),settings=pack(settings),
    history=pack(server.search_history(author='Augustine',query='grace and free will')),
    extract=pack(server.search_history(author='Irenaeus',reference='Luke 4:6')),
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
  await page.evaluate(([widget,verse])=>{
   const frame=document.querySelector('iframe');
   window.deliver=message=>frame.contentWindow.postMessage({jsonrpc:'2.0',...message},'*');
   window.onmessage=({data:m})=>{
    if(m.method==='ui/initialize')deliver({id:m.id,result:{protocolVersion:'2026-01-26',hostContext:{theme:'light'}}});
    if(m.method==='ui/notifications/initialized')window.connected=true;
    if(m.method==='tools/call'&&m.params.name==='study_passage')
      return deliver({id:m.id,result:verse});
    if(m.method==='tools/call'&&m.params.name==='share_study'){
      window.sent=m.params.arguments;
      return deliver({id:m.id,result:{structuredContent:{link:'https://study.test/read/'+'a'.repeat(43),expires:1900000000}}});
    }
    if(m.method==='tools/call')deliver({id:m.id,result:{structuredContent:{tokens:[],entries:[]}}});
   };
   frame.srcdoc=widget;
  },[html,fixture.verse]);
  await page.waitForFunction(()=>window.connected);
  const frame=page.frames()[1];
  const show=async(key,theme)=>{
   await page.evaluate(([params,theme])=>{
    deliver({method:'ui/notifications/host-context-changed',params:{theme}});
    deliver({method:'ui/notifications/tool-result',params});
   },[fixture[key],theme]);
   await frame.waitForFunction(([key,theme])=>document.documentElement.dataset.theme===theme&&
      (key==='history'?!!document.querySelector('#history article .relation')&&!document.querySelector('#history blockquote'):key==='extract'?!!document.querySelector('#history blockquote'):key==='study'?!!document.querySelector('#studyActions button'):key==='guided'?!document.querySelector('#walkthrough').hidden:key==='sources'?!document.querySelector('#evidence').hidden:key==='settings'?!document.querySelector('#settings').hidden:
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
    await show('study',theme);
    assert.equal(await frame.locator('.study-section').count(),3);
    const first=frame.locator('.study-section').first();
    assert.ok(await first.locator('.takeaway').isVisible());
    assert.ok(await first.locator('.study-note').isHidden());
    assert.ok(await first.locator('.alternative').count()>=2);
    assert.equal(await frame.locator('.study-section details[open]').count(),0);
    assert.equal(await first.locator('.study-tools').count(),1);
    const outside=frame.locator('#walkthrough .external-reading');
    const scripture=frame.locator('.scripture');
    const reading=fixture.study._meta.fullStudy.reading;
    assert.ok(await scripture.isVisible());
    assert.match(await scripture.locator('h2').textContent(),/Luke 4:2–3 · BSB/);
    assert.equal(await scripture.locator('.verse-number').count(),2);
    assert.ok((await scripture.locator('.credit').textContent()).includes(reading.attribution));
    for(const v of reading.verses)assert.ok((await scripture.locator('.scripture-text').textContent()).includes(v.body));
    assert.equal(await scripture.locator('.verse-evidence').count(),0);
    assert.equal(await outside.locator('a').getAttribute('href'),'https://www.esv.org/Luke+4:2-3/');
    assert.equal(await outside.locator('select').first().locator('option').filter({hasText:/^Luke 4:[23]$/}).count(),0);
    await check('scripture');
    if(theme==='light' && [390,768].includes(width)){
      const reader=frame.locator('main');
      await reader.focus();
      await frame.waitForFunction(()=>document.querySelector('main').scrollHeight>420);
      assert.ok(await reader.evaluate(e=>e.clientHeight<=420 && getComputedStyle(e).overscrollBehaviorY==='auto'));
      await page.mouse.move(width/2,180);
      await page.mouse.wheel(0,310);
      await frame.waitForFunction(()=>document.querySelector('main').scrollTop>0);
      await page.mouse.wheel(0,-500);
      await frame.waitForFunction(()=>document.querySelector('main').scrollTop===0);
      await page.evaluate(()=>deliver({method:'ui/notifications/host-context-changed',params:{containerDimensions:{maxHeight:310}}}));
      await frame.waitForFunction(()=>document.querySelector('main').clientHeight===310);
      await page.evaluate(()=>deliver({method:'ui/notifications/host-context-changed',params:{containerDimensions:{}}}));
      await frame.waitForFunction(()=>document.querySelector('main').clientHeight===420);
    }
    await scripture.locator('.verse-number').last().press('Enter');
    const strip=scripture.locator('.verse-strip button');
    assert.equal(await strip.count(),17);
    await strip.last().click();
    assert.equal(await scripture.locator('.excerpt').textContent(),'ἄρτος');
    assert.equal(await scripture.locator('.entry .record').textContent(),reading.verses[1].words.at(-1).citation);
    await check('scripture-word');
    await strip.last().press('Escape');
    assert.equal(await scripture.locator('.verse-evidence').count(),0);
    await outside.locator('select').last().selectOption('NKJV');
    assert.match(await outside.locator('a').getAttribute('href'),/version=NKJV/);
    await check('walkthrough');
    const explorer=first.locator('.verse-explorer');
    await explorer.locator('summary').first().press('Enter');
    await explorer.locator('.verse-strip button').last().click();
    assert.equal(await explorer.locator('.verse-strip button').count(),17);
    assert.equal(await explorer.locator('.words strong').first().textContent(),'ἄρτος');
    await check('greek-reader');
    await explorer.locator('summary').first().click();
    await first.locator('.study-details > summary').click();
    assert.ok(await first.locator('.study-note').isVisible());
    await first.locator('.alternatives > summary').click();
    await first.locator('.alternative > summary').first().click();
    await check('competing-readings');
    await first.locator('.study-sources > summary').click();
    for(const name of ['Syntax','Word studies']){
      const group=first.locator('.evidence-group').filter({hasText:name}).first();
      await group.locator(':scope > summary').click();
      await group.locator('.reference > summary').first().click();
      await group.locator('.entry').first().waitFor({state:'visible'});
      await check(name);
      await group.locator(':scope > summary').click();
    }
    await frame.locator('.evidence-group > summary').first().click();
    await frame.locator('.evidence-group .reference > summary').first().click();
    await frame.waitForSelector('.study-section .evidence-group[open] .entry');
    const help=first.locator('.evidence-group[open] .entry .grammar-help').first();
    await help.locator(':scope > summary').click();
    await help.locator('dd').first().waitFor({state:'visible'});
    await check('walkthrough-open');
    await frame.click('#studyActions button');
    await frame.waitForSelector('#studyActions input');
    assert.equal(await page.evaluate(()=>window.sent.citations.length),7);
    assert.equal(await page.evaluate(()=>window.sent.sections.length),3);
    assert.equal(await page.evaluate(()=>window.sent.passage),'Luke 4:2–3');
    await check('share');
    await show('settings',theme);
    assert.ok(await frame.isHidden('#walkthrough'));
    await check('preferences');
    await frame.click('#extras>summary');
    await frame.click('#extras details summary');
    await frame.click('#settings>details:last-of-type>summary');
    await check('source-list');
    await show('luke',theme);
    await frame.click('#reading>section:first-of-type .fold>summary');
    await check('greek');
    await show('judges',theme);
    await frame.click('#reading>section:first-of-type .fold>summary');
    await check('hebrew');
    for (const key of ['history','extract']) { await show(key,theme); await check(key); }
   }
  }
  // Exercise real tap events at narrow widths. Only inspect frame metadata.
  for(const width of [320,390,1024]){
    const mobile=width<500;
    const test=await browser.newPage({viewport:{width,height:850},isMobile:mobile,hasTouch:mobile});
    const activate=async el=>mobile?el.tap():el.click();
    const responses=[];
    test.on('response',r=>{if(r.url().startsWith('https://www.esv.org/crossref/'))responses.push(r.status())});
    await test.route('https://study.test/**',route=>{
      const u=new URL(route.request().url()), i=u.searchParams.get('preview');
      const body=u.pathname==='/widget'?'<style>body{margin:0}iframe{display:block;border:none;width:100%;height:880px}</style><iframe></iframe>':
        (i===null||i==='off')?fixture.closed:fixture.previews[Number(i)];
      return route.fulfill({contentType:'text/html',body});
    });
    await test.goto('https://study.test/widget');
    await test.evaluate(([widget,params])=>{
      const f=document.querySelector('iframe');
      window.onmessage=({data:m})=>{
        const send=obj=>f.contentWindow.postMessage({jsonrpc:'2.0',...obj},'*');
        if(m.method==='ui/initialize')send({id:m.id,result:{protocolVersion:'2026-01-26',hostContext:{theme:'light'}}});
        if(m.method==='ui/notifications/initialized')send({method:'ui/notifications/tool-result',params});
      };
      f.srcdoc=widget;
    },[html,fixture.study]);
    const w=test.frames()[1], bar=w.locator('#walkthrough .external-reading');
    const toggle=bar.locator('.esv-toggle');
    await toggle.waitFor({timeout:7000});
    assert.equal(await bar.locator('iframe').count(),0);
    const checkFrame=async (loc,ref)=>{
      await loc.waitFor({timeout:5000});
      assert.equal(decodeURIComponent(await loc.getAttribute('src')),'https://www.esv.org/crossref/'+ref+'/');
      assert.ok(await loc.evaluate(f=>f.clientWidth>200&&f.getBoundingClientRect().right<=innerWidth+1));
      assert.equal(await loc.getAttribute('referrerpolicy'),'no-referrer');
    };
    await activate(w.locator('.scripture .verse-number').first());
    await activate(w.locator('.scripture .verse-strip button').first());
    assert.ok(await w.locator('.scripture .entry').isVisible());
    await activate(w.locator('.scripture .verse-evidence .row button'));
    for(const ref of ['Luke 4:2-3','Judges 6','Philippians 2:6']){
      await bar.locator('select').first().selectOption({label:ref});
      await activate(toggle);
      await checkFrame(bar.locator('iframe'),ref);
      await activate(toggle);
      assert.equal(await bar.locator('iframe').count(),0);
    }
    await activate(toggle);
    await bar.locator('select').last().selectOption('NIV');
    assert.equal(await bar.locator('iframe').count(),0);
    assert.ok(await toggle.isHidden());
    await test.goto('https://study.test/read');
    assert.equal(await test.locator('iframe').count(),0);
    for(const ref of ['Luke 4:2-3','Judges 6','Philippians 2:6','Psalm 46']){
      await test.locator('#esv select').selectOption({label:ref});
      await activate(test.locator('#esv button'));
      await checkFrame(test.locator('iframe'),ref);
      await test.waitForLoadState('load',{timeout:9000}).catch(()=>{});
      await activate(test.getByText('Close',{exact:true}));
      await test.locator('#esv button').waitFor();
      assert.equal(await test.locator('iframe').count(),0);
    }
    console.log('Crossway routing, resizing and close passed',width,'touch',mobile,'publisher HTTP statuses',JSON.stringify(responses));
    await test.close();
  }
  await page.setContent(fixture.document);
  for(const width of [320,768]){
    await page.setViewportSize({width,height:900});
    await page.emulateMedia({media:'screen'});
    assert.equal(await page.locator('.record:visible').count(),0);
    await page.locator('.evidence label').first().click();
    assert.equal(await page.locator('.record:visible').count(),1);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.locator('.evidence label').first().click();
    await page.emulateMedia({media:'print'});
    assert.equal(await page.locator('.record:visible').count(),await page.locator('.record').count());
    assert.ok(await page.locator('.record:visible').count()>7);
    assert.ok((await page.pdf()).length>10000);
  }
  console.log('Hosted study, expanded evidence and print to PDF passed');
  assert.deepEqual(errors,[]);
  console.log(checks,'layouts passed');
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
