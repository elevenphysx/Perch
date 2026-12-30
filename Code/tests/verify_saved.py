"""Validate files pulled only from the isolated Android emulator's Download/Perch."""
from pathlib import Path
import sys
import zipfile
from PySide6.QtGui import QImageReader
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from media import inspect_gif

folder = Path(sys.argv[1])
fixtures = Path(__file__).with_name('Fixtures')
with zipfile.ZipFile(folder / "Perch.zip") as z:
    assert z.testzip() is None and len(z.namelist()) == 5
    for index, name in enumerate(z.namelist(),1):
        assert name.startswith(f"{index:03d} - ")
        assert z.read(name) == (folder/name).read_bytes()
        if index <= 2:
            frames, duration, loop = inspect_gif(folder/name)
            assert (frames, duration, loop) == ((18,120,0) if index == 1 else (68,455,0))
            reader = QImageReader(str(folder/name))
            images = [reader.read() for _ in range(frames)]
            dims = (240,144) if index == 1 else (256,256)
            assert all(not image.isNull() and (image.width(),image.height()) == dims for image in images)
            if index == 2:
                assert images[13] == images[18]
                assert z.read(name) == (folder / "Variable.gif").read_bytes()
            assert images[0]!=images[-1]
            print(name, images[0].size(), frames, duration, loop)
        else:
            assert z.read(name) == (fixtures/{3:"Still.png",4:"Motion.mp4",5:"Original.gif"}[index]).read_bytes()
static = next(folder.glob('*static*.gif'))
assert inspect_gif(static,False)[0]==1
variable = folder / "Variable.gif"
assert inspect_gif(variable) == (68,455,0)
reader = QImageReader(str(variable))
frames = [reader.read() for _ in range(68)]
assert all(not image.isNull() for image in frames)
assert frames[0] != frames[-1] and frames[13] == frames[18]
print('Variable timestamps and held frames verified')
print('ZIP order, MP4, PNG, original GIF and single-frame GIF verified')
