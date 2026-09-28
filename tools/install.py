#!/usr/bin/python3 -I
"""Install this checkout through Omarchy's user plugin interface."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import time
from datetime import datetime

source=Path(__file__).resolve().parent.parent
if os.geteuid() == 0:
    raise SystemExit('Run the Rail installer as your desktop user, never as root.')
runtime=runpy.run_path(str(source/'runtime.py'))
omarchy=runtime['trusted_tool']('/usr/bin/omarchy')
omarchy_shell=runtime['trusted_tool']('/usr/bin/omarchy-shell')
command_env=runtime['clean_environment']()
command_env.update(HOME=str(Path.home()), OMARCHY_PATH='/usr/share/omarchy')
for key in ('XDG_CONFIG_HOME', 'XDG_STATE_HOME'):
    if key in os.environ:
        command_env[key]=os.environ[key]
config=Path(os.environ.get('XDG_CONFIG_HOME',Path.home()/'.config'))
state=Path(os.environ.get('XDG_STATE_HOME',Path.home()/'.local/state'))/'omarchy-rail'
target=config/'omarchy/plugins/jon.rail'
if target.is_symlink():
    raise SystemExit('Refusing to replace a symlinked plugin directory.')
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
    for name in ['manifest.json','Panel.qml','Service.qml','RailIcon.qml','rail.py','runtime.py','README.md','SECURITY.md','LICENSE']:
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
subprocess.run([omarchy_shell,'shell','rescanPlugins'],check=True,env=command_env,timeout=5)
for attempt in range(50):
    listing = subprocess.run([omarchy,'plugin','list','--json'],
                             check=True,capture_output=True,text=True,env=command_env,timeout=5)
    discovered = next((plugin for plugin in json.loads(listing.stdout)
                       if plugin.get('id') == 'jon.rail'), None)
    if discovered is not None:
        break
    time.sleep(0.1)
else:
    raise SystemExit('Plugin discovery timed out. Restart the shell, then run: omarchy plugin enable jon.rail')
if not discovered.get('enabled'):
    subprocess.run([omarchy,'plugin','enable','jon.rail'],check=True,env=command_env,timeout=5)
print('Installed:',target)
print('Backup:',backup)
