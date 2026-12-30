"""Script-free HTML for reading, sharing and printing a verified Berean study."""
from html import escape
from urllib.parse import quote, quote_plus, urlsplit
import re


# A disclosure is a labelled checkbox. Only screen CSS hides the unchecked
# content, so print engines never need to open a closed <details> shadow tree.
_STYLE = """
:root{--ink:#30261c;--muted:#665847;--accent:#854c1c;--line:#dacbb5;--paper:#faf7f0;--panel:#f2edde;
      --serif:ui-serif,"New York",Georgia,serif;color-scheme:light}
@media screen and (prefers-color-scheme:dark){
 :root{color-scheme:dark;--ink:#f6f0e6;--muted:#cdc2b3;--accent:#edba81;--line:#504538;--paper:#191713;--panel:#26231e}
}
*{box-sizing:border-box;min-width:0}
body{margin:auto;padding:2rem clamp(1rem,5vw,3.5rem) 4rem;max-width:52rem;background:var(--paper);
     color:var(--ink);font:1rem/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
header>div{display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap}
.brand{font:bold 1.45rem var(--serif);letter-spacing:-.03em}
a,label{color:var(--accent);text-underline-offset:.2em}
.preview iframe{display:block;width:100%;height:248px;border:1px solid var(--line);border-radius:.6rem;background:white;margin:.5rem 0}
form.screen{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap;margin:1rem 0}
form.screen small{flex-basis:100%;color:var(--muted)}
form.screen select,form.screen button{font:inherit;padding:.55rem .8rem;min-height:44px;max-width:100%;border:1px solid var(--line);border-radius:.5rem;background:var(--panel);color:var(--ink)}
form.screen button{background:var(--accent);color:var(--paper);cursor:pointer;font-weight:600}
#download{border:1px solid var(--line);padding:.65rem 1rem;text-decoration:none;border-radius:.5rem;font-weight:600}
h1,h2{font:500 1.7rem/1.18 var(--serif);margin:.45rem 0 1rem;text-wrap:balance}
h1{font-size:clamp(2rem,6vw,3.1rem);margin:2rem 0 1.2rem;letter-spacing:-.025em}
header{border-bottom:2px solid var(--accent);padding-bottom:1.5rem}
header p,.credit,footer{color:var(--muted);font-size:.87rem}
section,footer{padding:2rem 0;border-bottom:1px solid var(--line)}
.kind{font-size:.75rem;color:var(--accent);text-transform:uppercase;letter-spacing:.12em;font-weight:650}
p{margin:.35rem 0}
.note,.excerpt{white-space:pre-wrap;font:1.18rem/1.65 var(--serif);margin:.75rem 0 1.25rem}
.evidence{position:relative;font-size:.94rem}
.evidence+.evidence{border-top:1px solid var(--line)}
input{position:absolute;width:1px;height:1px;clip-path:inset(50%)}
input:focus-visible+label,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
label{display:flex;gap:.65rem;align-items:baseline;cursor:pointer;padding:.75rem .25rem;font-weight:550}
label::after{content:"+";margin-left:auto;font-size:1.25rem;line-height:1}
input:checked+label::after{content:"−"}
label:hover,#download:hover{background:var(--panel)}
.record{padding:1rem clamp(.7rem,3vw,1.5rem);background:var(--panel);border-left:2px solid var(--accent);margin-bottom:.8rem}
@media screen{input:not(:checked)~.record{display:none}}
.excerpt{font-size:1.12rem;margin:0 0 .75rem}
.excerpt[dir=rtl]{font-size:1.35rem}
dl{margin:0 0 .75rem}
dl div{display:grid;grid-template-columns:min(33%,9rem) 1fr;gap:.7rem;padding:.17rem 0}
dt{color:var(--muted)}
dd{margin:0;white-space:pre-wrap}
.annotation{padding:.6rem 0;border-top:1px solid var(--line)}
footer h2,footer strong{color:var(--ink)}
footer article{margin-top:1.25rem}
@media print{
 @page{margin:18mm}
 :root{--ink:black;--accent:#422b1a;--muted:#333;--paper:white;--panel:white}
 body{max-width:none;padding:0;font-size:10pt}
 .screen,input,label::after{display:none}
 .record{display:block;padding:.25rem 0 .25rem .8rem}
 label{display:block;padding:.5rem 0}
 label b{margin-right:.4em}
 h1{font-size:22pt;margin:.7rem 0}
 h2{font-size:16pt;margin:.2rem 0}
 .excerpt,.note,.excerpt[dir=rtl]{font-size:12pt;line-height:1.5}
 section,header,footer{padding:.85rem 0}
 .kind,h1,h2,h3,label{break-after:avoid}
 dl div,footer article,.annotation{break-inside:avoid}
 p{orphans:3;widows:3}
}
"""

