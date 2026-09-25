#!/usr/bin/env python3
"""Install this checkout through Omarchy's user plugin interface."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from datetime import datetime

source=Path(__file__).resolve().parent.parent
config=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))
state=Path(os.environ.get('XDG_STATE_HOME',Path.home()/'.local/state'))/'omarchy-rail'
target=config/'omarchy/plugins/jon.rail'
backup=state/'backups'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
backup.mkdir(parents=True,exist_ok=False)
shell_config=config/'omarchy/shell.json'
if shell_config.exists():shutil.copy2(shell_config,backup/'shell.json')
if target.exists():
    manifest=json.loads((target/'manifest.json').read_text())
    if manifest.get('id')!='jon.rail':raise SystemExit('Refusing to replace an unrelated directory.')
    shutil.copytree(target,backup/'jon.rail',symlinks=True)
target.parent.mkdir(parents=True,exist_ok=True)
staging=Path(tempfile.mkdtemp(prefix='.rail-install-',dir=config/'omarchy'))
try:
    for name in ['manifest.json','Panel.qml','Service.qml','RailIcon.qml','rail.py','README.md','LICENSE']:
        shutil.copy2(source/name,staging/name)
    shutil.copytree(source/'data',staging/'data')
    if target.exists():
        # Keep the old checkout outside discovery paths, with its backup intact.
        retired=staging.parent/(staging.name+'-old')
        target.rename(retired)
        try:staging.rename(target)
        except Exception:retired.rename(target);raise
        shutil.rmtree(retired)
    else:staging.rename(target)
finally:
    if staging.exists():shutil.rmtree(staging)
subprocess.run(['omarchy-shell','shell','rescanPlugins'],check=True)
subprocess.run(['omarchy','plugin','enable','jon.rail'],check=True)
print('Installed:',target)
print('Backup:',backup)
