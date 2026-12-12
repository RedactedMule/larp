"""Validate locales/*.json: JSON well-formedness, catalog shape, duplicate
keys (at the root and in `messages`), and encoding corruption (U+FFFD,
lone surrogates, C1 controls, and lossy-encoding '?' markers).

Run from the repository root (or any directory containing locales/).
This is the Hygiene workflow's locale check (see .github/workflows/ci.yml);
the fixtures in .github/tests/test_locale_check.py exercise this exact code.
"""
import glob, json, os, re, sys
ok = True
repl = chr(0xFFFD)
class Catalog(dict):
    pass
# Plain json.load silently keeps the last duplicate key.
def hook(pairs):
    obj = Catalog()
    obj.dupes = []
    for k, v in pairs:
        if k in obj and k not in obj.dupes:
            obj.dupes.append(k)
        obj[k] = v
    return obj
def strings(v):
    # (text, is_key) pairs: metadata keys are checked too -- a damaged
    # field name (the last letter of "tag" replaced by U+FFFD) is
    # corruption even with a clean value, and a reader looking for the
    # field would miss it entirely.
    if isinstance(v, str):
        yield v, False
    elif isinstance(v, dict):
        for k, x in v.items():
            yield k, True
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)
def esc(s):
    # Workflow-command escaping for interpolated text: a raw newline or
    # '%' in a key or file name would forge a second command, and a lone
    # surrogate would crash the print on non-UTF-8 output encodings.
    s = str(s).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
    return ''.join(c if not (0xD800 <= ord(c) <= 0xDFFF) else f'\\u{ord(c):04x}' for c in s)
URL_RE = re.compile(r'https?://\S+')
def corruption_problems(s, *, any_question=False):
    # URLs go first: a '?' in a query string is not corruption.
    problems = []
    if repl in s:
        problems.append('U+FFFD replacement character')
    if any(0xD800 <= ord(c) <= 0xDFFF for c in s):
        problems.append('lone UTF-16 surrogate')
    if any('\u0080' <= c <= '\u009f' for c in s):
        problems.append('C1 control character')
    t = URL_RE.sub('', s)
    if '??' in t:
        problems.append("consecutive '??' (possible encoding corruption)")
    if any_question and '?' in t:
        problems.append("ASCII '?' (possible encoding corruption)")
    for i, ch in enumerate(t):
        if ch == '?' and 0 < i < len(t) - 1 and t[i - 1].isalnum() and t[i + 1].isalnum():
            problems.append("word-internal '?' (possible encoding corruption)")
            break
    return problems
paths = sorted(glob.glob('locales/*.json'))
if not paths:
    print('::error::No locales/*.json files found; the check would pass vacuously.')
    ok = False
if not any(os.path.basename(p) == 'en.json' for p in paths):
    print('::error::locales/en.json is missing; other catalogs cannot be checked against it.')
    ok = False
catalogs = {}
for p in paths:
    try:
        with open(p, 'r', encoding='utf-8') as f:
            catalogs[p] = json.load(f, object_pairs_hook=hook)
    except Exception as e:
        print(f'::error file={esc(p)}::Invalid JSON: {esc(e)}')
        ok = False
en = {}
for p in paths:
    if os.path.basename(p) == 'en.json':
        data = catalogs.get(p)
        messages = data.get('messages') if isinstance(data, dict) else None
        if isinstance(messages, dict):
            en = messages
        break
for p in paths:
    # Parse failures are already reported above and never enter catalogs;
    # a catalog that parsed to the JSON value null is present with value
    # None and must still fail the messages-object validation below.
    if p not in catalogs:
        continue
    data = catalogs[p]
    # The root object's own dupes first: selecting `messages` below would
    # keep only the last duplicate root key and hide the rest.
    for k in getattr(data, 'dupes', []):
        print(f'::error file={esc(p)}::Duplicate key at root: {esc(k)}')
        ok = False
    messages = data.get('messages') if isinstance(data, dict) else None
    if not isinstance(messages, dict) or not messages:
        print(f'::error file={esc(p)}::Missing or invalid messages object.')
        ok = False
        continue
    for k in getattr(messages, 'dupes', []):
        print(f'::error file={esc(p)}::Duplicate key in messages: {esc(k)}')
        ok = False
    # Every other string (tag, name, aliases, ...), keys included: any
    # ASCII '?' is corruption there, as are the corruption markers.
    meta = {name: val for name, val in data.items() if name != 'messages'}
    for s, is_key in strings(meta):
        problems = corruption_problems(s, any_question=True)
        if problems:
            where = 'key' if is_key else 'string value'
            print(f'::error file={esc(p)}::{problems[0]} in {where}: {esc(ascii(s))}')
            ok = False
            break
    is_en = os.path.basename(p) == 'en.json'
    for k, v in messages.items():
        if not isinstance(v, str) or not v.strip():
            print(f'::error file={esc(p)}::Empty, whitespace-only or non-string value for key {esc(k)}')
            ok = False
            continue
        key_problems = corruption_problems(k)
        if key_problems:
            print(f'::error file={esc(p)}::{key_problems[0]} in key {esc(k)}')
            ok = False
            continue
        # A bare '?' in a translation is corruption unless the English
        # source itself has one (a real question); word-internal '?' and
        # '??' are corruption everywhere, en.json included. en.json is
        # never compared against itself for the bare-'?' rule.
        en_v = en.get(k)
        any_question = not is_en and not (
            isinstance(en_v, str) and '?' in URL_RE.sub('', en_v)
        )
        problems = corruption_problems(v, any_question=any_question)
        if problems:
            print(f'::error file={esc(p)}::{problems[0]} for key {esc(k)}: {esc(ascii(v))}')
            ok = False
if not ok:
    sys.exit(1)
print('All locales/*.json files are valid JSON and free of encoding corruption.')
