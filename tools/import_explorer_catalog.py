"""Extract and validate the user's inert gzip/JSON payload; never execute HTML.

Build a new immutable catalog, without editing any existing database.
"""
from pathlib import Path
from html.parser import HTMLParser
import argparse, base64, gzip, hashlib, json, math, pathlib, sqlite3

class Payload(HTMLParser):

    def __init__(self):
        super().__init__()
        self.active = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        self.active = tag == 'script' and dict(attrs).get('id') == 'payload'

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'script':
            self.active = False

def build(source, destination):
    source = Path(source)
    destination = Path(destination)
    if destination.exists():
        raise ValueError('Refusing to overwrite an existing catalog; back it up and build a new one.')
    parser = Payload()
    parser.feed(source.read_text())
    decoded = gzip.decompress(base64.b64decode(''.join(parser.parts), validate=False))
    data = json.loads(decoded)
    if not set(data) == {'meta', 'organisms', 'index', 'detail'}:
        raise ValueError('Unknown payload schema')
    # The v2 build appends a per-peptide taxonomy bitmask over meta['tax_bits'] and
    # arrives with its organism names already merged and its human cell lines removed.
    taxonomy = list(data['meta'].get('tax_bits') or [])
    width = 18 if taxonomy else 17
    meta = data['meta']
    rows = data['index']
    details = data['detail']
    if not (len(rows) == len(details) == meta['total'] and len(data['organisms']) == meta['organisms']):
        raise ValueError('Invalid AMP Explorer payload')
    if not (len({r[0] for r in rows}) == len(rows) and len({r[1] for r in rows}) == len(rows)):
        raise ValueError('Invalid AMP Explorer payload')
    if not sum((len(d['mic']) for d in details)) == meta['mic_records']:
        raise ValueError('Invalid AMP Explorer payload')
    destination.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(destination)
    try:
        conn.executescript('CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);\n        CREATE TABLE peptides(id INTEGER PRIMARY KEY,accession TEXT UNIQUE,sequence TEXT UNIQUE,length INTEGER,wet INTEGER,mw REAL,charge REAL,gravy REAL,nmic INTEGER,min_mic REAL,min_org TEXT,norg INTEGER,hc50 REAL,ti REAL,name TEXT,mask INTEGER,generated INTEGER,computational INTEGER,taxa INTEGER,search_text TEXT,row_json TEXT,detail_json TEXT);\n        CREATE INDEX seq_length ON peptides(length);CREATE INDEX seq_mic ON peptides(min_mic);CREATE INDEX seq_hc ON peptides(hc50);CREATE INDEX seq_taxa ON peptides(taxa);\n        CREATE TABLE targets(peptide_id INTEGER,organism TEXT);CREATE INDEX target_search ON targets(organism,peptide_id);')
        for r, d in zip(rows, details):
            if not (len(r) == width and isinstance(r[0], int) and (r[0] > 0)):
                raise ValueError('Invalid AMP Explorer payload')
            if not (isinstance(r[1], str) and r[1] and (len(r[1]) == r[2]) and (r[3] in (0, 1, 2))):
                raise ValueError('Invalid AMP Explorer payload')
            if not (r[7] == len(d['mic']) and len(d['raw']) == 5):
                raise ValueError('Invalid AMP Explorer payload')
            if not all((v is None or (isinstance(v, (int, float)) and math.isfinite(v)) for v in [r[j] for j in (4, 5, 6, 8, 11, 12)])):
                raise ValueError('Invalid AMP Explorer payload')
            if not (r[14] >= 0 and r[14] < 1 << len(meta['tags']) and (r[15] in (0, 1)) and (r[16] in (0, 1))):
                raise ValueError('Invalid AMP Explorer payload')
            if taxonomy and not (isinstance(r[17], int) and 0 <= r[17] < 1 << len(taxonomy)):
                raise ValueError('Invalid AMP Explorer payload')
            accession = f'AMPILOT-{r[0]:05d}'
            text = ' '.join([accession, r[13] or '', *d['names'], *[m['org'] for m in d['mic']], *[x['label'] for x in d['refs']]]).casefold()
            conn.execute('INSERT INTO peptides VALUES(' + ','.join('?' * 22) + ')', [r[0], accession, *r[1:14], r[14], r[15], r[16], (r[17] if taxonomy else 0), text, json.dumps(r, ensure_ascii=False, separators=(',', ':')), json.dumps(d, ensure_ascii=False, separators=(',', ':'))])
            # sorted, because a set of strings iterates in a different order on every run --
            # PYTHONHASHSEED is randomised -- and that reordered these inserts, so two builds
            # of the same payload produced different bytes. The catalogue pins its own
            # sha256 in the manifest, so a build nobody can reproduce cannot be verified by
            # anyone who did not run it. Organism order carries no meaning here; the lookup
            # is an index on (organism, peptide_id).
            conn.executemany('INSERT INTO targets VALUES(?,?)', [(r[0], org.casefold()) for org in sorted(set((m['org'] for m in d['mic'])))])
        manifest = {'schema': 'ampilot_explorer_v1', 'source_name': source.name, 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(), 'payload_sha256': hashlib.sha256(decoded).hexdigest(), 'meta': meta, 'organisms': data['organisms'], 'records': len(rows), 'mic_records': sum((len(d['mic']) for d in details))}
        conn.execute('INSERT INTO metadata VALUES(?,?)', ('manifest', json.dumps(manifest, ensure_ascii=False)))
        conn.commit()
        if not conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok':
            raise ValueError('Invalid AMP Explorer payload')
    except BaseException:
        conn.close()
        destination.unlink(missing_ok=True)
        raise
    conn.close()
    manifest['catalog_sha256'] = hashlib.sha256(destination.read_bytes()).hexdigest()
    receipt = destination.with_suffix('.manifest.json')
    if receipt.exists():
        # A rebuild replaces the manifest, and the manifest is what pins the catalogue's
        # own sha256 -- so on a machine that builds rather than downloads, that check
        # verifies the build against itself and proves nothing. The bytes cannot be pinned
        # across machines: SQLite lays pages out differently between versions, and the same
        # payload built here and on a Linux runner gave b656d801... and f4b95d8f...
        #
        # What IS identical is everything that comes from the payload rather than from
        # SQLite. So a rebuild must agree with the committed manifest on all of it, and
        # only the file's own digest and which copy of the explorer it came from may move.
        previous = json.loads(receipt.read_text())
        moved = {'catalog_sha256', 'source_name', 'source_sha256'}
        differs = sorted(k for k, v in manifest.items() if k not in moved and previous.get(k) != v)
        if differs:
            destination.unlink(missing_ok=True)
            raise ValueError(
                'This build does not match the committed catalogue manifest on: '
                + ', '.join(differs)
                + '. That means a different payload, not a different machine. The catalogue was '
                  'not written. Check which explorer export this is before replacing anything.')
    receipt.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest
