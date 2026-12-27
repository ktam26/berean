// Node 22+, jsdom. Exercise the walkthrough with genuine local passage rows.
const assert=require('node:assert/strict');
const {JSDOM}=require('jsdom');
const {readFileSync}=require('node:fs');
const {execFileSync}=require('node:child_process');
const fixtures=JSON.parse(execFileSync('python3',['-B','-c',`
import json,os,tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as home:
    os.environ.update(BEREAN_HOME=home,BEREAN_HTTP='0',EMMAUS_DB_SOURCE=home+'/absent.db')
    db=os.getenv('BEREAN_TEST_DB')
    if db and Path(db).is_file():
        (Path(home)/'library.db').symlink_to(Path(db).resolve())
    import server
    def get(book,c,v,source):
        return server.study_passage(book,c,v,sources=[source],numbering='source')['tokens']
    luke=get('Luke',4,3,'morphgnt') or get('Luke',2,49,'morphgnt')
    print(json.dumps([luke,get('Judges',6,14,'oshb'),get('Judges',6,14,'lxx'),get('Philippians',2,6,'morphgnt')]))
`],{cwd:__dirname,encoding:'utf8'}));

async function run(){
  const [luke,hebrew,lxx,phil]=fixtures;
  assert.ok(fixtures.every(t=>t.length>1));
  const dom=new JSDOM(readFileSync(__dirname+'/study.html','utf8'),{runScripts:'outside-only'});
  const w=dom.window,d=w.document,find=selector=>d.querySelector('.verse-explorer '+selector);
  const tick=()=>new Promise(resolve=>setTimeout(resolve,20));
  const calls=[];
  const host={postMessage(m){
    if(m.method==='ui/initialize') emit({id:m.id,result:{protocolVersion:'2026-01-26'}});
    if(m.method==='tools/call') calls.push(m);
  }};
  function emit(m){w.dispatchEvent(new w.MessageEvent('message',{source:host,origin:'https://chatgpt.com',data:{jsonrpc:'2.0',...m}}))}
  Object.defineProperty(w,'parent',{value:host});
  w.ResizeObserver=class {observe(){}};
  w.eval(d.querySelector('script').textContent);
  await tick();
  function render(rows) {
    const entries=rows.map((r,i)=>({...r,number:i+1}));
    const sections=[{title:'Read in context',note:'A test passage.',refs:entries.map(r=>r.number)}];
    emit({method:'ui/notifications/tool-result',params:{structuredContent:{compact:true,walkthrough:true,sections,entries}}});
  }
  async function reply(call,tokens,extra={}) {
    emit({id:call.id,result:{structuredContent:{tokens,profile:{enabled:[]},...extra}}});
    await tick();
  }
  async function select(n){
    const s=find('select');
    s.selectedIndex=n;
    s.dispatchEvent(new w.Event('change'));
    await tick();
    return calls.shift();
  }
  render([luke[1],luke[0],hebrew[0],lxx[0],phil[0]]);
  assert.equal(calls.length,0);
  assert.equal(find('select').options.length,4);
  find('summary').click(); await tick();
  const first=calls.shift();
  assert.equal(first.params.name,'study_passage');
  assert.equal(first.params.arguments.numbering,'source');
  assert.equal(first.params.arguments.sources.join(','),'morphgnt');
  await reply(first,luke.slice(0,1),{next_offset:1});
  assert.equal(find('.verse-strip'),null);
  const second=calls.shift();
  assert.equal(second.params.arguments.offset,1);
  await reply(second,luke.slice(1));
  const strip=find('.verse-strip');
  assert.equal(strip.children.length,luke.length);
  assert.equal(strip.querySelector('[aria-pressed=true]').textContent,luke[1].surface);
  for (const [i,b] of Array.from(strip.children).entries()){
    b.click();
    assert.equal(find('.words strong').textContent,luke[i].surface);
  }
  const late=await select(2);
  await reply(await select(1),hebrew);
  await reply(late,lxx);
  assert.equal(find('.verse-strip').dir,'rtl');
  assert.equal(find('.verse-strip').children.length,hebrew.length);
  await reply(await select(2),hebrew);
  assert.equal(find('.verse-strip'),null);
  find('button').click(); await tick();
  await reply(calls.shift(),lxx);
  assert.equal(find('.verse-strip').children.length,lxx.length);
  await reply(await select(3),phil.slice(1));
  assert.equal(find('.verse-strip'),null);
  find('button').click(); await tick();
  await reply(calls.shift(),phil);
  assert.equal(find('.verse-strip').children.length,phil.length);
  const interlinear=[{...luke[0],source:'emmaus',citation:'emmaus:fixture',kind:'interlinear'}];
  render(interlinear);
  find('summary').click(); await tick();
  const em=calls.shift();
  assert.equal(em.params.name,'emmaus_study');
  assert.equal(em.params.arguments.kind,'interlinear');
  await reply(em,interlinear);
  assert.equal(find('.verse-strip').children.length,1);
  d.documentElement.setAttribute('data-sample','');
  render([luke[0]]);
  assert.equal(d.querySelector('.verse-explorer'),null);
  assert.equal(calls.length,0);
  w.close();
  console.log('Verse explorer passed, Luke '+luke[0].chapter+':'+luke[0].verse+', Judges 6:14, Philippians 2:6');
}
run().catch(error=>{console.error(error);process.exit(1)});
