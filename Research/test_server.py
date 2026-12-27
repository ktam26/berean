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
                    self.assertIn('show_evidence with notes by default',descriptions['study_passage'])
                    self.assertIn('Default presentation for studies',descriptions['show_evidence'])
                    self.assertEqual({t.name for t in catalog if (t.meta or {}).get('openai/outputTemplate')},
                                     {'list_sources','configure_sources','show_evidence','open_study'})
                    uri=(await c.list_resources()).resources[0].uri
                    widget=(await c.read_resource(uri)).contents[0]
                    self.assertIn('profile=mcp-app',widget.mimeType)
                    self.assertIn('ui/initialize',widget.text)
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
                    senses=(await query("lookup_lexicon",lemma="ἁρπαγμός"))["entries"]
                    self.assertTrue(senses)
                    self.assertTrue((await query('verify_citation',citation=senses[0]['citation']))['verified'])
                    hits=await query('search_forms',source='morphgnt',lemma="ἁρπαγμός",near_lemma='ἡγέομαι')
                    self.assertTrue(hits['tokens'])
                    judges=await query('study_passage',book='Judges',chapter=6,start=14,end=14)
                    self.assertEqual({t['source'] for t in judges['tokens']},{'oshb','lxx','swete'})
                    old=judges['tokens'][0]['citation']
                    await query('configure_sources',preset='Custom',enabled=['morphgnt'])
                    self.assertEqual((await query('study_passage',book='Judges',chapter=6,start=14))['tokens'],[])
                    self.assertEqual((await query('search_lemma',source='oshb',lemma='3068'))['tokens'],[])
                    self.assertFalse((await query("lookup_lexicon",lemma="ἁρπαγμός"))["entries"])
                    self.assertFalse((await query("verify_citation",citation=senses[0]["citation"]))["verified"])
                    luke=await query('study_passage',book='Luke',chapter=2,start=41,end=52)
                    self.assertIn('next_offset',luke)
                    part2=await query('study_passage',book='Luke',chapter=2,start=41,end=52,offset=luke['next_offset'])
                    self.assertTrue(part2['tokens'])
                    self.assertFalse({t['citation'] for t in luke['tokens']}&{t['citation'] for t in part2['tokens']})
