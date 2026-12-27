"""Editorial questions for study. Citations document the wording, not an interpretation."""
from collections import defaultdict
from itertools import combinations

import research
import study_research


# Each reading identifies its own evidence in one edition. Check both the position
# and the lemma (OSHB Strong's key) before using a prompt, even for familiar texts.
_PROMPTS = {
    ('morphgnt', 'Luke', 4, 3): (
        'What does the devil’s “if” ask Jesus to do with his identity as Son?',
        ('Prove the claim.',
         'Putting sonship in an if-clause before the command to speak invites Jesus to demonstrate who he is.',
         {5:'διάβολος', 6:'εἰ', 7:'υἱός', 8:'εἰμί', 10:'θεός', 11:'λέγω'}),
        ('Act on a premise granted for the argument.',
         'The speaker can concede sonship for the sake of the challenge and press Jesus to use it to turn a stone into bread.',
         {6:'εἰ', 7:'υἱός', 8:'εἰμί', 11:'λέγω', 13:'λίθος', 16:'γίνομαι', 17:'ἄρτος'}),
        'The indicative εἶ (“you are”) after εἰ (“if”) leaves the speaker’s convictions open. What would translating “if” as “since” decide for the reader?'),
    ('morphgnt', 'Luke', 4, 6): (
        'How much of the devil’s claim to authority does the narrator endorse?',
        ('The offer may draw on real but delegated power.',
         'The speaker describes the authority as handed over to him. Even on his own account he received it.',
         {9:'ἐξουσία', 17:'ἐγώ', 18:'παραδίδωμι'}),
        ('The offer may exaggerate his freedom to give it away.',
         'The devil himself moves from receiving authority to claiming that he can give it to whomever he wishes.',
         {2:'λέγω', 5:'διάβολος', 18:'παραδίδωμι', 20:'ὅς', 21:'ἄν', 22:'θέλω', 23:'δίδωμι'}),
        'The passive leaves the giver unnamed. Separate the claim of a transfer from the claim of unrestricted disposal. Could one be true without the other?'),
    ('morphgnt', 'Luke', 4, 13): (
        'How far ahead does “until a time” point?',
        ('The phrase leaves the interval open.',
         'The language of completing the tests and departing closes this scene. The time limit can simply mark a temporary absence.',
         {2:'συντελέω', 3:'πᾶς', 4:'πειρασμός', 7:'ἀφίσταμαι', 10:'ἄχρι', 11:'καιρός'}),
        ('The ending anticipates another opportunity.',
         'Qualifying the devil’s departure with ἄχρι καιροῦ (“until a time”) can direct attention to the next occasion for a challenge.',
         {6:'διάβολος', 7:'ἀφίσταμαι', 10:'ἄχρι', 11:'καιρός'}),
        'Both readings leave room for a return. Which later scene, if any, supplies enough evidence to identify the occasion? This phrase alone names none.'),
    ('morphgnt', 'Philippians', 2, 6): (
        'What does Christ decline to do in relation to equality with God?',
        ('Seize equality as a prize.',
         'If ἁρπαγμός evokes an act of grasping, the negative judgment can concern an attempt to acquire equality.',
         {6:'οὐ', 7:'ἁρπαγμός', 8:'ἡγέομαι', 10:'εἰμί', 11:'ἴσος', 12:'θεός'}),
        ('Exploit equality for his own advantage.',
         'The description of already being in God’s form invites a reading about how to use a status he has.',
         {3:'μορφή', 4:'θεός', 5:'ὑπάρχω', 6:'οὐ', 7:'ἁρπαγμός', 8:'ἡγέομαι', 11:'ἴσος', 12:'θεός'}),
        'How closely does “form of God” correspond to “equality with God”? Test each reading against the contrast that follows. The noun’s form alone cannot settle the idiom.'),
    ('oshb', 'Judges', 6, 14): (
        'What strength does “this strength of yours” point to?',
        ('A capacity Gideon already has.',
         'The possessive ending addresses the strength as his, and “this” may point to something already apparent in him.',
         {5:'3212', 6:'3581b', 7:'2088'}),
        ('Strength that comes with the commission.',
         'The command to go and deliver Israel ends with a question about who sent him. That question can ground his confidence in the sender.',
         {3:'3068', 5:'3212', 6:'3581b', 8:'3467', 10:'3478', 13:'3808', 14:'7971'}),
        'The possessive tells us whose strength is in view. Does it also tell us where that strength comes from? Consider how the closing question bears on the command.'),
    ('oshb', 'Deuteronomy', 8, 2): (
        'What is the wilderness test meant to reveal?',
        ('An inward disposition.',
         'The purpose of testing is expressed in terms of knowing what is in the heart.',
         {12:'4057b', 15:'5254', 16:'3045', 19:'3824'}),
        ('Faithfulness made visible in action.',
         'The question of whether Israel will keep the commandments gives the test an observable measure.',
         {15:'5254', 19:'3824', 20:'8104', 21:'4687', 22:'518a', 23:'3808'}),
        'Read the final question as a possible explanation of “what is in your heart.” How does that affect the relationship between motive and conduct?'),
    ('oshb', 'Deuteronomy', 8, 3): (
        'What does living by everything that comes from the LORD’s mouth mean here?',
        ('Trust the provision God decrees.',
         'The sequence moves from hunger to being fed with manna. Life can depend on God’s provision even when ordinary bread is unavailable.',
         {2:'7456', 3:'398', 5:'4478a', 17:'3899', 18:'905', 19:'2421', 24:'4161', 25:'6310', 26:'3068'}),
        ('Attend to the full scope of God’s instruction.',
         'The stated purpose is to teach, and “everything” broadens the lesson beyond this particular meal to what God speaks.',
         {12:'4616', 13:'3045', 23:'3605', 24:'4161', 25:'6310', 26:'3068', 27:'2421'}),
        'What does the manna explain directly, and what further application needs support from the surrounding commands? The qualification “alone” matters.'),
}


