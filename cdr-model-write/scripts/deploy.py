"""Installation only. Not imported by the production writer."""
import argparse, json, os, re, sys, tempfile, winreg
from pathlib import Path
from datetime import datetime
import writer
from threading import Event, Thread
from runtime import CACHE, DEFAULTS, checksum, signature

SAMPLE="""layer('CDR model write')
rect(0,0,W,H,'#FFFFFF')
rect(4,5,28,16,'#3866CC','#191919',1,2)
ellipse(40,5,16,16,'#44BB88')
poly([(64,21),(76,5),(88,21)],'#BB3322')
line([(4,26),(90,26)],'#112233',1)
text(4,32,62,15,'中文 CDR','#202020')
crop(76,32,12,12,use="sharp")
asset("lower.png",98,4,40,40,name="lower")
asset("upper.png",110,4,28,40,name="upper")
rect(126,4,12,40,'#3030DD')
layer('Type')
rect(98,36,40,8,'#111111')
"""

def send_reversed(p, done):
    for expected, file in [("lower.png\nupper.png", "upper.png"), ("lower.png", "lower.png")]:
        for _ in range(250):
            if done.wait(.04):
                return
            try:
                ready=(p/'.waiting').read_text('utf8') == expected
            except OSError:
                continue
            if ready:
                try:
                    writer.deliver(p,p/file,file)
                except Exception:
                    (p/'.cancel').touch()
                    raise
                break
        else:
            (p/'.cancel').touch()
            return

def registered(name):
    return winreg.QueryValue(winreg.HKEY_CLASSES_ROOT,name)

def discover(choice):
    if choice is None:
        try: choice=registered(r'CorelDRAW.Application\CurVer')
        except OSError: pass
    if not choice or choice.lower()=='coreldraw.application':
        ids=[]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,'') as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                key=winreg.EnumKey(root,i)
                if re.fullmatch(r'CorelDRAW\.Application\.\d+',key,re.I):ids.append(key)
        if len(ids)!=1: raise SystemExit(f'Specify --progid before deploy. Registered: {ids}')
        choice=ids[0]
    if not re.fullmatch(r'CorelDRAW\.Application\.\d+',choice,re.I):
        raise SystemExit('Expected CorelDRAW.Application.<major>')
    clsid=registered(choice+r'\CLSID')
    server=registered('CLSID\\'+clsid+r'\LocalServer32')
    exe=Path(os.path.expandvars(re.match(r'^\s*"?(.+?\.exe)(?:"|\s|$)',server,re.I)[1]))
    return dict(progid=choice,clsid=clsid,exe=str(exe))

def deploy(choice,write):
    import win32com.client as com
    from importlib.metadata import version
    from PIL import Image
    info=discover(choice)
    server=com.DispatchEx(info['clsid'])
    if int(server.VersionMajor)!=int(info['progid'].split('.')[-1]):
        raise SystemExit('Registered and running CorelDRAW versions disagree')
    info.update(schema=2,version=str(server.Version),python=sys.executable,
                python_version=sys.version.split()[0],pywin32=version('pywin32'),
                Pillow=version('Pillow'),params=DEFAULTS,files=signature(info['exe']))
    count=server.Documents.Count
    previous=server.ActiveDocument if count else None
    before=(server.Optimization,server.EventsEnabled)
    dirty=previous.Dirty if previous is not None else None
    with tempfile.TemporaryDirectory(prefix='cdr-model-write-') as folder:
        p=Path(folder).resolve()
        Image.new('RGB',(144,56),'#E6B422').save(p/'source.png')
        (p/'draw.py').write_text(SAMPLE,'utf8')
        (p/'assets').mkdir()
        Image.new('RGBA',(320,320),(218,18,15,255)).save(p/'lower.png')
        Image.new('RGBA',(224,320),(16,212,21,255)).save(p/'upper.png')
        done=Event()
        publisher=Thread(target=send_reversed,args=(p,done),daemon=True)
        publisher.start()
        try:
            write(p,server,DEFAULTS,preview=True,stream=True)
        finally:
            done.set()
            publisher.join()
        if not (p/(p.name+'.cdr')).stat().st_size:raise RuntimeError('SaveAs failed')
        with Image.open(p/(p.name+'.png')) as im:
            im.load()
            rgb=im.convert('RGB')
            values=[rgb.getpixel(xy) for xy in [(104,16),(118,16),(132,16),(118,40)]]
            print('Stacking probe',values)
            if (im.size!=(144,56) or any(v[i] < 100 or v[i] - max(v[:i]+v[i+1:]) < 50 for i,v in enumerate(values[:3]))
                or max(values[-1])>90):
                raise RuntimeError('Invalid PNG or asset stacking order')
    if server.Documents.Count!=count or before!=(server.Optimization,server.EventsEnabled):
        raise RuntimeError('Unexpected document or application state after probe')
    if previous is not None and (previous.Name!=server.ActiveDocument.Name or previous.Dirty!=dirty):
        raise RuntimeError('Active document changed during probe')
    info.update(verified_at=datetime.now().astimezone().isoformat(),
                tested='layer rect ellipse poly line text crop asset stream OrderFrontOf SaveAs ExportBitmap')
    info['sha256']=checksum(info)
    CACHE.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CACHE.parent,delete=False,mode='w',encoding='utf8') as f:
        json.dump(info,f,ensure_ascii=False,indent=2)
    os.replace(f.name,CACHE)
    print('Verified',info['progid'],info['version'],CACHE)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--progid')
    args=parser.parse_args()
    with writer.exclusive():
        deploy(args.progid,writer.write)