_FIELDS = (
    ('lemma','Lemma'), ('lemma_origin','Lemma source'), ('strong','Strong’s'),
    ('strongs','Strong’s'), ('translit','Transliteration'), ('transliteration','Transliteration'),
    ('gloss','Gloss'), ('gloss_origin','Gloss source'), ('grammar','Grammar'),
    ('morph','Source tag'), ('derivation','Derivation'), ('pronunciation','Pronunciation'),
    ('kjv_usage','KJV usage'), ('range_note','Range note'), ('end_verse','Final verse'),
    ('language_name','Language'),
)
_SYNTAX = (
    ('lemma','Lemma'), ('english','Cherith gloss'), ('transliteration','Transliteration'),
    ('role','Role'), ('group','Group'), ('frame','Frame'), ('referent','Referent'),
    ('subjref','Subject'), ('SenseNumber','Sense'), ('greek','Greek'),
    ('greekstrong','Greek Strong’s'), ('lexdomain','Lexical domain'), ('coredomain','Core domain'),
    ('contextualdomain','Context domain'), ('node','Node'), ('path','Clauses'),
)


def _text(value):
    return escape(str(value)) if isinstance(value, (str, int, float)) else ''


def _link(url, caption):
    """Keep only public HTTPS references. The installed editions need no queries."""
    if not isinstance(url, str) or any(c.isspace() or c in '\\<>"' for c in url):
        return ''
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or not parts.hostname or parts.username is not None or (parts.query and url!='https://www.crosswire.org/sword/modules/ModInfo.jsp?modName=TDavid'):
            return ''
    except ValueError:
        return ''
    return f'<a rel="noreferrer noopener" href="{escape(url)}">{caption}</a>'


def _fields(row, fields):
    items = ''.join(f'<div><dt>{label}</dt><dd dir="auto">{_text(row[key])}</dd></div>'
                    for key, label in fields if row.get(key) not in (None, ''))
    return f'<dl>{items}</dl>' if items else ''


def _annotations(items):
    if not items:
        return ''
    output = ['<h3>Word annotations</h3>']
    for item in items:
        path = ' / '.join(f'#{n} {rule} {kind}'.strip() for n, rule, kind in item.get('clauses', []))
        output.append(f'<div class="annotation"><b>{_text(item.get("word"))} '
                      f'<bdi>{_text(item.get("form"))}</bdi></b>'
                      + _fields(dict(item, path=path), _SYNTAX) + '</div>')
    return ''.join(output)


def _locator(row, source):
    if row.get('locator'):
        parts = [row['locator']]
        if row.get('kind') == 'historical':
            parts.insert(0, row['author'])
        if row.get('title') and row['title'] not in row['locator']:
            parts.insert(0, row['title'])
    else:
        parts = [source.get('title') or row.get('edition')]
        if row.get('book'):
            parts.extend([f"{row['book']} {row['chapter']}:{row['verse']}", f"word {row['position']}"])
        else:
            parts.append(row.get('lemma'))
            if row.get('page'):
                parts.append(f"p. {row['page']}")
            if row.get('sense'):
                parts.append('entry outline' if row['sense']=='entry outline' else f"sense {row['sense']}")
    if row.get('surface'):
        parts.append(row['surface'])
    return ' · '.join(f'<bdi>{_text(value)}</bdi>' for value in parts if value)


