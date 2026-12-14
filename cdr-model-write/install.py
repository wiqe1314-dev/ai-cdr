"""Install this skill and commission CorelDRAW once per user."""
import argparse, importlib.util, os, shutil, subprocess, sys
from pathlib import Path

root=Path(__file__).resolve().parent
dest=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')/'skills'/'cdr-model-write'
files=['SKILL.md','install.py','agents/openai.yaml','scripts/requirements.txt',
       'scripts/runtime.py','scripts/writer.py','scripts/deploy.py']
parser=argparse.ArgumentParser()
parser.add_argument('--progid')
args=parser.parse_args()
python=[sys.executable,'-B','-X','utf8']
for name in files:
    if not (root/name).is_file(): raise SystemExit('Missing '+name)
requirements=(root/'scripts/requirements.txt').read_text('utf8').splitlines()
modules={'pywin32':'win32com','Pillow':'PIL'}
missing=[line for line in requirements if line and not importlib.util.find_spec(modules[line.split('==')[0]])]
if missing:
    subprocess.run(python+['-m','pip','install',*missing],check=True)
options=['--progid',args.progid] if args.progid else []
subprocess.run(python+[root/'scripts/deploy.py',*options],check=True)
for name in files:
    source,target=root/name,dest/name
    if target.exists() and source.read_bytes()==target.read_bytes():continue
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(source,target)
subprocess.run(python+[dest/'scripts/writer.py','doctor'],check=True)
print('Installed',dest.resolve())
