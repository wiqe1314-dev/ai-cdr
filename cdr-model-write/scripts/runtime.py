"""Machine-local CorelDRAW commissioning. No per-image discovery."""
import hashlib, json, os, sys
from pathlib import Path


CACHE=Path(os.environ['LOCALAPPDATA'])/'cdr-model-write'/'runtime-v2.json'
DEFAULTS=dict(unit=5,dpi=96,reference=3,font='Microsoft YaHei',
              export=[802,1,4],origin=[-0.5,0.5],points_per_inch=72)
def signature(exe):
    import PIL,win32com.client
    paths=[Path(exe),Path(sys.executable),Path(PIL.__file__),Path(win32com.client.__file__)]
    return [[str(f),f.stat().st_size,f.stat().st_mtime_ns] for f in paths]+[
        [f.name,hashlib.sha256(f.read_bytes()).hexdigest()]
        for f in (Path(__file__),Path(__file__).with_name('writer.py'))]

def checksum(info):
    return hashlib.sha256(json.dumps(info,sort_keys=True).encode()).hexdigest()

def cached(choice=None):
    try:
        data=json.loads(CACHE.read_text('utf8'))
        digest=data.pop('sha256')
        if (checksum(data)!=digest or data['schema']!=2 or data['params']!=DEFAULTS
            or (choice and choice.lower()!=data['progid'].lower())
            or data['files']!=signature(data['exe'])):
            raise ValueError('configuration changed')
        return data
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        raise SystemExit(f'Run install.py before writing: {exc}')

def connect(info):
    import win32com.client as com
    server=com.DispatchEx(info['clsid'])
    if str(server.Version)!=info['version']:
        raise SystemExit('CorelDRAW version changed. Run install.py.')
    return server

