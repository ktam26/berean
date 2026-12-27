// Run with Node 22+, jsdom 27.2 and the research Python environment.
const {JSDOM}=require('jsdom');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {mkdtempSync,readFileSync,rmSync}=require('node:fs');
const folder=mkdtempSync(require('node:os').tmpdir()+'/berean-review-');
execFileSync('python3',['examples.py',folder+'/examples.html'],{cwd:__dirname});
const html=readFileSync(folder+'/examples.html','utf8');
rmSync(folder,{recursive:true});
const data=JSON.parse(html.split('\nconst data=')[1].split(';\nconst frame=')[0]);
const pause=()=>new Promise(resolve=>setTimeout(resolve,12));
async function run(theme){
  const dom=new JSDOM(readFileSync(__dirname+'/study.html','utf8'),{runScripts:'outside-only'});
  const w=dom.window,d=w.document,$=selector=>d.querySelector(selector);
  const opened=[];
  const host={postMessage(m){
    const reply=result=>emit({id:m.id,result});
    if(m.method==='ui/initialize')reply({protocolVersion:'2026-01-26',hostContext:{theme}});
    if(m.method==='ui/open-link'){opened.push(m.params.url);reply({});}
    if(m.method==='tools/call'){
      const a=m.params.arguments;
      if(m.params.name==='lookup_lexicon')reply(data.index[a.source+'|'+a.lemma]);
      else reply({structuredContent:{tokens:[{citation:a.citation}],verified:data.verified.includes(a.citation)}});
    }
  }};
  Object.defineProperty(w,'parent',{value:host});
  w.ResizeObserver=class {observe(){}};
  function emit(m){w.dispatchEvent(new w.MessageEvent('message',{source:host,origin:'https://chatgpt.com',data:{jsonrpc:'2.0',...m}}))}
  const render=params=>emit({method:'ui/notifications/tool-result',params});
  w.eval(d.querySelector('script').textContent);
  await pause();
  assert.equal(d.documentElement.dataset.theme,theme);
  for(const [name,result] of Object.entries(data.examples)){
    render(result);
    await pause();
    const {tokens,entries}=result.structuredContent;
    const groups=new Set(tokens.map(t=>t.source));
    assert.equal(d.querySelectorAll('#credits>article').length,groups.size||entries.length);
    assert.ok($('#settings').hidden&&$('#references').hidden);
    if(tokens.length){
      assert.equal(d.querySelectorAll('#reading .text').length,groups.size);
      assert.equal(d.querySelectorAll('details[open]').length,0);
      for(const section of d.querySelectorAll('section')){
        section.querySelector('summary').click();await pause();
        assert.equal(section.querySelector('.excerpt').textContent,section.querySelector('.text').textContent);
        section.querySelector('summary').click();
      }
      const word=tokens.find(t=>['ἁρπαγμός','3068','πατήρ'].includes(t.lemma))||tokens[0];
      const row=d.querySelectorAll('.words>details')[tokens.indexOf(word)];
      row.closest('.fold').querySelector('summary').click();
      row.querySelector('summary').click();
      row.querySelector('.reference summary').click();await pause();
      assert.equal(row.querySelector('.record').textContent,word.citation);
      assert.equal(row.querySelector('a').href,result._meta.rawSources[word.citation]);
      row.querySelector('.checking button').click();await pause();
      assert.match(row.querySelector('.checking small').textContent,/Matches/);
      $('#gloss').click();
      assert.ok(row.open);
      row.querySelector('.detail>button').click();await pause();
      const lex=data.index[(word.source==='oshb'?'bdb':'abbott-smith')+'|'+word.lemma].structuredContent.entries;
      if(lex.length)assert.ok(row.textContent.includes(lex[0].text));
      else assert.match(row.textContent,/No exact/);
    }else{
      assert.ok($('#reading').textContent.includes(entries[0].text));
      assert.ok($('#lookup').hidden);
    }
    $('#sources').click();
    for(const summary of d.querySelectorAll('#credits>article>.reference>summary'))summary.click();
    await pause();
    for(const link of d.links)assert.equal(link.textContent,'View raw data');
    assert.equal(opened.length,0);
    assert.ok($('#credits .entry'));
    $('#customize').click();
    assert.equal(d.querySelectorAll('#choices select').length,6);
    emit({method:'ui/notifications/host-context-changed',params:{theme:theme==='dark'?'light':'dark'}});
    assert.notEqual(d.documentElement.dataset.theme,theme);
    assert.ok(!$('#settings').hidden);
    $('#sources').click();
    assert.ok($('#settings').hidden&&$('#references').hidden);
    w.dispatchEvent(new w.CustomEvent('openai:set_globals',{detail:{globals:{theme}}}));
    console.log(theme,name,'OK');
  }
  $('#reading a').click();await pause();assert.equal(opened.length,1);
  render({structuredContent:{sources:[],tokens:[],message:'Unavailable'}});
  assert.ok(!$('#reading').children.length&&$('#footer').hidden);
  assert.equal($('#status').textContent,'Unavailable');
  w.close();
}
(async()=>{await run('light');await run('dark')})().catch(e=>{console.error(e);process.exitCode=1});
