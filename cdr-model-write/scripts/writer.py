"""Single-pass CorelDRAW writer. Only run trusted, locally authored draw.py."""
import argparse
import json
import shutil
import tempfile
import time
from pathlib import Path
from contextlib import contextmanager
import msvcrt
import runtime

def rgb(c):return tuple(bytes.fromhex(c.lstrip('#')))
def style(s,f,c,sw):
    if f:s.Fill.ApplyUniformFill(app.CreateRGBColor(*rgb(f)))
    else:s.Fill.ApplyNoFill()
    if c:
        s.Outline.Width=float(sw)
        s.Outline.Color.RGBAssign(*rgb(c))
    else:s.Outline.SetNoOutline()
def layer(name):
    global L
    previous=L
    L=d.ActivePage.CreateLayer(str(name))
    L.MoveAbove(previous)
    L.Activate()
def rect(x,y,w,h,fill,stroke=None,sw=1,r=0):
    args=(float(x),H-y-h,float(w),float(h))
    s=L.CreateRectangle2(*args,*([float(r)]*4 if r else []))
    style(s,fill,stroke,sw)
def ellipse(x,y,w,h,fill,stroke=None,sw=1):
    style(L.CreateEllipse2(x+w/2,H-y-h/2,w/2,h/2),fill,stroke,sw)
def path(points,closed,f,c,sw):
    it=iter(points)
    x,y=next(it)
    cv=app.CreateCurve(d)
    sp=cv.CreateSubPath(float(x),float(H-y))
    for x,y in it:sp.AppendLineSegment(float(x),float(H-y))
    sp.Closed=closed
    style(L.CreateCurve(cv),f,c,sw)
def poly(points,fill,stroke=None,sw=1):path(points,True,fill,stroke,sw)
def line(points,color,sw=1):path(points,False,None,color,sw)
def fit(s,x,y,w,h):
    s.SetSize(float(w),float(h))
    s.PositionX=float(x)
    s.PositionY=float(H-y)
def text(x,y,w,h,s,color='#000000',font=None,bold=False,angle=0):
    obj=L.CreateArtisticText(float(x),float(H-y-h),str(s))
    st=obj.Text.Story
    st.Font=font or settings['font']
    st.Size=float(h)*settings['points_per_inch']/settings['dpi']
    st.Bold=bool(bold)
    style(obj,color,None,0)
    fit(obj,x,y,w,h)
    if angle:obj.Rotate(float(angle))


def active():
    if app.ActiveDocument.Name != d.Name:
        raise RuntimeError("Active CorelDRAW document changed. Stopped.")


def _import(file, x, y, width, height, name):
    active()
    options = app.CreateStructImportOptions()
    L.ImportEx(str(file), 0, options).Finish()
    active()
    obj = d.ActiveShape
    fit(obj, x, y, width, height)
    if name:
        obj.Name = str(name)
    return obj


def asset_path(p, filename):
    p = p.resolve(strict=True)
    base = (p / "assets").resolve(strict=True)
    if Path(filename).name != filename or ":" in filename:
        raise ValueError("Use a plain filename in assets")
    file = (base / filename).resolve()
    if base.parent != p or file.parent != base or (base / filename).is_symlink():
        raise ValueError("Asset path outside this job")
    if file.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        raise ValueError("Use a PNG or JPEG asset")
    return file


def deliver(p, source, filename):
    """Publish only complete originals. Windows rename does not replace an existing file."""
    target = asset_path(p, filename)
    if target.exists() or (p / ".cancel").exists():
        raise FileExistsError("Already delivered or cancelled: " + filename)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        scratch = Path(tmp.name)
    try:
        shutil.copyfile(source, scratch)
        scratch.rename(target)
    finally:
        scratch.unlink(missing_ok=True)
    print("Delivered", target, flush=True)


def asset(filename, x, y, w, h=None, *, name=None):
    """Import a ready original or reserve its exact stacking position."""
    file = asset_path(job, filename)
    if w <= 0 or (h is not None and h <= 0):
        raise ValueError("Asset dimensions must be positive")
    if not file.is_file():
        if not streaming:
            raise FileNotFoundError(file)
        anchor = L.CreateRectangle2(float(x), float(H-y-1), 1., 1.)
        style(anchor, None, None, 0)
        anchor.Name = "pending-" + filename
        pending.append((filename, L, anchor, (x, y, w, h, name)))
        return
    return place(file, x, y, w, h, name)


def place(file, x, y, w, h, name):
    from PIL import Image
    with Image.open(file) as im:
        px, py = im.size
        if getattr(im, "n_frames", 1) != 1 or im.getexif().get(274, 1) != 1:
            raise ValueError("Asset must be a single upright frame")
    factor = w / px if h is None else min(w / px, h / py)
    width, height = px * factor, py * factor
    top = y if h is None else y + (h - height) / 2
    return _import(file, x + (w - width) / 2, top, width, height, name or file.stem)


def crop(x, y, w, h, *, use, name=None):
    """Opt-in only for sharp originals or explicitly retained source content."""
    if use not in ("sharp", "preserve"):
        raise ValueError("Use asset() for restored artwork")
    box = tuple(map(round, (x, y, x + w, y + h)))
    if not (0 <= box[0] < box[2] <= W and 0 <= box[1] < box[3] <= H):
        raise ValueError("Crop outside source bounds")
    with tempfile.TemporaryDirectory(prefix="cdr-crop-") as folder:
        file = Path(folder) / "piece.png"
        cut = src.crop(box)
        if cut.mode == "CMYK":
            cut = cut.convert("RGB")
        cut.save(file)
        _import(file, x, y, w, h, name)