def _question(verse, question, readings, weigh):
    ids = list(dict.fromkeys(key for item in readings for key in item['citations']))
    return dict(verse=verse, kind='editorial', question=question, alternatives=readings,
                weigh=weigh, citations=ids)


def _specific(row, prompt):
    question, first, second, weigh = prompt
    words = {t['position']: t for t in row}
    readings = []
    for reading, reason, expected in (first, second):
        if any(i not in words or study_research._lemma(words[i]) != term
               for i, term in expected.items()):
            return None
        readings.append(dict(reading=reading, reason=reason,
                             citations=[words[i]['citation'] for i in expected]))
    return _question(row[0]['requested_verse'], question, readings, weigh)


def _repetition(words):
    # Ask about actual recurrence across verses. Avoid inferring a literary
    # device from a count, or comparing separate editions by token position.
    occurrences = defaultdict(dict)
    for t in words:
        key = study_research._lemma(t)
        if (key and key not in ('εἰμί', 'λέγω', 'γίνομαι', 'πᾶς', 'αὐτός', '559', '1961', '3068', '3605')
                and study_research._content(t) and 'proper noun' not in t['grammar'].lower()):
            occurrences[key].setdefault(t['requested_verse'], t)
    # Require a second shared word. Give priority to pairs with broader
    # verbal overlap, but leave its significance open.
    pairs = defaultdict(list)
    for matches in occurrences.values():
        for a, b in combinations(matches.values(), 2):
            pairs[a['requested_verse'], b['requested_verse']].append((a, b))
    shared = max(pairs.values(), key=len, default=[])
    if len(shared) < 2:
        return None
    (a, b), (c, d) = shared[:2]
    ids = [t['citation'] for t in (a, c, b, d)]
    return _question(a['requested_verse'],
        f"Does verse {b['verse']} deliberately recall verse {a['verse']}?",
        [dict(reading='The wording invites comparison.',
              reason=(f"The words {a['surface']} and {c['surface']} recur as {b['surface']} and {d['surface']}. "
                      "A pair of shared terms gives more reason to compare the lines than a single word would."),
              citations=ids),
         dict(reading='The repetition follows naturally from the subject.',
              reason=(f"If both lines need the same terms for the subject at hand, the return of {b['surface']} "
                      f"and {d['surface']} may simply keep the reader oriented."),
              citations=ids)],
        'Compare who acts, what changes and how the words fit together. Does reading the two lines together bring out a contrast or development?')


def questions(api, book, chapter, start, end=None, *, tokens=None):
    """Return up to three prompts within study_scope, using automatic text permissions."""
    end = start if end is None else end
    if tokens is None:
        page, tokens = study_research._read(api, book, chapter, start, end)
        profile = page['profile']
    else:
        with api.library() as db:
            profile = api.state(db)['profile']
    active = api.active(profile)
    tokens = [t for t in tokens if t['source'] in active and t['source'] in research.TEXTS
              and t['requested_chapter'] == chapter and start <= t['requested_verse'] <= end]
    available = {t['source'] for t in tokens}
    if not available:
        return []
    source = min(available, key=lambda s: (profile.get('levels', {}).get(s) == 'secondary',
                                           research.TEXTS.index(s)))
    groups = study_research._lines(tokens, source)
    result = []
    for row in groups.values():
        first = row[0]
        prompt = _PROMPTS.get((source, first['book'], first['chapter'], first['verse']))
        if prompt:
            item = _specific(row, prompt)
            if item:
                result.append(item)
    if result:
        return result[:3]
    repeat = _repetition([t for row in groups.values() for t in row])
    return [repeat] if repeat else []
