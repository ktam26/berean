import os,sys,tempfile,unittest
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

class ResearchTest(unittest.IsolatedAsyncioTestCase):
    async def test_protocol(self):
        with tempfile.TemporaryDirectory() as d:
            config=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('server.py'))],env={**os.environ,'BEREAN_HOME':d})
            for first in (True,False):
                async with stdio_client(config) as streams,ClientSession(*streams) as c:
                    init=await c.initialize()
                    self.assertIn('Default to an interactive walkthrough',init.instructions)
                    self.assertIn('plain-text request',init.instructions)
                    self.assertIn('brief follow-up',init.instructions)
                    self.assertIn('read and cite both texts',init.instructions)
                    self.assertIn('explicit exegesis',init.instructions)
                    async def query(name,**args):
                        r=await c.call_tool(name,args)
                        self.assertFalse(r.isError,r.content[0].text[:300])
                        self.assertNotIn('github.com', str(r.structuredContent))
                        self.assertNotIn('github.com', str(r.content))
                        for row in r.structuredContent.get('tokens',[])+r.structuredContent.get('entries',[]):
                            if row.get('unavailable'): continue
                            self.assertTrue(r.meta['rawSources'][row['citation']].startswith('https://'))
                        return r.structuredContent
                    catalog=(await c.list_tools()).tools
                    descriptions={t.name:t.description for t in catalog}
                    self.assertIn('show_evidence with sections by default',descriptions['study_passage'])
                    self.assertIn('Default presentation for studies',descriptions['show_evidence'])
                    self.assertEqual({t.name for t in catalog if (t.meta or {}).get('openai/outputTemplate')},
                                     {'list_sources','configure_sources','show_evidence','open_study','search_history'})
                    uri=(await c.list_resources()).resources[0].uri
                    self.assertEqual(str(uri),'ui://berean/study-v14.html')
                    self.assertIn('continuous reading',descriptions['show_evidence'])
                    for tool in catalog:
                        if (tool.meta or {}).get('openai/outputTemplate'):
                            self.assertEqual(tool.meta['openai/outputTemplate'],str(uri))
                            self.assertEqual(tool.meta['ui']['resourceUri'],str(uri))
                    widget=(await c.read_resource(uri)).contents[0]
                    self.assertEqual(widget.meta['ui']['csp']['frameDomains'],['https://www.esv.org'])
                    self.assertEqual(widget.meta['openai/widgetCSP']['connect_domains'],[])
                    self.assertEqual((await c.read_resource('ui://berean/study-v13.html')).contents[0].text,widget.text)
                    previous=(await c.read_resource('ui://berean/study-v11.html')).contents[0]
                    self.assertEqual(previous.text,widget.text)
                    self.assertIn('profile=mcp-app',widget.mimeType)
                    self.assertIn('ui/initialize',widget.text)
                    self.assertIn('research_passage',descriptions)
                    history = next(t for t in catalog if t.name == 'search_history')
                    self.assertTrue(history.annotations.readOnlyHint)
                    self.assertFalse(history.annotations.openWorldHint)
                    if first:
                        result = await query('search_history', author='Augustine', query='grace and free will')
                        self.assertEqual(result['status'], 'found')
                        self.assertEqual(result['kind'], 'history')
                        title = result['results'][0]
                        alt = await query('search_history', author='Spurgeon', reference='Jn 3:16',
                                          query='limitless affection', alternatives=['immeasurable love'])
                        self.assertEqual(alt['matched_query'], 'immeasurable love')
                        self.assertEqual(alt['results'][0]['title'], 'Immeasurable Love')
                        self.assertIn('1885', alt['results'][0]['context'])
                        miss = await query('search_history', author='Calvin', reference='Jn 3:16',
                                           query='limitless affection', alternatives=['immeasurable love'])
                        self.assertEqual(miss['status'], 'no_match')
                        self.assertNotIn('matched_query', miss)
                        exact = await query('search_history', query='all of grace', author='Spurgeon',
                                            alternatives=['immeasurable love'])
                        self.assertNotIn('matched_query', exact)
                        self.assertIn('Ephesians 2:8', exact['results'][0]['references'])
                        self.assertEqual(title['title'], 'A Treatise on Grace and Free Will')
                        self.assertEqual(title['match'], 'title')
                        self.assertTrue(title['url'].startswith('https://numabible.com/'))
                        self.assertTrue(title['catalog_only'])
                        self.assertNotIn('excerpt', title)
                        self.assertEqual(title['license_scope'], 'metadata only')
                        result = await query('search_history', reference='Luke 4:6', author='Irenaeus')
                        row = result['results'][0]
                        self.assertIn('Irenaeus', row['author'])
                        self.assertEqual(row['references'], ['Luke 4:6-7'])
                        self.assertEqual(row['reference_kind'], 'explicit')
                        self.assertIn('tempter', row['context'])
                        editorial = await query('search_history', reference='John 3:8')
                        self.assertEqual(editorial['results'][0]['reference_kind'], 'editorial')
                        none = await query('search_history', reference='Luke 4:3', author='Irenaeus')
                        self.assertEqual(none['status'], 'no_match')
                        absent = await query('search_history', author='Imaginary Author', query='grace')
                        self.assertEqual(absent['status'], 'no_match')
                        self.assertEqual(absent['results'], [])
                        self.assertTrue((await c.call_tool('search_history', {})).isError)
                    share=next(t for t in catalog if t.name=='share_study')
                    self.assertEqual(share.meta['ui']['visibility'],['app'])
                    catalog=await query('list_sources')
                    if not first:
                        self.assertEqual(catalog['profile']['enabled'],['morphgnt'])
                        self.assertFalse((await query('verify_citation',citation=old))['verified'])
                        continue
                    self.assertFalse(catalog['profile']['configured'])
                    noun=(await query('search_lemma',lemma='ἁρπαγμός',source='morphgnt'))['tokens'][0]
                    self.assertEqual((noun['book'],noun['chapter'],noun['verse']),('Philippians',2,6))
                    self.assertTrue((await query('verify_citation',citation=noun['citation']))['verified'])
                    self.assertFalse((await query('verify_citation',citation=noun['citation']+'a'))['verified'])
                    evidence=await query('show_evidence',citations=[noun['citation'],noun['citation']+'x'])
                    self.assertTrue(evidence['compact'])
                    self.assertEqual(evidence['entries'][0]['surface'],noun['surface'])
                    self.assertTrue(evidence['entries'][1]['unavailable'])
                    guided=await query('show_evidence',citations=[noun['citation']],notes=['Greek noun.'])
                    self.assertTrue(guided['walkthrough'])
                    self.assertEqual(guided['entries'][0]['studyNote'],'Greek noun.')
                    self.assertEqual([s['id'] for s in guided['sources']],['morphgnt'])
                    for ids,notes in [([noun['citation']],[]),([noun['citation']+'x'],['Invalid.'])]:
                        self.assertTrue((await c.call_tool('show_evidence',dict(citations=ids,notes=notes))).isError)
                    batch=await query('study_passage',book='Philippians',chapter=2,start=6)
                    ids=[r['citation'] for r in batch['tokens'][:8]]
                    self.assertGreater(len(ids),6)
                    groups=[dict(title='Philippians 2:6',kind='Observation',note='Observe the wording.',refs=list(range(1,len(ids)+1))),
                            dict(title='Revisit',kind='Grammar',note='Examine the verb.',refs=[1,2])]
                    args=dict(citations=ids,sections=groups,title='Philippians 2')
                    result=await c.call_tool('show_evidence',args)
                    self.assertFalse(result.isError,str(result.content)[:300])
                    self.assertGreaterEqual(result.structuredContent['verifiedRecords'],len(ids))
                    self.assertIn('Stop here',result.structuredContent['message'])
                    self.assertEqual(result.meta['fullStudy']['shareInput'],args)
                    self.assertNotIn('Observe the wording',str(result.content))
                    for refs in ([0],[len(ids)+1],[],[1]):
                        args['sections']=[dict(groups[0],refs=refs)]
                        self.assertTrue((await c.call_tool('show_evidence',args)).isError)
                    args.update(sections=groups,citations=ids[:-1]+[ids[-1]+'x'])
                    self.assertTrue((await c.call_tool('show_evidence',args)).isError)
                    senses=(await query("lookup_lexicon",lemma="ἁρπαγμός"))["entries"]
                    self.assertTrue(senses)
                    self.assertTrue((await query('verify_citation',citation=senses[0]['citation']))['verified'])
                    hits=await query('search_forms',source='morphgnt',lemma="ἁρπαγμός",near_lemma='ἡγέομαι')
                    self.assertTrue(hits['tokens'])
                    judges=await query('study_passage',book='Judges',chapter=6,start=14,end=14)
                    self.assertEqual({t['source'] for t in judges['tokens']},{'oshb','lxx','swete'})
                    old=judges['tokens'][0]['citation']
                    await query('configure_sources',preset='Custom',enabled=['morphgnt'],
                                collections={'commentary':'excluded'})
                    hidden = await query('search_history', author='Augustine')
                    self.assertEqual(hidden['status'], 'excluded')
                    self.assertFalse(hidden['results'])
                    self.assertEqual((await query('study_passage',book='Judges',chapter=6,start=14))['tokens'],[])
                    self.assertEqual((await query('search_lemma',source='oshb',lemma='3068'))['tokens'],[])
                    self.assertFalse((await query("lookup_lexicon",lemma="ἁρπαγμός"))["entries"])
                    self.assertFalse((await query("verify_citation",citation=senses[0]["citation"]))["verified"])
                    luke=await query('study_passage',book='Luke',chapter=2,start=41,end=52)
                    self.assertIn('next_offset',luke)
                    part2=await query('study_passage',book='Luke',chapter=2,start=41,end=52,offset=luke['next_offset'])
                    self.assertTrue(part2['tokens'])
                    self.assertFalse({t['citation'] for t in luke['tokens']}&{t['citation'] for t in part2['tokens']})
