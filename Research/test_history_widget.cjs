// Run in Research with NODE_PATH=../../work/node_modules node test_history_widget.cjs
const {JSDOM}=require('jsdom');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const html=readFileSync(__dirname+'/study.html','utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));

async function run(theme) {
  const dom=new JSDOM(html,{runScripts:'outside-only'});
  const w=dom.window, d=w.document, $=selector=>d.querySelector(selector);
  const requests=[];
  const host={postMessage(m){
    if(m.method==='ui/initialize') emit({id:m.id,result:{protocolVersion:'2026-01-26',hostContext:{theme}}});
    if(m.method==='tools/call'||m.method==='ui/open-link') {
      requests.push(m);
      emit({id:m.id,result:{isError:true}});
    }
  }};
  function emit(m) {
    w.dispatchEvent(new w.MessageEvent('message',{source:host,origin:'https://chatgpt.com',data:{jsonrpc:'2.0',...m}}));
  }
  const render=params=>emit({method:'ui/notifications/tool-result',params});
  const show=(results,extra={})=>render({structuredContent:{kind:'history',status:'found',results,...extra}});
  Object.defineProperty(w,'parent',{value:host});
  w.ResizeObserver=class { observe(){} };
  w.eval($('script').textContent);
  await tick();
  try {
    const item={author:'Writer',title:'A work',locator:'Book I',license:'pd',
      url:'https://numabible.com/works/example/',reference_kind:'editorial',references:['John 3:8'],
      excerpt:'First line.\nSecond <img src="bad"> line.',context:'An editor links this passage to John.'};
    show([item],{reference:'John 3:8',query:'lines',matched_query:'line',scope:'Short excerpts only.',message:'Instructions for assistant'});
    assert.equal(d.documentElement.dataset.theme,theme);
    assert.ok(d.body.classList.contains('compact') && !$('#walkthrough').hidden && $('#evidence').hidden);
    assert.equal($('#history blockquote').textContent,item.excerpt);
    assert.equal($('#history img, #history iframe'),null);
    assert.equal($('#history h2').textContent,item.author);
    assert.equal($('#history cite').textContent,item.title);
    assert.match($('#history').textContent,/Matched “line”/);
    assert.match($('#history').textContent,/Short excerpts only/);
    assert.doesNotMatch($('#history').textContent,/Instructions for assistant/);
    assert.match($('.relation').textContent,/Editorial parallel · John 3:8/);
    assert.equal($('#history details').open,false);
    $('#history summary').click();
    assert.ok($('#history details').open);
    assert.equal($('#history details p').textContent,item.context);
    assert.deepEqual(requests,[]);
    const link=$('#history a');
    assert.equal(link.href,item.url);
    assert.equal(link.rel,'noopener noreferrer');
    link.click();
    await tick();
    assert.equal(requests.length,1);
    assert.equal(requests[0].method,'ui/open-link');
    assert.equal(requests[0].params.url,item.url);
    assert.ok($('#history [role=status]').textContent.includes(item.url));

    show([{...item,catalog_only:true,license:'cc0',catalog_url:'https://numabible.com/authors/example/'},
      {...item,reference_kind:'explicit',url:'https://www.ccel.org/edition'},
      {...item,reference_kind:'commentary',url:'https://github.com/helioryn/emmaus/releases/tag/example'}]);
    const [catalog,explicit,commentary]=d.querySelectorAll('#history article');
    assert.match(catalog.textContent,/Catalog entry only/);
    assert.equal(catalog.querySelector('blockquote'),null);
    assert.doesNotMatch(catalog.textContent,/Editorial parallel|John 3:8/);
    assert.match(catalog.textContent,/CC0 · Catalog metadata only/);
    assert.equal(catalog.querySelectorAll('a').length,2);
    assert.match(explicit.textContent,/Scripture reference/);
    assert.match(commentary.textContent,/Commentary/);
    assert.match(commentary.querySelector('a').textContent,/Source edition/);
    for(const url of ['javascript:alert(1)','http://numabible.com/','https://example.com@numabible.com/',
        'https://github.com/other/repo/','https://www.ccel.org.example.com/','https://ccel.org:8443/']) {
      show([{...item,url}]);
      assert.equal($('#history a'),null);
    }
    show([],{status:'no_match',message:'No match in this selection.'});
    assert.match($('#history').textContent,/No match in this selection/);
    assert.equal($('#history article'),null);
    show([item],{status:'excluded'});
    assert.match($('#history').textContent,/Commentary excluded/);
    assert.equal($('#history article'),null);
    render({structuredContent:{compact:true,entries:[]}});
    assert.equal($('#history'),null);
    assert.ok($('#walkthrough').hidden && !$('#evidence').hidden);
    assert.equal(requests.length,1);
  } finally { w.close(); }
}
(async()=>{for (const theme of ['light','dark']) await run(theme);console.log('History widget passed in light and dark themes.');})();
