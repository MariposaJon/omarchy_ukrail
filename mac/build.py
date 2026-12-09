#!/usr/bin/env python3
"""Assemble mac/index.html (the UK Rail Mac app artifact) from its sources."""
import json
from pathlib import Path
here = Path(__file__).resolve().parent
stations = json.loads((here.parent / 'data/stations.json').read_text())
compact = ';'.join(s['value'] + '|' + s['name'] for s in stations)
assert '<' not in compact
page = (here / 'template.html').read_text()
page = page.replace('__STATIONS__', compact).replace('__CORE__', (here / 'core.js').read_text()).replace('__APP__', (here / 'app.js').read_text())
(here / 'index.html').write_text(page)
print('wrote', here / 'index.html', len(page), 'bytes')
