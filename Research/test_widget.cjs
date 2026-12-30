// Run with Node 22+, jsdom 27.2 and the research Python environment.
const {JSDOM}=require('jsdom');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {mkdtempSync,readFileSync,rmSync}=require('node:fs');
const folder=mkdtempSync(require('node:os').tmpdir()+'/berean-review-');
let html;
try {
  execFileSync('python3',['examples.py',folder+'/examples.html'],{cwd:__dirname,env:{...process.env,EMMAUS_DB_SOURCE:folder+'/absent.db'}});
  html=readFileSync(folder+'/examples.html','utf8');
} finally {rmSync(folder,{recursive:true});}
const data=JSON.parse(html.split('\nconst data=')[1].split(';\nconst frame=')[0]);
// Run the same verification and component metadata path as the host, even
// without an installed library. This small test edition has no John 3:18.
const passage=JSON.parse(execFileSync('python3',['-B','-c',`
from test_emmaus import EmmausTest
import json
fixture=EmmausTest()
fixture.setUp()
try:
    import server
    row=server.emmaus_study("passage",book="John",chapter=3,start=16)["entries"][0]
    study=server.show_evidence([row["citation"]],title="John 3",passage="John 3:16–18",
        sections=[dict(title="Read the passage",kind="Observation",note="Read in context.",refs=[1])])
    result=server.evidence_result(study)
    print(json.dumps(dict(structuredContent=result.structuredContent,_meta=result.meta)))
finally:
    fixture.doCleanups()
`],{cwd:__dirname,encoding:'utf8'}));
// Point EMMAUS_DB_SOURCE at an installed core to exercise the actual MCP result schema too.
const installed=process.env.EMMAUS_DB_SOURCE && JSON.parse(execFileSync('python3',['-c',`
import json,os,tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as home:
    os.environ.update(BEREAN_HTTP='0',BEREAN_HOME=home)
    if os.environ.get('BEREAN_TEST_SYNTAX'):
        (Path(home)/'syntax.db').symlink_to(Path(os.environ['BEREAN_TEST_SYNTAX']).resolve())
    import server
    for lex in server.LEX.values():
        lex.PACK=Path(home)/(lex.SOURCE+'.sqlite')
    def pack(response):
        result=server.evidence_result(response)
        return dict(structuredContent=result.structuredContent,_meta=result.meta)
    examples={}
    for kind in ('interlinear','cross_refs','commentary','passage'):
        examples[kind]=pack(server.emmaus_study(kind,book='Judges',chapter=6,start=14,end=14,limit=80))
    examples['strongs']=pack(server.emmaus_study('strongs',query='H6437'))
    examples['verse']=pack(server.study_passage('Judges',6,14))
    examples['verify']=pack(server.verify_citation(examples['interlinear']['structuredContent']['tokens'][0]['citation']))
    if os.environ.get('BEREAN_TEST_SYNTAX'):
        examples['syntax']=pack(server.syntax_study('Judges',6,14))
    print(json.dumps(examples))
`],{cwd:__dirname,maxBuffer:4*1024*1024,encoding:'utf8'}));
const pause=()=>new Promise(resolve=>setTimeout(resolve,12));
async function run(theme){
  const dom=new JSDOM(readFileSync(__dirname+'/study.html','utf8'),{runScripts:'outside-only'});
  const w=dom.window,d=w.document,$=selector=>d.querySelector(selector);
  const opened=[];
  let tool;
  const host={postMessage(m){
    const reply=result=>emit({id:m.id,result});
    if(m.method==='ui/initialize')reply({protocolVersion:'2026-01-26',hostContext:{theme}});
    if(m.method==='ui/open-link'){opened.push(m.params.url);reply({});}
    if(m.method==='tools/call'){
      const a=m.params.arguments;
      if(tool)return tool(m.params.name,a,reply);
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
    for(const link of d.links)if(!link.closest('.external-reading'))assert.equal(link.textContent,'View raw data');
    assert.equal(opened.length,0);
    assert.ok($('#credits .entry'));
    $('#customize').click();
    assert.equal(d.querySelectorAll('#choices select').length,result.structuredContent.sources.length);
    emit({method:'ui/notifications/host-context-changed',params:{theme:theme==='dark'?'light':'dark'}});
    assert.notEqual(d.documentElement.dataset.theme,theme);
    assert.ok(!$('#settings').hidden);
    $('#sources').click();
    assert.ok($('#settings').hidden&&$('#references').hidden);
    w.dispatchEvent(new w.CustomEvent('openai:set_globals',{detail:{globals:{theme}}}));
    console.log(theme,name,'OK');
  }
  $('#reading a').click();await pause();assert.equal(opened.length,1);

  const base=data.examples['Luke 2:49'].structuredContent;
  const [one,two,three]=base.tokens;
  const result=structuredContent=>({structuredContent});
  const requested={book:'Luke',chapter:2,start:49,end:51,numbering:'hebrew',sources:['morphgnt']};
  const first=result({...base,requested,tokens:[one],next_offset:1,missing_verses:{morphgnt:[50]},warnings:['First warning']});
  const second=result({...base,requested,tokens:[two,{...three,verse:51,requested_verse:51}],warnings:['Second warning']});
  const calls=[];
  tool=(name,a,reply)=>{
    calls.push([name,a]);
    reply(calls.length===1?{isError:true,content:[{text:'Offline'}]}:second);
  };
  render(first);await pause();
  assert.match($('#status').textContent,/Incomplete passage.*Offline/);
  assert.ok(!$('#more').hidden);
  $('#more').click();await pause();
  assert.equal(calls.length,2);
  for(const [name,a] of calls){
    assert.equal(name,'study_passage');
    assert.deepEqual(JSON.parse(JSON.stringify(a)),{...requested,offset:1});
  }
  assert.ok($('#more').hidden);
  assert.equal(d.querySelectorAll('.words>details').length,2);
  assert.match($('#notes').textContent,/First warning.*Second warning.*Luke 2:50/);
  assert.equal($('#verse').options.length,3);
  $('#next').click();
  assert.match($('#reading').textContent,/No words.*Luke 2:50/);
  $('#next').click();
  assert.equal($('.text').textContent,three.surface);
  assert.ok($('#next').disabled);
  // Host notifications can arrive on a later page, even the final page.
  const cursors=[];
  tool=(name,a,reply)=>{cursors.push(a.offset);reply(a.offset?second:first)};
  render(result({...second.structuredContent,requested:{...requested,offset:1}}));await pause();
  assert.deepEqual(cursors,[0,1]);
  assert.equal(d.querySelectorAll('.words>details').length,2);

  let release;
  tool=(name,a,reply)=>{release=reply};
  render(first);
  render(data.examples['Judges 6:14']);
  release(second);await pause();
  assert.equal($('#title').textContent,'Judges 6:14');
  tool=(name,a,reply)=>reply(first);
  render(first);await pause();
  assert.ok(!$('#more').hidden);
  assert.equal(d.querySelectorAll('.words>details').length,1);

  const psalm={book:'Psalms',chapter:10,start:1,end:1,numbering:'hebrew'};
  render(result({...base,requested:psalm,tokens:[{...one,book:'Psalms',chapter:9,verse:22,requested_verse:1,source:'lxx'}]}));
  assert.equal($('#title').textContent,'Psalms 10:1');
  assert.match($('#reading summary').textContent,/Psalms 9:22/);
  render(result({...base,witnesses:['Luke (test reading)']}));
  tool=(name,a,reply)=>{calls.push([name,a]);reply(result(base))};
  $('#notes button').click();await pause();
  assert.equal(calls.at(-1)[1].book,'Luke (test reading)');
  assert.equal(calls.at(-1)[1].sources[0],'lxx');

  const withEmmaus={...base,profile:{enabled:['morphgnt','emmaus']},
    sources:[...base.sources,{id:'emmaus',title:'Emmaus',translations:['BSB','KJV']}],tokens:[{...one,gloss:''}]};
  const token={...one,source:'emmaus',citation:'emmaus:test',translit:'Kai',strongs:'G2532',gloss:'And',edition:'STEPBible TAGNT'};
  const entry={source:'emmaus',kind:'cross_refs',title:'Reference',locator:'OpenBible.info · test',body:'test evidence',citation:'emmaus:entry',attribution:'source credit'};
  tool=(name,a,reply)=>{
    calls.push([name,a]);
    if(a.kind==='interlinear')return reply(result({tokens:[token],warnings:['Interlinear warning']}));
    if(a.kind==='strongs')return reply(result({entries:[{...entry,body:'test definition'}]}));
    reply(result(a.offset?{entries:[{...entry,citation:'emmaus:second',locator:'Second record'}]}:{entries:[entry],next_offset:1}));
  };
  render(result(withEmmaus));await pause();
  assert.equal(calls.at(-1)[1].kind,'interlinear');
  assert.equal(calls.at(-1)[1].start,49);
  assert.equal(d.querySelectorAll('#reading section').length,2);
  assert.match($('#reading>section:first-of-type').textContent,/No gloss/);
  const interlinear=$('#reading>div>section .words');
  assert.match(interlinear.textContent,/Kai/);
  assert.match(interlinear.textContent,/G2532/);
  assert.match(interlinear.textContent,/And/);
  assert.match($('#reading').textContent,/Interlinear warning/);
  interlinear.querySelector('.detail>button').click();await pause();
  assert.equal(calls.at(-1)[1].query,'G2532');
  assert.match(interlinear.textContent,/test definition/);
  $('#research form button').click();await pause();
  assert.match($('#research').textContent,/test evidence.*source credit/);
  $('#research form+div>button').click();await pause();
  assert.match($('#research').textContent,/Second record/);
  const before=calls.length;
  render(result({...withEmmaus,profile:{enabled:['emmaus'],levels:{emmaus:'request'}}}));await pause();
  assert.equal(calls.length,before);
  [...d.querySelectorAll('#reading>div>button')].find(b=>b.textContent==='Load Emmaus interlinear').click();await pause();
  assert.equal(calls.length,before+1);
  render(result({...withEmmaus,requested:undefined,kind:'interlinear',tokens:[token]}));
  assert.equal(d.querySelectorAll('section').length,1);
  assert.match($('#reading').textContent,/G2532/);
  const args={kind:'interlinear',book:'Luke',chapter:2,start:49,end:49,limit:1,offset:0};
  tool=(name,a,reply)=>reply(result({emmaus_request:a,tokens:[{...token,position:2,citation:'emmaus:next'}]}));
  render(result({...withEmmaus,requested:undefined,emmaus_request:args,tokens:[token],next_offset:1}));await pause();
  assert.equal(d.querySelectorAll('.words>details').length,2);
  render(result({...withEmmaus,requested:undefined,tokens:[],entries:[entry],emmaus_request:{kind:'cross_refs'}}));await pause();
  assert.match($('#reading').textContent,/test evidence/);
  const syntax={...entry,source:'macula',title:'MACULA',locator:'Luke 2:49',citation:'macula:test',body:'syntax fixture',
    analysis:[{word:1,form:one.surface,group:'example',clauses:[[2,'test clause','']]}]};
  render(result({...base,requested:undefined,kind:'syntax',entries:[syntax],tokens:[]}));await pause();
  assert.match($('#reading').textContent,/MACULA.*syntax fixture.*source credit/);
  assert.match($('#reading').textContent,/test clause/);
  tool=(name,a,reply)=>reply(result({entries:[syntax],verified:true}));
  $('#reading .checking button').click();await pause();
  assert.match($('#reading .checking small').textContent,/Matches/);
  render(result({...base,profile:{enabled:['macula','morphgnt']}}));
  tool=(name,a,reply)=>{calls.push([name,a]);reply(result({entries:[syntax]}))};
  $('#research summary').click();await pause();
  assert.equal(calls.at(-1)[0],'syntax_study');
  assert.deepEqual(JSON.parse(JSON.stringify(calls.at(-1)[1])),{book:'Luke',chapter:2,verse:49});
  assert.match($('#research').textContent,/syntax fixture/);
  const nativePsalm={...one,source:'oshb',book:'Psalms',chapter:46,verse:11,requested_chapter:46,
    requested_verse:10,english_verse:10,surface:'הַרְפּוּ'};
  const mappedPsalm={...withEmmaus,profile:{enabled:['oshb','emmaus','macula']},
    requested:{book:'Psalms',chapter:46,numbering:'english',start:10,end:10},tokens:[nativePsalm]};
  tool=(name,args,reply)=>{calls.push([name,args]);reply(result({tokens:[],entries:[]}))};
  render(result(mappedPsalm));await pause();
  assert.equal($('#numbering').value,'english');
  assert.equal($('#title').textContent,'Psalms 46:10');
  assert.match($('#reading section summary').textContent,/Psalms 46:11/);
  assert.equal($('#reading .external-reading a').href,'https://www.esv.org/Psalm+46:10/');
  assert.equal(calls.at(-1)[1].kind,'interlinear');
  assert.equal(calls.at(-1)[1].start,10);
  $('#research form button').click();await pause();
  assert.equal(calls.at(-1)[1].kind,'cross_refs');
  assert.equal(calls.at(-1)[1].start,10);
  $('#research details:last-of-type summary').click();await pause();
  assert.equal(calls.at(-1)[0],'syntax_study');
  assert.equal(calls.at(-1)[1].verse,11);
  const greekPsalm={...nativePsalm,source:'lxx',chapter:45,requested_verse:11};
  render(result({...mappedPsalm,requested:{...mappedPsalm.requested,numbering:'hebrew',start:11,end:11},
    tokens:[greekPsalm]}));await pause();
  assert.match($('#reading section summary').textContent,/Psalms 45:11/);
  assert.equal($('#reading .external-reading a').href,'https://www.esv.org/Psalm+46:10/');
  assert.equal(calls.at(-1)[1].chapter,46);
  assert.equal(calls.at(-1)[1].start,10);
  const prior=calls.length;
  render(result({...mappedPsalm,requested:{...mappedPsalm.requested,numbering:'hebrew',start:1,end:1},
    tokens:[{...nativePsalm,verse:1,requested_verse:1,english_verse:null}]}));await pause();
  assert.equal(calls.length,prior);
  assert.ok(!$('#reading .external-reading, #research form'));
  assert.match($('#research').textContent,/No single English verse/);
  const joel={...nativePsalm,book:'Joel',chapter:3,verse:1,requested_chapter:3,
    requested_verse:1,english_chapter:2,english_verse:28};
  render(result({...mappedPsalm,requested:{book:'Joel',chapter:3,start:1,end:1,numbering:'hebrew'},
    tokens:[joel]}));await pause();
  assert.match($('#reading section summary').textContent,/Joel 3:1/);
  assert.equal($('#reading .external-reading a').href,'https://www.esv.org/Joel+2:28/');
  assert.equal(calls.at(-1)[1].chapter,2);
  assert.equal(calls.at(-1)[1].start,28);
  console.log(theme,'paging, retry, source numbering, witnesses, Emmaus, syntax OK');
  if(installed){
    tool=(name,a,reply)=>reply(name==='verify_citation'?installed.verify:installed[a.kind]);
    render(installed.verse);await pause();
    const row=$('#reading>div>section .words>details');
    assert.match(row.textContent,/H6437/);
    assert.match(row.textContent,/va\/i.Yi.fen/);
    row.querySelector('.reference summary').click();await pause();
    assert.match(row.querySelector('a').textContent,/source release/);
    row.querySelector('.checking button').click();await pause();
    assert.match(row.querySelector('.checking small').textContent,/Matches/);
    row.querySelector('.detail>button').click();await pause();
    assert.ok(row.textContent.includes(installed.strongs.structuredContent.entries[0].body));
    for(const kind of ['cross_refs','commentary','passage']){
      const source=installed[kind].structuredContent.entries[0];
      render(installed[kind]);await pause();
      assert.ok($('#reading').textContent.includes(source.locator));
      assert.equal($('#reading .body').textContent,source.body);
    }
    console.log(theme,'installed Emmaus interlinear, verification, Strong’s and study records OK');
    if(installed.syntax){
      render(installed.syntax);await pause();
      const row=installed.syntax.structuredContent.entries[0];
      assert.equal($('#reading .body').textContent,row.body);
      assert.equal(d.querySelectorAll('#reading article>.reference>details').length,row.analysis.length);
      assert.match($('#reading').textContent,/MACULA Hebrew/);
      console.log(theme,'installed MACULA word annotations OK');
    }
  }
  render({structuredContent:{compact:true,entries:[{number:1,source:'emmaus',title:'Study',locator:'Luke 4:4',body:'Test entry',citation:'example'},{number:2,unavailable:true}]}});
  assert.ok(!$('#evidence').open&&d.body.classList.contains('compact'));
  $('#evidence>summary').click();
  $('#evidence article summary').click();
  await pause();
  assert.match($('#evidence').textContent,/Test entry/);
  assert.match($('#evidence').textContent,/Unavailable/);
  const guided={compact:true,walkthrough:true,entries:[{...one,number:1,studyNote:'Legacy note'}]};
  render(result(guided));
  assert.equal($('#walkthrough>article>p').textContent,'Legacy note');
  $('#walkthrough .reference>summary').click();await pause();
  assert.equal($('#walkthrough .excerpt').textContent,one.surface);
  const records=[one,syntax,two,entry,{...one,source:'lxx'},{...entry,kind:'commentary'},
    data.examples['Abbott-Smith · ἁρπαγμός'].structuredContent.entries[0]];
  render(result({...guided,title:'Luke 2:49',entries:records.map((row,i)=>({...row,number:i+1})).reverse(),
    sections:[
      {title:'Reading the sentence',kind:'Grammar',note:'First line\nSecond line',refs:[1,2,3,4]},
      {title:'Wider context',kind:'Literary connection',note:'A <strong>literal</strong> note',refs:[5,6,7,2]}
    ]}));
  assert.ok($('#evidence').hidden&&!$('#walkthrough').hidden);
  assert.equal($('#walkthrough h1').textContent,'Luke 2:49');
  const sections=d.querySelectorAll('#walkthrough>.study-section');
  assert.equal(sections.length,2);
  assert.equal(sections[1].querySelector('.study-kind').textContent,'Literary connection');
  assert.equal(sections[1].querySelector('.study-note').textContent,'A <strong>literal</strong> note');
  assert.equal($('#walkthrough .study-note').textContent,'First line\nSecond line');
  assert.ok(!$('#walkthrough details[open]')&&!$('#walkthrough .entry'));
  const groups=d.querySelectorAll('#walkthrough .evidence-group');
  assert.deepEqual([...groups].map(g=>g.querySelector('summary').firstChild.textContent),
    ['Greek grammar','Syntax','Cross-references','Old Testament · Septuagint','Commentary','Word studies','Syntax']);
  assert.equal(groups[0].querySelectorAll('.reference').length,2);
  groups[0].querySelector('summary').click();
  groups[0].querySelector('.reference>summary').click();await pause();
  assert.equal(groups[0].querySelector('.excerpt').textContent,one.surface);
  assert.equal(groups[0].querySelector('.record').textContent,one.citation);
  groups[1].querySelector('summary').click();
  groups[1].querySelector('.reference>summary').click();await pause();
  assert.equal(groups[1].querySelector('.syntax-line').textContent,syntax.body);
  assert.match(groups[1].querySelector('.entry').textContent,/test clause/);
  assert.ok(!groups[6].open&&!groups[6].querySelector('.entry'));
  tool=(name,a,reply)=>reply(result({entries:[syntax],verified:true}));
  groups[1].querySelector('.checking button').click();await pause();
  assert.match(groups[1].querySelector('.checking small').textContent,/Matches/);
  console.log(theme,'legacy and grouped walkthroughs, shared citations and syntax OK');
  const reading={title:'The speaker’s request',takeaway:'The speaker asks someone to act.',kind:'Grammar',
    note:'The verb is an aorist imperative.',coverage:'One verse checked.',
    question:'How direct is the request?',weigh:'The setting helps distinguish the two.',
    alternatives:[
      {reading:'A command',reason:'The form allows an order.',refs:[1,1,2]},
      {reading:'A request',reason:'A <b>request</b> is possible.',refs:[2,3]}
    ],refs:[1,2,1]};
  const greekWord={...one,number:1,surface:'εἰπὲ',grammar:'verb, aorist, active, imperative, second person, singular',gloss:'say'};
  render(result({...guided,sections:[reading],entries:[{...syntax,number:2},greekWord]}));
  const section=$('#walkthrough>.study-section');
  assert.equal(section.querySelector('h2 + .takeaway').textContent,reading.takeaway);
  assert.equal(section.querySelector('.coverage').textContent,reading.coverage);
  assert.equal(section.querySelector('.study-question').textContent,reading.question);
  assert.equal(section.querySelector('.study-weigh').textContent,reading.weigh);
  assert.ok(!section.querySelector('details[open],.entry'));
  section.querySelector('.study-details>summary').click();
  assert.equal(section.querySelector('.study-details[open] .study-note').textContent,reading.note);
  const alternatives=section.querySelectorAll('.alternatives>.alternative');
  assert.equal(alternatives.length,2);
  assert.equal(alternatives[1].querySelector('.reason').textContent,reading.alternatives[1].reason);
  assert.ok(!alternatives[1].querySelector('.reason b'));
  assert.match(alternatives[1].querySelector('.source-note').textContent,/\[3\] Unavailable/);
  assert.equal(section.querySelectorAll('.evidence-group>.reference').length,2);
  assert.equal(alternatives[0].querySelectorAll('.reference').length,2);
  alternatives[0].querySelector('summary').click();
  assert.match(alternatives[0].querySelector('.reference>summary').textContent,/εἰπὲ.*eipe.*say/);
  alternatives[0].querySelector('.reference>summary').click();await pause();
  assert.equal(alternatives[0].querySelector('.record').textContent,one.citation);
  assert.ok(!section.querySelector('.evidence-group .entry'));
  const help=alternatives[0].querySelector('.entry .grammar-help');
  assert.ok(!help.open);
  help.querySelector('summary').click();await pause();
  assert.deepEqual([...help.querySelectorAll('dt')].map(term=>term.textContent),
    ['verb','aorist','active','imperative','second person','singular']);
  assert.match(help.textContent,/does not say how long/);
  render(result({...guided,sections:[{title:'Older study',note:'Note',refs:[1]}],
    entries:[{...one,source:'oshb',language:'heb',number:1,surface:'אמר',grammar:'Hebrew · verb, qal, perfect (qatal)'}]}));
  assert.ok(!$('.study-section .study-details,.study-section .alternatives,.study-section .coverage'));
  $('.study-section .evidence-group>summary').click();
  $('.study-section .reference>summary').click();await pause();
  $('.study-section .grammar-help>summary').click();await pause();
  assert.equal($('.study-section .grammar-help dt').textContent,'verb');
  assert.doesNotMatch($('.study-section .grammar-help').textContent,/perfect/i);
  const linked={...reading,takeaway:'The command εἰπὲ means “tell.”',refs:[1,2]};
  render(result({...guided,sections:[linked],entries:[greekWord,{...syntax,number:2}]}));
  assert.ok(!$('.study-tools details[open]'));
  assert.equal($('.takeaway').textContent,linked.takeaway);
  $('.takeaway .inline-word').click();await pause();
  assert.equal($('.study-sources[open] .evidence-group[open] .reference[open] .record').textContent,one.citation);
  assert.equal(d.activeElement,$('.study-sources .reference>summary'));
  render(result({...guided,sections:[linked],entries:[greekWord,{...greekWord,number:2,verse:9}]}));
  assert.ok(!$('.inline-word'));
  render(result({...guided,sections:[{...linked,refs:[1]}],entries:[greekWord]}));
  $('.study-sources>summary').click();await pause();await pause();
  assert.ok($('.study-sources .reference[open] .entry'));
  console.log(theme,'takeaway, alternative readings, citation expansion and grammar help OK');
  const heb={...one,source:'oshb',book:'Psalms',chapter:46,verse:11,number:1,surface:'הַרְפּוּ',grammar:'Hebrew · verb, hiphil, imperative, masculine, plural'};
  const sample={...guided,entries:[heb],sections:[{title:'Psalm 46',refs:[1],note:'A Hebrew imperative.'}]};
  render(result(sample));
  const bar=$('#walkthrough .external-reading');
  assert.equal(bar.querySelector('a').href,'https://www.esv.org/Psalm+46/');
  assert.ok(!bar.querySelector('iframe'));
  const preview=bar.querySelector('.esv-toggle');
  preview.click();
  assert.equal(bar.querySelector('iframe').src,'https://www.esv.org/crossref/Psalm%2046/');
  assert.equal(preview.getAttribute('aria-expanded'),'true');
  const translation=bar.querySelector('select:last-of-type');
  for(const v of ['NIV','NASB','CSB','NKJV','NLT']){
    translation.value=v;translation.onchange();
    assert.ok(!bar.querySelector('iframe')&&preview.hidden);
    bar.querySelector('a').click();await pause();
    assert.equal(opened.at(-1),'https://www.biblegateway.com/passage/?search=Psalm+46&version='+v);
  }
  $('.study-sources summary').click();await pause();await pause();
  $('.study-sources .grammar-help summary').click();await pause();
  assert.match($('.study-sources .grammar-help').textContent,/hiphil/i);
  render(result({...sample,external:'Off'}));assert.ok(!$('#walkthrough .external-reading'));
  render(result({...sample,entries:[{...heb,source:'lxx'}]}));assert.ok(!$('#walkthrough .external-reading'));
  render(passage);
  assert.match($('.scripture h2').textContent,/John 3:16–18 · BSB/);
  assert.equal(d.querySelectorAll('.scripture .verse-number').length,2);
  assert.match($('.scripture-text').textContent,/For God so loved the world.*For God did not send/);
  assert.match($('.scripture .credit').textContent,/Berean Standard Bible.*BSB.*CC0/);
  assert.match($('.scripture .gap').textContent,/18 unavailable/);
  assert.match($('.scripture .notice').textContent,/18/);
  assert.equal($('#walkthrough .external-reading a').href,'https://www.esv.org/John+3:16-18/');
  assert.ok(!$('.verse-evidence'));
  $('.verse-number').click();
  assert.match($('.verse-evidence').textContent,/No original-language words/);
  assert.equal($('.verse-evidence .record').textContent,passage._meta.fullStudy.reading.verses[0].citation);
  const psalter={label:'Psalms 46:10–11',translation:'HEB',direction:'rtl',book:'Psalms',chapter:46,
    start:10,end:11,source:'oshb',verses:[10,11].map(verse=>({verse,native:verse+1,words:[heb],
      body:heb.surface,locator:'HEB · Psalms 46:'+(verse+1),citation:'sample-'+verse}))};
  render(result({...sample,reading:psalter}));
  assert.equal($('.scripture-text').dir,'rtl');
  assert.equal($('#walkthrough .external-reading select').options.length,1);
  $('#walkthrough .esv-toggle').click();
  assert.equal($('#walkthrough iframe').src,'https://www.esv.org/crossref/Psalm%2046%3A10-11/');
  const [v10,v11]=d.querySelectorAll('.verse-number');
  v10.click();
  assert.match($('.verse-evidence .row').textContent,/Psalms 46:11/);
  assert.equal($('.verse-evidence .verse-strip').dir,'rtl');
  $('.verse-evidence .verse-strip button').click();
  assert.equal($('.verse-evidence .excerpt').textContent,heb.surface);
  assert.match($('.verse-evidence .entry').textContent,/hiphil/);
  v11.click();
  assert.equal(v10.getAttribute('aria-expanded'),'false');
  assert.equal(v11.getAttribute('aria-expanded'),'true');
  assert.equal(d.querySelectorAll('.verse-evidence').length,1);
  $('.verse-evidence .row button').click();
  assert.equal(d.activeElement,v11);
  assert.ok(!$('.verse-evidence'));
  render(result({...sample,entries:[{...heb,book:'Joel',chapter:3,verse:1}],reading:{...psalter,
    label:'Joel 2:28',book:'Joel',chapter:2,start:28,end:28,verses:[{...psalter.verses[0],verse:28,native_chapter:3,native:1}]}}));
  assert.equal($('#walkthrough .external-reading select').options.length,1);
  $('.verse-number').click();
  $('.verse-evidence .verse-strip button').click();
  assert.equal($('.verse-evidence .entry strong').textContent,'Joel 3:1');
  const history={kind:'historical',source:'history',number:1,author:'John Calvin',title:'Commentary',
    context:'Edition context',locator:'Psalm 46:10',body:'Text <b>as supplied</b>.',citation:'history:example',
    url:'https://bible.helloao.org/api/c/john-calvin/PSA/46.json',edition:'Public domain edition'};
  render(result({...sample,entries:[history]}));
  $('.study-sources summary').click();await pause();await pause();
  assert.match($('.evidence-group').textContent,/Historical source.*John Calvin/);
  assert.equal($('.entry blockquote').textContent,history.body);
  assert.match($('.entry').textContent,/Edition context.*Public domain edition/);
  assert.equal($('.entry a').href,history.url);
  render(result({kind:'history',status:'found',coverage:{status:'partial'},message:'Some sources could not be checked.',
    results:[{...history,origin:'edition',excerpt:history.body,quote_scope:'complete installed entry',
    quote_check:'Exact match in excerpt'},{...history,excerpt:'Second',url:'https://bible.helloao.org/other'}]}));
  assert.match($('#history .notice').textContent,/Some sources/);
  assert.match($('#history').textContent,/Historical commentary excerpt.*Exact match in excerpt/);
  assert.match($('#history').textContent,/complete installed entry/);
  assert.doesNotMatch($('#history').textContent,/Emmaus/);
  assert.equal(d.querySelectorAll('#history a').length,1);
  assert.equal($('#history a').href,history.url);
  const setup={sources:[{id:'emmaus',title:'Emmaus',translations:['BSB','KJV'],guides:true,commentators:['john-gill','lightfoot']}],
    tokens:[],setup:true,profile:{configured:false,preset:'Custom',enabled:['emmaus'],translation:'BSB'}};
  render({structuredContent:setup});
  assert.ok(!$('#settings').hidden&&$('#lookup').hidden&&!$('#extras').open);
  assert.equal($('#collections [data-id=commentary]').value,'request');
  $('#close').click();
  assert.ok($('#settings').hidden);
  $('#setup').click();
  $('#outside').value='NLT';
  $('#preset').value='Hebrew exegesis';$('#preset').onchange();
  assert.equal($('#preset').value,'Hebrew exegesis');
  $('#preferred').value='KJV';
  $('#preset').value='Sermon preparation';
  $('#authors [data-id=lightfoot]').value='excluded';
  let save;
  tool=(name,args,reply)=>{
    save={name,args};
    reply({structuredContent:{...setup,saved:true,setup:false,profile:{...args,configured:true}}});
  };
  $('#settings button[type=submit]').click();
  await pause();
  assert.equal(save.name,'configure_sources');
  assert.equal(save.args.external,'NLT');
  assert.equal(save.args.translation,'KJV');
  assert.equal(save.args.commentators.lightfoot,'excluded');
  assert.equal(save.args.collections.guides,'request');
  assert.ok($('#settings').hidden);
  $('#setup').click();
  assert.equal($('#preferred').value,'KJV');
  assert.equal($('#preset').value,'Sermon preparation');
  assert.equal($('#authors [data-id=lightfoot]').value,'excluded');
  console.log(theme,'onboarding, skip, save and reopen OK');
  render({structuredContent:{sources:[],tokens:[],message:'Unavailable'}});
  assert.ok(!$('#reading').children.length&&$('#footer').hidden);
  assert.equal($('#status').textContent,'Unavailable');
  w.close();
}
(async()=>{await run('light');await run('dark')})().catch(e=>{console.error(e);process.exitCode=1});
require('node:child_process').execFileSync(process.execPath,[require.resolve('./test_history_widget.cjs')],{stdio:'inherit'});
