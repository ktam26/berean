"""Per-reader source policies for the Emmaus library."""
DEFAULTS = dict(commentary='request', guides='request', dictionary='request',
                topics='request', plans='request', cross_refs='primary')
LEVELS = ('primary','secondary','request','excluded')
HISTORICAL = ('john-calvin', 'charles-haddon-spurgeon', 'keil-delitzsch')
GUIDES = ('chapter_guide','book_guide')


def defaults(p,core):
    choices=core.get('translations',[])
    if p.get('translation') not in choices:
        p['translation']='BSB' if 'BSB' in choices else next(iter(choices),'')
    p['collections']={**DEFAULTS,**p.get('collections',{})}
    p.setdefault('commentators',{})
    return p


def update(current,core,translation,collections,commentators):
    p={k:current[k] for k in ('translation','collections','commentators')}
    if translation is not None:
        if translation not in core.get('translations',[]):
            raise ValueError("Choose an installed translation")
        p['translation']=translation
    if collections is not None:
        if not set(collections)<=set(DEFAULTS) or not set(collections.values())<=set(LEVELS):
            raise ValueError("Invalid study collection preference")
        p['collections']={**p['collections'],**collections}
    if commentators is not None:
        if (not set(commentators)<=(set(core.get('commentators',[])) | set(HISTORICAL))
                or not set(commentators.values())<=set(LEVELS)):
            raise ValueError("Choose installed commentators and valid source levels")
        p['commentators']=dict(commentators)
    return p


def permitted(p,kind,requested=True,author=None):
    if 'emmaus' not in p['enabled']:
        return False
    collection='guides' if kind in GUIDES else kind
    levels=[p['levels'].get('emmaus','primary') if 'levels' in p else 'primary',
            p['collections'].get(collection,'primary')]
    if author:
        levels.append(p['commentators'].get(author,'primary'))
    return 'excluded' not in levels and (requested or 'request' not in levels)


def permitted_record(p,row):
    author=row.get('work') or row.get('guide_source')
    return permitted(p,row['kind'],True,author)
