import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path('src').resolve()))

d = json.load(open('outputs/review/ENC-025_review.json', encoding='utf-8'))
segs = {s['turn_id']: s['text'] for s in d['transcript']['segments']}
lines = []
for i in d['clinical_facts']['issues']:
    if i['issue_type'] == 'quote_not_found':
        q = i['raw_quote']
        t = segs.get(i['turn_id'], '<NO TURN>')
        lines.append('turn: %s' % i['turn_id'])
        lines.append('  quote: ' + repr(q))
        lines.append('  text : ' + repr(t))
        # tolerant comparison
        def norm(x):
            return ' '.join(x.casefold().split())
        lines.append('  norm-contains: %s' % (norm(q) in norm(t)))
        lines.append('')
open('scratch/enc025_issue_dump.txt', 'w', encoding='utf-8').write('\n'.join(lines))
print('written')
