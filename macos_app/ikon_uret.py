"""
Parça Stüdyosu — macOS Uygulama Simgesi (.iconset -> AppIcon.icns) Üretici
Koyu antrasit (#14171c) yuvarlatılmış kare üzerinde turuncu (#f97316) 3B izometrik
mekanik parça ve kumpas ölçü çizgileri çizer.
"""

from pathlib import Path
import sys
from PIL import Image, ImageDraw


def ikon_ciz(boyut: int = 1024) -> Image.Image:
    im = Image.new("RGBA", (boyut, boyut), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    # macOS Big Sur / Sequoia squircle oranında kenar boşluğu (~%10)
    m = int(boyut * 0.095)
    r = int(boyut * 0.19)

    # Dış gölge / çerçeve ve koyu zemin
    d.rounded_rectangle([m, m, boyut - m, boyut - m], radius=r, fill=(20, 23, 28, 255), outline=(58, 66, 82, 255), width=max(2, boyut // 128))
    ic_m = m + max(4, boyut // 72)
    d.rounded_rectangle([ic_m, ic_m, boyut - ic_m, boyut - ic_m], radius=int(r * 0.9), fill=(24, 28, 35, 255))

    # Arka planda ince 10 mm teknik ızgara
    adim = boyut // 12
    for c in range(ic_m + adim, boyut - ic_m, adim):
        d.line([(c, ic_m + 12), (c, boyut - ic_m - 12)], fill=(36, 42, 54, 180), width=max(1, boyut // 340))
        d.line([(ic_m + 12, c), (boyut - ic_m - 12, c)], fill=(36, 42, 54, 180), width=max(1, boyut // 340))

    cx, cy = boyut * 0.5, boyut * 0.50

    # İzometrik 3B mekanik parça (üst, sol-ön, sağ-ön yüzeyler)
    ust = [
        (cx, cy - boyut * 0.22),
        (cx + boyut * 0.27, cy - boyut * 0.07),
        (cx, cy + boyut * 0.08),
        (cx - boyut * 0.27, cy - boyut * 0.07),
    ]
    sol = [
        (cx - boyut * 0.27, cy - boyut * 0.07),
        (cx, cy + boyut * 0.08),
        (cx, cy + boyut * 0.23),
        (cx - boyut * 0.27, cy + boyut * 0.08),
    ]
    sag = [
        (cx, cy + boyut * 0.08),
        (cx + boyut * 0.27, cy - boyut * 0.07),
        (cx + boyut * 0.27, cy + boyut * 0.08),
        (cx, cy + boyut * 0.23),
    ]

    d.polygon(sol, fill=(214, 92, 16, 255))
    d.polygon(sag, fill=(172, 68, 10, 255))
    d.polygon(ust, fill=(249, 115, 22, 255))

    # Üst yüzeyde iki kademeli rulman yuvası (elips)
    for ox, oy in [(-boyut * 0.09, -boyut * 0.07), (boyut * 0.09, -boyut * 0.07)]:
        ex, ey = cx + ox, cy + oy
        rx, ry = boyut * 0.068, boyut * 0.040
        d.ellipse([ex - rx, ey - ry, ex + rx, ey + ry], fill=(124, 45, 18, 255), outline=(254, 215, 170, 230), width=max(2, boyut // 220))
        irx, iry = rx * 0.56, ry * 0.56
        d.ellipse([ex - irx, ey - iry + ry * 0.14, ex + irx, ey + iry + ry * 0.14], fill=(20, 23, 28, 255))

    # Alt kısımda teknik kumpas ölçü oku (A <-> B)
    ay = cy + boyut * 0.285
    ax1, ax2 = cx - boyut * 0.24, cx + boyut * 0.24
    kal = max(3, boyut // 110)
    renk_olcu = (56, 189, 248, 255)
    d.line([(ax1, ay), (ax2, ay)], fill=renk_olcu, width=kal)
    d.line([(ax1, ay - boyut * 0.028), (ax1, ay + boyut * 0.028)], fill=renk_olcu, width=kal)
    d.line([(ax2, ay - boyut * 0.028), (ax2, ay + boyut * 0.028)], fill=renk_olcu, width=kal)

    return im


def iconset_olustur(hedef_iconset: Path) -> None:
    hedef_iconset.mkdir(parents=True, exist_ok=True)
    ana = ikon_ciz(1024)
    boyutlar = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]
    for ad, px in boyutlar:
        kucuk = ana.resize((px, px), Image.Resampling.LANCZOS)
        kucuk.save(hedef_iconset / ad, format="PNG")


if __name__ == "__main__":
    hedef = Path(sys.argv[1])
    iconset_olustur(hedef)
    print(f"Iconset hazir: {hedef}")
