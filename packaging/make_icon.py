"""Generates packaging/quotemaster.ico: a plain navy square with orange 'QM'. It is a generic APPLICATION icon,
NOT the MILAB/Al Batha logo (no square logo asset was supplied). Replace the .ico with the official one if desired."""
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("quotemaster.ico")
S = 256
im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(im)
d.rounded_rectangle([8, 8, S - 8, S - 8], radius=44, fill=(0x1A, 0x30, 0x46, 255))
d.rectangle([40, 188, S - 40, 196], fill=(0xEF, 0x7E, 0x22, 255))
font = None
for f in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
    try:
        font = ImageFont.truetype(f, 120); break
    except OSError:
        pass
font = font or ImageFont.load_default()
d.text((S // 2, 112), "QM", font=font, fill=(255, 255, 255, 255), anchor="mm")
im.save(out, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("wrote", out)