def verify(catalogue) -> bool:
    """Whether a catalogue on disk agrees with the manifest beside it.

    `test -f` was what CI used, and a cache restored a WAL-mode database missing the pages
    still in its sidecar: the file existed, so the rebuild was skipped, and every test that
    opened it died on the checksum. Existence is not the question; agreement is.

    Compared against the manifest ON DISK rather than the one in git, because this digest is
    not portable -- the same payload built here and on a Linux runner gives different bytes,
    which is why a rebuild rewrites the manifest beside it.
    """
    catalogue = pathlib.Path(catalogue)
    receipt = catalogue.with_suffix('.manifest.json')
    if not catalogue.exists() or not receipt.exists():
        return False
    try:
        recorded = json.loads(receipt.read_text()).get('catalog_sha256')
    except (ValueError, OSError):
        return False
    return bool(recorded) and hashlib.sha256(catalogue.read_bytes()).hexdigest() == recorded


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--check', metavar='CATALOGUE',
                   help='exit 0 if this catalogue matches the manifest beside it, 1 otherwise')
    p.add_argument('source', nargs='?')
    p.add_argument('destination', nargs='?')
    args = p.parse_args()
    if args.check:
        ok = verify(args.check)
        print(f"{args.check}: {'matches its manifest' if ok else 'missing or does not match its manifest'}")
        raise SystemExit(0 if ok else 1)
    if not args.source or not args.destination:
        p.error('source and destination are required unless --check is given')
    m = build(args.source, args.destination)
    print(json.dumps({k: m[k] for k in ('schema', 'source_sha256', 'payload_sha256', 'catalog_sha256', 'records', 'mic_records')}, indent=2))
