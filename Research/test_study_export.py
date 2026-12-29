import re
import unittest
from html.parser import HTMLParser

from study_export import render_study


class Markup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def attrs(self, tag, key):
        return [a[key] for t, a in self.tags if t == tag and key in a]


class StudyExportTest(unittest.TestCase):
    def setUp(self):
        self.study = dict(
            title='Two readings & a question', profile={'email': 'private@example.net'},
            sections=[
                dict(title='The form', kind='Grammar', note='Line one.\nLine two.', refs=[2, 1]),
                dict(title='The reading', kind='Interpretation', note='Compare the forms.', refs=[1]),
            ],
            entries=[
                dict(number=1, source='oshb', book='Judges', chapter=6, verse=14, position=3,
                     surface='לֵךְ', lemma='3212', strong='H3212', morph='HVqv2ms',
                     grammar='Imperative', citation='private|digest', url='https://example.org/text#L3'),
                dict(number=2, source='lex', lemma='λόγος', sense='II', page=42, text='Full definition.',
                     attribution='Individual credit', license='Record license'),
            ],
            sources=[
                dict(id='oshb', title='Hebrew Bible', edition='WLC', attribution='Open Scriptures',
                     license='CC BY 4.0', url='https://example.org/text'),
                dict(id='lex', title='Lexicon'),
                dict(id='private-catalog', title='Unrelated collection'),
            ],
        )

    def test_reused_references_keep_numbers_and_independent_controls(self):
        html = render_study(self.study)
        markup = Markup(html)
        self.assertEqual(markup.attrs('article', 'data-number'), ['2', '1', '1'])
        self.assertEqual(markup.attrs('input', 'id'), markup.attrs('label', 'for'))
        self.assertEqual(len(set(markup.attrs('input', 'id'))), 3)
        self.assertTrue(set(markup.attrs('input', 'aria-controls')) <= set(markup.attrs('div', 'id')))
        self.assertEqual(html.count('Imperative'), 2)
        self.assertEqual(html.count('dir="rtl" lang="he"'), 2)
        for value in ('Judges 6:14', 'word 3', 'לֵךְ', 'H3212', 'HVqv2ms', 'λόγος', 'sense II', 'p. 42',
                      'Full definition.', 'Line one.\nLine two.', 'Individual credit', 'Record license',
                      'WLC', 'Open Scriptures', 'CC BY 4.0', 'https://example.org/text#L3'):
            self.assertIn(value, html)
        for value in ('private@example.net', 'private-catalog', 'Unrelated collection', 'private|digest'):
            self.assertNotIn(value, html)

    def test_hosted_link_and_print_disclosures(self):
        hosted = render_study(self.study, hosted=True)
        offline = render_study(self.study)
        self.assertIn('?download=1', Markup(hosted).attrs('a', 'href'))
        self.assertNotIn('?download=1', offline)
        self.assertIn('Save as PDF', offline)
        self.assertRegex(offline, r'@media screen\{input:not\(:checked\)~\.record\{display:none')
        self.assertRegex(offline, re.compile(r'@media print.*\.record\{display:block', re.S))

    def test_untrusted_text_and_links(self):
        self.study['title'] = '</title><script>alert(1)</script>'
        self.study['sections'][0]['note'] = '</p><img src=x onerror="alert(1)">'
        self.study['entries'][0].update(language='he" onclick="hi', url='javascript:alert(1)')
        self.study['entries'][1].update(url='https://example.org/?token=private')
        self.study['sources'][0].update(url='https://name:secret@example.net/path')
        self.study['sources'][1].update(url='https://[bad')
        html = render_study(self.study)
        markup = Markup(html)
        self.assertIn('&lt;/title&gt;', html)
        self.assertFalse(markup.attrs('a', 'href'))
        for tag, attrs in markup.tags:
            self.assertNotIn(tag, ('script', 'iframe', 'img', 'link', 'form'))
            self.assertFalse(any(k.startswith('on') for k in attrs))

    def test_full_text_and_syntax(self):
        self.study['entries'][1].update(
            title='MACULA', locator='Luke 4:18', body='First line.\n' * 5000 + 'Last line.',
            analysis=[dict(word=1, form='πνεῦμα', english='Spirit', role='subject',
                           clauses=[[2, 'test', 'finite']], frame='annotation & detail')],
        )
        html = render_study(self.study)
        for value in ('Last line.', 'πνεῦμα', 'Spirit', 'subject', '#2 test finite',
                      'annotation &amp; detail', 'Luke 4:18'):
            self.assertIn(value, html)


if __name__ == '__main__':
    unittest.main()

class PreviewTest(unittest.TestCase):
    def test_preview(self):
        fixture=StudyExportTest()
        fixture.setUp()
        data=fixture.study
        data['entries'] += [dict(number=n,source=s,book=b,chapter=c,verse=v,surface='x')
            for n,s,b,c,v in [(3,'morphgnt','Luke',4,3),(4,'oshb','Psalms',46,11),
                              (5,'morphgnt','Luke',4,3),(6,'oshb','"><script>',1,1)]]
        for index,ref in enumerate(['Judges%206','Luke%204%3A3','Psalm%2046']):
            html=render_study(data,hosted=True,reader=True,preview=str(index))
            self.assertEqual(Markup(html).attrs('iframe','src'),['https://www.esv.org/crossref/'+ref+'/'])
            self.assertIn('no-referrer',html)
            self.assertNotIn('<script',html)
        for args in [dict(hosted=True,reader=True),dict(hosted=True,reader=True,preview='3'),
                     dict(hosted=True,reader=True,preview='../'),dict(hosted=True,preview='0'),dict(reader=True,preview='0')]:
            self.assertNotIn('<iframe',render_study(data,**args))
