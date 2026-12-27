import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import server, study_delivery, study_export


class EditorialTest(unittest.TestCase):
    def test_readings_validate_and_export(self):
        options=[dict(reading='Reading A',reason='Evidence A',refs=[1]),
                 dict(reading='Reading B',reason='Evidence B',refs=[2])]
        group=dict(kind='Interpretation',title='Two readings',takeaway='A simple point.',
                   note='Full note.',refs=[1],alternatives=options,question='Why?',weigh='Compare the context.')
        groups=study_delivery.sections_for([group],2)
        page=study_export.render_study(dict(sections=groups,entries=[
            dict(source='morphgnt',number=i,surface='word') for i in (1,2)],sources=[]))
        for field in ['A simple point.','Full note.','Evidence A','Evidence B','[2]','Compare the context.']:
            self.assertIn(field,page)
        for bad in [[options[0]],[options[0]]*2,[options[0],dict(options[1],refs=[3])]]:
            with self.assertRaises(ValueError):
                study_delivery.sections_for([dict(group,alternatives=bad)],2)

    @unittest.skipUnless(os.getenv('BEREAN_TEST_DB') and os.getenv('EMMAUS_DB_SOURCE'),'Full installation')
    def test_walkthrough(self):
        with tempfile.TemporaryDirectory() as home,patch.object(server,'HOME',Path(home)):
            for name,var in [('library.db','BEREAN_TEST_DB'),('syntax.db','BEREAN_TEST_SYNTAX')]:
                (Path(home)/name).symlink_to(Path(os.environ[var]).resolve())
            for book,ch,v,pos in [('Philippians',2,6,[7]),('Judges',6,14,[8]),('Deuteronomy',8,3,[17]),('Luke',4,3,[6,8,11])]:
                source='morphgnt' if book in ('Luke','Philippians') else 'oshb'
                tokens=[r for r in server.study_passage(book,ch,v)['tokens'] if r['source']==source and r['position'] in pos]
                keys=[r['citation'] for r in tokens]
                group=dict(title=f'{book} {ch}:{v}',kind='Grammar',note='Examine the grammar of '+tokens[-1]['surface'],
                            takeaway='Read the phrase in its setting.',refs=list(range(1,len(keys)+1)))
                study=server.show_evidence(keys,sections=[group])
                payload=server.evidence_result(study)
                rendered=payload.meta['fullStudy']
                section=rendered['sections'][0]
                self.assertTrue(section.get('alternatives'),book)
                sources={rendered['entries'][i-1]['source'] for i in section['refs']}
                self.assertTrue({source,'macula','abbott-smith' if source=='morphgnt' else 'bdb'}<=sources,sources)
                if book=='Luke':
                    self.assertIn('λέγω',[r.get('lemma') for r in rendered['entries'] if r['source']=='abbott-smith'])
                self.assertNotIn('emmaus',sources)
                self.assertNotIn('Read the phrase',str(payload.content))
                self.assertIn('Stop here',payload.structuredContent['message'])
                self.assertIn(section['question'],study_export.render_study(study).replace('&#x27;',"'"))
                self.assertEqual(server.show_evidence(**rendered['shareInput'])['sections'],rendered['sections'])
                print('Reader evidence',book,sorted(sources),len(section['alternatives']),'readings')
            works=next(s for s in server.list_sources()['sources'] if s['id']=='emmaus')['commentators']
            server.configure_sources('Custom',['morphgnt','macula','abbott-smith','emmaus'],
                collections={'commentary':'primary'},commentators={k:'excluded' for k in works if k!='john-gill'})
            explicit=server.show_evidence(keys,sections=[dict(group,kind='Interpretation')])
            notes=[r for r in explicit['entries'] if r.get('kind')=='commentary']
            self.assertEqual([r['work'] for r in notes],['john-gill'])
            self.assertIn('Luke 4:3',notes[0]['locator'])
            print('Reader commentary',notes[0]['locator'])
