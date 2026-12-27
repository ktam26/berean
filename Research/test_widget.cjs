// Run with Node 22+ and jsdom 27.2.0 installed for development.
const { JSDOM } = require('jsdom');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const html = fs.readFileSync(__dirname + '/study.html','utf8');
const sources = ['oshb','lxx','swete'].map(id=>({id,title:id,license:'License',url:'https://example.org/'+id}));
const profile = {configured:false,enabled:sources.map(s=>s.id),preset:'Custom'};
const tokens = sources.map(s=>({source:s.id,book:'Judges',chapter:6,verse:14,position:1,surface:'λέγει',lemma:'λέγω',gloss:'says',citation:s.id+'|test',url:s.url+'#L1'}));
const dom = new JSDOM(html,{runScripts:'outside-only'});
const w=dom.window, d=w.document, by=id=>d.getElementById(id);
const host={postMessage(m){
  if(m.method==='ui/initialize') emit({id:m.id,result:{protocolVersion:'2026-01-26',hostContext:{theme:'dark'}}});
}};
Object.defineProperty(w,'parent',{value:host});
w.ResizeObserver=class {observe(){}};
function emit(msg){w.dispatchEvent(new w.MessageEvent('message',{source:host,origin:'https://chatgpt.com',data:{jsonrpc:'2.0',...msg}}))}
function render(rows){emit({method:'ui/notifications/tool-result',params:{structuredContent:{profile,sources,tokens:rows}}})}
w.eval(d.querySelector('script').textContent);
setImmediate(()=>{
  assert.equal(d.documentElement.dataset.theme,'dark');
  for(const rows of [[],tokens,tokens.slice(0,1)]){
    render(rows);
    assert.ok(by('settings').hidden && by('references').hidden);
    assert.equal(by('lookup').hidden,!!rows.length);
    assert.equal(d.querySelectorAll('#reading section').length,rows.length);
    assert.equal(d.querySelectorAll('#credits article').length,rows.length);
    assert.equal(d.querySelectorAll('details[open]').length,0);
    assert.ok(by('reading').compareDocumentPosition(by('footer')) & w.Node.DOCUMENT_POSITION_FOLLOWING);
    if(rows.length){
      assert.equal(d.querySelector('h2 a').href,rows[0].url);
      d.querySelector('.fold summary').click();
      d.querySelector('.words summary').click();
      assert.equal(d.querySelector('.record').textContent,rows[0].citation);
      by('gloss').click();
      assert.equal(d.querySelectorAll('details[open]').length,2);
    }
    by('sources').click();by('customize').click();
    assert.equal(d.querySelectorAll('#choices select').length,sources.length);
    assert.ok(!by('settings').hidden);
    emit({method:'ui/notifications/host-context-changed',params:{theme:'light'}});
    assert.equal(d.documentElement.dataset.theme,'light');
    assert.ok(!by('settings').hidden);
    by('sources').click();
    assert.ok(by('settings').hidden && by('references').hidden);
  }
  w.dispatchEvent(new w.CustomEvent('openai:set_globals',{detail:{globals:{theme:'dark'}}}));
  assert.equal(d.documentElement.dataset.theme,'dark');
  console.log('Theme, setup, inline citation, word study and sources checks passed');
  w.close();
});
