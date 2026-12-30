"""Adapt the approved Perch pixels to Windows and Android icon sizes."""
import hashlib
from pathlib import Path
import struct

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter, QColor


def transparent_margin(artwork):
    """Remove only the light exterior up to the green tile, never the bird."""
    tile = artwork.convertToFormat(QImage.Format.Format_ARGB32)
    for y in range(tile.height()):
        for row in (range(tile.width()), reversed(range(tile.width()))):
            for x in row:
                color = tile.pixelColor(x, y)
                if color.red() < 70:
                    break
                tile.setPixel(x, y, 0)
    return tile


def create_icon():
    folder = Path(__file__).resolve().parents[1] / "Code" / "Assets"
    source = folder / "Perch App Icon.png"
    if hashlib.sha256(source.read_bytes()).hexdigest() != "b6a72ac65c884d0be538c246195358532a5fbbe0d5804885395ebf4413c4c9f4":
        raise RuntimeError("Expected the approved Perch.png")
    artwork = transparent_margin(QImage(str(source)))
    res = folder.parents[1] / "Android/app/src/main/res"
    adaptive = res / "mipmap-anydpi-v26/ic_launcher.xml"
    adaptive.with_name("ic_launcher_round.xml").write_bytes(adaptive.read_bytes())
    if not artwork.save(str(res / "drawable-nodpi/perch.png")):
        raise RuntimeError("Could not save the Android foreground")
    # The legacy round mask needs the same margin as the adaptive foreground.
    circle = QImage(1080, 1080, QImage.Format.Format_ARGB32_Premultiplied)
    circle.fill(Qt.GlobalColor.transparent)
    painter = QPainter(circle)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#245237"))
    painter.drawEllipse(0, 0, 1080, 1080)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    painter.drawImage(54, 54, artwork.scaledToWidth(972, Qt.TransformationMode.SmoothTransformation))
    painter.end()
    for density, pixels in zip(("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"), (48, 72, 96, 144, 192)):
        dest = res / f"mipmap-{density}"
        dest.mkdir(exist_ok=True)
        icon = artwork.scaledToWidth(pixels, Qt.TransformationMode.SmoothTransformation)
        if not icon.save(str(dest / "ic_launcher.png")):
            raise RuntimeError(f"Could not save {density} icon")
        rounded = circle.scaledToWidth(pixels, Qt.TransformationMode.SmoothTransformation)
        if not rounded.save(str(dest / "ic_launcher_round.png")):
            raise RuntimeError(f"Could not save {density} round icon")
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    images = []
    for size in sizes:
        raster = artwork.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not raster.save(buffer, "PNG"):
            raise RuntimeError(f"Could not encode the {size}px icon")
        images.append(bytes(buffer.data()))
        buffer.close()
    offset = 6 + 16 * len(sizes)
    header = struct.pack("<HHH", 0, 1, len(sizes))
    entries = []
    for size, data in zip(sizes, images):
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    output = folder / "Perch App Icon.ico"
    output.write_bytes(header + b"".join(entries) + b"".join(images))
    preview = folder.parent.parent / "Build" / "Preview"
    preview.mkdir(parents=True, exist_ok=True)
    if not raster.save(str(preview / "Perch Icon.png"), "PNG"):
        raise RuntimeError("Could not save the icon preview")
    print(f"Created {output.name} with {len(sizes)} resolutions.")


if __name__ == "__main__":
    create_icon()
