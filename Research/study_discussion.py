"""Supplement a relevant observation with a sourced editorial question, if one exists."""
from collections import Counter
import study_questions

def attach(api,rows,groups):
    if any(g.get('alternatives') for g in groups):
        return
    # Use the main passage, never manufacture a debate from an incidental parallel.
    anchors=[(row['book'],row['chapter']) for row in rows
             if row.get('source') in ('morphgnt','oshb') and row.get('book')]
    if not anchors:
        return
    (book,chapter),_=Counter(anchors).most_common(1)[0]
    indexed={r['number']:r for r in rows}
    ids={r['citation']:r['number'] for r in rows}
    tried=set()
    for group in groups:
        for ref in group['refs']:
            row=indexed[ref]
            if (row.get('book'),row.get('chapter'))!=(book,chapter) or not row.get('verse'):
                continue
            verse=row['verse']
            if verse in tried or len(tried)>=12:
                continue
            tried.add(verse)
            for item in study_questions.questions(api,book,chapter,verse,verse):
                if item.get('verse')!=verse or not set(item['citations']).intersection(indexed[i]['citation'] for i in group['refs']):
                    continue
                extra=list(dict.fromkeys(k for k in item['citations'] if k not in ids))
                if len(rows)+len(extra)>128:
                    continue
                additions=[]
                for key in extra:
                    result=api.verify_citation(key)
                    match=next((r for r in result.get('tokens',[])+result.get('entries',[])
                                if r.get('citation')==key),None)
                    if not result.get('verified') or not match:
                        break
                    additions.append(dict(match,number=len(rows)+len(additions)+1))
                if len(additions)!=len(extra):
                    continue
                ids.update({r['citation']:r['number'] for r in additions})
                rows.extend(additions)
                group['refs']=list(dict.fromkeys(group['refs']+[ids[k] for k in item['citations']]))
                group.update(question=item['question'],weigh=item['weigh'],alternatives=[
                    dict(reading=a['reading'],reason=a['reason'],refs=[ids[k] for k in a['citations']])
                    for a in item['alternatives']])
                return