def prepare(p, image):
    from PIL import Image
    with Image.open(image) as im:
        w, h = im.size
        if getattr(im, "n_frames", 1) != 1 or im.getexif().get(274, 1) != 1:
            raise ValueError("Supply one upright image")
    if p.name.lower() == "source":
        raise ValueError("Use a different job name")
    p.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(image, p / ("source" + image.suffix.lower()))
    (p / "assets").mkdir()
    print(p, w, h)


def output(p, suffix):
    return p / (p.name + suffix)


@contextmanager
def drawing():
    prior = {}
    try:
        for key, val in (("Optimization", True), ("EventsEnabled", False)):
            prior[key] = getattr(app, key)
            setattr(app, key, val)
        yield
    finally:
        for key, val in reversed(list(prior.items())):
            try:
                setattr(app, key, val)
            except Exception:
                print("Restore failed:", key, flush=True)


def check_stop():
    if (job / ".cancel").exists():
        raise SystemExit("Stopped before saving. The working document remains open.")


def receive():
    global L
    original_layer = L
    signal = job / ".waiting"
    try:
        while pending:
            names = sorted({item[0] for item in pending})
            print("Awaiting", names, flush=True)
            signal.write_text("\n".join(names), encoding="utf8")
            while True:
                check_stop()
                available = {name for name in names if (job / "assets" / name).is_file()}
                if available:
                    break
                time.sleep(0.25)
            active()
            with drawing():
                for slot in pending[:]:
                    filename, target, anchor, args = slot
                    if filename not in available:
                        continue
                    check_stop()
                    active()
                    L = target
                    L.Activate()
                    obj = place(asset_path(job, filename), *args)
                    obj.OrderFrontOf(anchor)
                    anchor.Delete()
                    pending.remove(slot)
                    print("Placed", filename, flush=True)
                original_layer.Activate()
                L = original_layer
    finally:
        signal.unlink(missing_ok=True)


def write(p, server, params, preview=False, stream=False):
    from PIL import Image
    global app, d, L, src, W, H, job, settings, pending, streaming
    job, settings = p.resolve(strict=True), params
    pending, streaming = [], stream
    image, = p.glob("source.*")
    code = p / "draw.py"
    compiled = compile(code.read_bytes(), str(code), "exec")
    if any(p.glob("*.cdr")) or (preview and output(p, ".png").exists()):
        raise FileExistsError("Use a new job directory")
    (p / ".submitted").touch(exist_ok=False)
    app, d, L, src = server, None, None, None
    saved = False
    try:
        src = Image.open(image)
        W, H = src.size
        d = app.CreateDocument()
        with drawing():
            d.Unit = params["unit"]
            d.Resolution = params["dpi"]
            d.ActivePage.SetSize(W, H)
            d.DrawingOriginX = W * params["origin"][0]
            d.DrawingOriginY = H * params["origin"][1]
            d.ReferencePoint = params["reference"]
            L = d.ActiveLayer
            env = {k: globals()[k] for k in "W H layer rect ellipse poly line text crop asset".split()}
            env["__name__"] = "__main__"
            exec(compiled, env)
        if pending:
            receive()
        check_stop()
        active()
        if output(p, ".cdr").exists():
            raise FileExistsError(output(p, ".cdr"))
        d.SaveAs(str(output(p, ".cdr")), app.CreateStructSaveAsOptions())
        saved = True
        print("Saved", output(p, ".cdr"), flush=True)
        if preview:
            dpi = params["dpi"]
            d.ExportBitmap(str(output(p, ".png")), *params["export"], W, H, dpi, dpi,
                           1, False, False, True, False, 0, None, None).Finish()
            print("Exported", output(p, ".png"))
    finally:
        try:
            if d is not None and saved and not d.Dirty:
                d.Close()
        finally:
            if src is not None:
                src.close()
            pending.clear()
            L = d = app = src = None


@contextmanager
def exclusive():
    with (Path(tempfile.gettempdir()) / "cdr-model-write.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("Another writer is running. Jobs not started.")
        yield


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    prep = sub.add_parser("prepare")
    prep.add_argument("image", type=Path)
    prep.add_argument("job", type=Path)
    run = sub.add_parser("write")
    run.add_argument("--preview", action="store_true")
    run.add_argument("--stream", action="store_true")
    run.add_argument("jobs", type=Path, nargs="+")
    put = sub.add_parser("deliver")
    put.add_argument("job", type=Path)
    put.add_argument("source", type=Path)
    put.add_argument("filename")
    sub.add_parser("cancel").add_argument("job", type=Path)
    a = parser.parse_args()
    if a.command == "prepare":
        prepare(a.job.resolve(), a.image)
    elif a.command == "deliver":
        deliver(a.job.resolve(strict=True), a.source, a.filename)
    elif a.command == "cancel":
        if not (a.job / ".submitted").exists() or any(a.job.glob("*.cdr")):
            raise SystemExit("No unfinished submission")
        (a.job / ".cancel").touch()
    elif a.command == "doctor":
        print(json.dumps(runtime.cached(), ensure_ascii=False, indent=2))
    else:
        with exclusive():
            config = runtime.cached()
            jobs = [p.resolve(strict=True) for p in a.jobs]
            if len(set(jobs)) != len(jobs):
                raise SystemExit("Repeated job directory")
            for p in jobs:
                if (p / ".submitted").exists() or any(p.glob("*.cdr")):
                    raise SystemExit("Already submitted: " + str(p))
            server = runtime.connect(config)
            for p in jobs:
                write(p, server, config["params"], a.preview, a.stream)


if __name__ == "__main__":
    main()
