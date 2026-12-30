"""Offline contract tests for passage research. Run from Research with unittest."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class PsalmNumbers(unittest.TestCase):
    def setUp(self):
        modules = dict(preferences=SimpleNamespace(permitted=lambda *args: True),
                       research=SimpleNamespace(TEXTS=['oshb']),
                       study_questions=SimpleNamespace(questions=lambda *a, **kw: []))
        mock = patch.dict(sys.modules, modules)
        mock.start()
        self.addCleanup(mock.stop)
        spec = importlib.util.spec_from_file_location(
            'number_test', Path(__file__).with_name('study_research.py'))
        self.study = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.study)
        self.calls = []

    def active(self, profile):
        return ['oshb', 'macula']

    def study_passage(self, book, chapter, start, end=None):
        self.calls.append(('text', chapter, start, end))
        tokens = [dict(book='Psalms', chapter=chapter, verse=v, requested_verse=v,
                       source='oshb', position=1, surface='word', lemma='lemma',
                       grammar='verb imperative', citation=f'native-{v}')
                  for v in range(start, (end or start)+1)]
        return dict(tokens=tokens, warnings=[], missing_verses={},
                    profile=dict(guidance='', commentators={}, collections=dict(commentary='primary')),
                    sources=[dict(id='oshb', edition='WLC'), dict(id='emmaus', commentators=['test'])])

    def emmaus_study(self, kind, **kw):
        self.calls.append((kind, kw['chapter'], kw['start'], kw.get('end')))
        return dict(entries=[dict(target='Psalms 51:1')] if kind == 'cross_refs' else [])

    def compare_passages(self, left, right):
        return dict(shared=[])

    def syntax_study(self, book, chapter, verse):
        self.calls.append(('syntax', chapter, verse))
        return dict(entries=[])

    def test_all_eleven_verses(self):
        result = self.study.gather(self, 'Psalm', 46, 1, 11, numbering='english')
        self.assertEqual([r['verse'] for r in result['verses']], list(range(2, 13)))
        self.assertEqual([r['requested_verse'] for r in result['verses']], list(range(1, 12)))
        self.assertIn(('commentary', 46, 1, 11), self.calls)

    def test_focus_and_references(self):
        result = self.study.gather(self, 'Psalms', 46, 1, 11, 10, 1, numbering='english')
        self.assertEqual(result['sampled_verses'], [10])
        self.assertEqual(result['passage']['focus_verse'], 10)
        self.assertEqual(result['lexical'][0]['citation'], 'native-11')
        self.assertIn(('syntax', 46, 11), self.calls)
        self.assertIn(('commentary', 46, 10, 10), self.calls)
        self.assertIn(('cross_refs', 46, 10, None), self.calls)
        self.assertIn(('text', 51, 3, None), self.calls)

    def test_default_is_english(self):
        result = self.study.gather(self, 'Psalms', 46, 10)
        self.assertEqual(result['verses'][0]['verse'], 11)
        self.assertEqual(result['passage']['numbering'], 'english')
        self.assertIn(('cross_refs', 46, 10, None), self.calls)

    def test_shared_verse_commentary(self):
        result = self.study.gather(self, 'Psalms', 13, 6, numbering='hebrew')
        self.assertIsNone(result['verses'][0]['english_verse'])
        self.assertIn(('commentary', 13, 5, 6), self.calls)
        self.assertFalse(any(k[0] == 'cross_refs' for k in self.calls))

    def test_hebrew_retains_heading(self):
        result = self.study.gather(self, 'Psalms', 46, 1, numbering='hebrew')
        self.assertEqual(result['verses'][0]['verse'], 1)
        self.assertIsNone(result['verses'][0]['english_verse'])
        self.assertFalse(any(k[0] in ('commentary', 'cross_refs') for k in self.calls))

    def test_mapping_boundaries(self):
        for ch, native in [(23, 1), (46, 2), (51, 3), (119, 1)]:
            result = self.study.gather(self, 'Psalms', ch, 1, numbering='english')
            self.assertEqual(result['verses'][0]['verse'], native)
        for ch, v in [(13, 5), (46, 0), (46, 12), (51, 20), (119, 177), (151, 1)]:
            with self.assertRaises(ValueError):
                self.study.gather(self, 'Psalms', ch, v, numbering='english')


if __name__ == '__main__':
    unittest.main()
