#!/usr/bin/env python3
"""Convert ORR Table 1410 CSV to the offline station picker catalogue."""
import csv, json, re, sys
from pathlib import Path
rows = list(csv.reader(Path(sys.argv[1]).read_text(encoding='utf-8-sig').splitlines()))
header = next(i for i,r in enumerate(rows) if r and r[0] == 'Station name')
code = next(i for i,v in enumerate(rows[header]) if 'Three Letter Code' in v)
stations = {r[code]: {'value':r[code], 'name':r[0], 'label':r[0]+' ('+r[code]+')'} for r in rows[header+1:] if len(r)>code and re.fullmatch('[A-Z]{3}',r[code])}
Path(sys.argv[2]).write_text(json.dumps(sorted(stations.values(),key=lambda s:s['name']),ensure_ascii=False,indent=2)+'\n')
print(f'{len(stations)} stations imported')