def _credits(item, source=None):
    source = source or {}
    values = [_text(item[k]) for k in ('edition', 'attribution', 'license')
              if item.get(k) and item[k] != source.get(k)]
    link = _link(item.get('url'), 'View source' if source else 'Source website')
    return '<p class="credit">' + ' · '.join(filter(None, [*values, link])) + '</p>'


def _evidence(row, source, uid):
    direction = 'rtl' if row.get('direction') == 'rtl' or row.get('source') == 'oshb' else 'auto'
    language = row.get('language') or {'oshb':'he', 'morphgnt':'grc', 'lxx':'grc', 'swete':'grc'}.get(row.get('source'))
    lang = f' lang="{_text(language)}"' if language else ''
    body = row.get('body') or row.get('text') or row.get('surface')
    number = _text(row['number'])
    return f"""<article class="evidence" data-number="{number}">
<input type="checkbox" id="{uid}" aria-controls="{uid}-body">
<label for="{uid}"><b>[{number}]</b><span>{_locator(row, source)}</span></label>
<div class="record" id="{uid}-body">
<p class="excerpt" dir="{direction}"{lang}>{_text(body)}</p>
{_fields(row, _FIELDS)}{_annotations(row.get('analysis'))}{_credits(row, source)}
</div></article>"""


BASE_POLICY="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
PREVIEW_POLICY=BASE_POLICY.replace("form-action 'none'", "form-action 'self'; frame-src https://www.esv.org/crossref/")


def crossref(data, preview):
    # Mirror the widget: use chapters for Hebrew to avoid shifted English numbering.
    refs={}
    reading=data.get('reading') or {}
    if reading and re.fullmatch(r'(?:[1-3] )?[A-Za-z ]+ [0-9]+:[0-9]+(?:–[0-9]+)?',reading.get('label','')):
        refs[reading['label'].replace('Psalms ', 'Psalm ').replace('–','-')]=None
    for r in data['entries']:
        book, chapter, verse = r.get('book'), r.get('chapter'), r.get('verse')
        if not r.get('surface') or r.get('source') not in ('oshb','morphgnt'):
            continue
        if not isinstance(book,str) or not re.fullmatch(r'(?:[1-3] )?[A-Za-z]+(?: [A-Za-z]+)*', book):
            continue
        if type(chapter) is not int or not 1 <= chapter <= 150:
            continue
        if book == reading.get('book') and chapter == reading.get('chapter') and refs:
            if any((v['native'] if r['source']=='oshb' else v['verse']) == verse for v in reading['verses']):
                continue
        ref=('Psalm' if book=='Psalms' else book)+' '+str(chapter)
        if r['source']=='morphgnt' and type(verse) is int and verse>0:
            ref+=':'+str(verse)
        refs[ref]=None
    if not refs:
        return ''
    choices = {str(i):ref for i,ref in enumerate(refs)}
    options = ''.join(f'<option value="{i}"{" selected" if preview==i else ""}>{ref}</option>'
                      for i,ref in choices.items())
    control = (f'<form class="screen" id="esv" action="#esv" method="get">'
               f'<select name="preview" aria-label="ESV passage">{options}</select>'
               '<button type="submit">Preview ESV</button></form>')
    if preview not in choices:
        return control
    ref=choices[preview]
    url='https://www.esv.org/'
    return (control + f'<aside class="screen preview"><strong>{ref} · ESV</strong> · '
            f'<a href="{url}{quote_plus(ref)}/" target="_blank" rel="noopener noreferrer">Read on ESV.org ↗</a> · '
            '<a href="?preview=off#esv">Close</a>'
            f'<iframe title="{ref} · ESV" src="{url}crossref/{quote(ref)}/" referrerpolicy="no-referrer" '
            'sandbox="allow-scripts allow-same-origin allow-popups allow-popups-to-escape-sandbox"></iframe></aside>')


