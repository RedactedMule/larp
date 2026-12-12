"""Validate locales/*.json: JSON well-formedness, catalog shape, duplicate
keys, and encoding-corruption markers (U+FFFD, word-internal '?').

Run from the repository root (or any directory containing locales/).
Extracted from the inline Hygiene step in .github/workflows/ci.yml so the
fixtures in .github/tests/test_locale_check.py exercise this exact code.
"""
import glob, json, os, sys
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
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)
paths = sorted(glob.glob('locales/*.json'))
catalogs = {}
for p in paths:
    try:
        with open(p, 'r', encoding='utf-8') as f:
            catalogs[p] = json.load(f, object_pairs_hook=hook)
    except Exception as e:
        print(f'::error file={p}::Invalid JSON: {e}')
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
        print(f'::error file={p}::Duplicate key at root: {k}')
        ok = False
    messages = data.get('messages') if isinstance(data, dict) else None
    if not isinstance(messages, dict):
        print(f'::error file={p}::Missing or invalid messages object.')
        ok = False
        continue
    for k in getattr(messages, 'dupes', []):
        print(f'::error file={p}::Duplicate key in messages: {k}')
        ok = False
    for s in strings([val for name, val in data.items() if name != 'messages']):
        if repl in s:
            print(f'::error file={p}::U+FFFD replacement character in string value: {repr(s)}')
            ok = False
            break
    for k, v in messages.items():
        if not isinstance(v, str) or not v.strip():
            print(f'::error file={p}::Empty, whitespace-only or non-string value for key {k}')
            ok = False
            continue
        if repl in k or repl in v:
            print(f'::error file={p}::U+FFFD replacement character for key {k}')
            ok = False
            continue
        # '?' only corrupts word-internally, and only where en has no '?' itself.
        en_v = en.get(k)
        if isinstance(en_v, str) and '?' in en_v:
            continue
        for i, ch in enumerate(v):
            if ch == '?' and 0 < i < len(v) - 1 and v[i - 1].isalnum() and v[i + 1].isalnum():
                print(f'::error file={p}::Word-internal ? (possible encoding corruption) for key {k}: {repr(v)}')
                ok = False
                break
if not ok:
    sys.exit(1)
print('All locales/*.json files are valid JSON and free of encoding corruption.')
