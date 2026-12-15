"""Draw the SyncX icon and save .ico (Windows), .icns (macOS) and .png files into assets/."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from PySide6.QtWidgets import QApplication  # noqa: E402

from syncx.ui.widgets import logo_pixmap  # noqa: E402

app = QApplication.instance() or QApplication([])
out = Path(__file__).resolve().parents[1] / "assets"
out.mkdir(exist_ok=True)
logo_pixmap(256).save(str(out / "syncx.png"))
from PIL import Image  # noqa: E402

img = Image.open(out / "syncx.png").convert("RGBA")
img.save(out / "syncx.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(out / "syncx.icns")
print("icons written to", out)