def render_study(data, hosted=False, *, reader=False, preview=None):
    """Project only shareable fields from server-verified study records into HTML."""
    title = _text(data.get('title') or 'Bible study')
    sources = {s['id']: s for s in data['sources']}
    entries = {row['number']: row for row in data['entries']}
    download = '<a id="download" class="screen" href="?download=1" download>Download HTML</a>' if hosted else ''
    form = crossref(data,preview) if hosted and reader else ''
    policy = PREVIEW_POLICY if form else BASE_POLICY
    parts = [f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta name="robots" content="noindex, nofollow">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<title>{title} · Berean Study</title><style>{_STYLE}</style></head>
<body><header><div><span class="brand">Berean Study</span>{download}</div>
<h1 dir="auto">{title}</h1>
<p class="screen">Open a numbered reference to read the evidence. Use Print or Save as PDF to include every record. Turn off browser headers and footers to keep the page address private.</p>
{form}</header><main>"""]
    used = {}
    reading = data.get('reading')
    if reading:
        parts.append(f'<section><h2>{_text(reading["label"])} · {_text(reading["translation"])}</h2>')
        for verse in reading['verses']:
            parts.append(f'<details><summary dir="auto"><sup>{verse["verse"]}</sup> {_text(verse["body"])}</summary>')
            for word in verse['words']:
                parts.append(f'<p><bdi>{_text(word["surface"])}</bdi> · {_text(word["grammar"])} · {_text(word["citation"])}</p>')
            parts.append(f'<small>{_text(verse["locator"])} · {_text(verse["citation"])}</small></details>')
        parts.append(f'<p>{_text(reading.get("notice",""))}</p><small>{_text(reading.get("attribution",""))}</small></section>')
    for index, section in enumerate(data['sections'], 1):
        kind = _text(section.get('kind')).replace('_', ' ')
        lead=f'<p dir="auto"><strong>{_text(section["takeaway"])}</strong></p>' if section.get('takeaway') else ''
        parts.append(f'<section><div class="kind">{index:02} &nbsp; {kind}</div>'
                     f'<h2 dir="auto">{_text(section.get("title"))}</h2>{lead}'
                     f'<p class="note" dir="auto">{_text(section.get("note"))}</p>')
        refs=list(section['refs'])
        if section.get('alternatives'):
            parts.append(f'<h3>{_text(section.get("question") or "Other readings")}</h3>')
            for alt in section['alternatives']:
                refs.extend(alt['refs'])
                markers=' '.join(f'[{int(n)}]' for n in alt['refs'])
                parts.append(f'<p><strong>{_text(alt["reading"])}</strong> '
                             f'{_text(alt["reason"])} <small>{markers}</small></p>')
            if section.get('weigh'):
                parts.append(f'<p>{_text(section["weigh"])}</p>')
        if section.get('coverage'):
            parts.append(f'<p class="credit">{_text(section["coverage"])}</p>')
        for position, ref in enumerate(dict.fromkeys(refs), 1):
            row = entries[ref]
            source = sources.get(row['source'], {})
            if source:
                used[row['source']] = source
            parts.append(_evidence(row, source, f'ref-{index}-{position}'))
        parts.append('</section>')
    parts.append('</main><footer id="credits"><h2>Sources and credits</h2>'
                 '<p>Berean checked the records against the installed editions. The study notes reflect interpretation.</p>')
    for source in used.values():
        parts.append(f'<article><strong>{_text(source.get("title"))}</strong>{_credits(source)}</article>')
    parts.append('</footer></body></html>')
    return '\n'.join(parts)
