"""
Parça Stüdyosu — Aşama 2 Sunucusu (FastAPI)

Görevleri:
1. Web arayüzünü (HTML, CSS, JS, yerel Three.js dosyaları) sunmak.
2. Aktif tarama klasöründeki gerçek OBJ, MTL ve doku (PNG/JPG) dosyalarını okumak,
   köşe/üçgen sayısı ile ham boyut zarfını hesaplamak.
3. Kullanıcının 3D model üzerinde seçtiği iki nokta (A, B) ve girdiği gerçek
   milimetre mesafesinden ölçek katsayısını hesaplayıp `olcek.json` dosyasına kaydetmek.
"""

from __future__ import annotations

import json
import math
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

KOK_DIZIN = Path(__file__).resolve().parent.parent
ARAYUZ_DIZIN = KOK_DIZIN / "frontend"
VERI_DIZIN = KOK_DIZIN / "data"
VARSAYILAN_TARAMA = VERI_DIZIN / "aktif_tarama"
ASAMA1_ORNEK = KOK_DIZIN.parent / "parca-tarama" / "ornek_sonuc"
AYAR_DOSYASI = VERI_DIZIN / "oturum.json"

IZINLI_UZANTILAR = {".obj", ".mtl", ".png", ".jpg", ".jpeg", ".webp"}


def baslangic_klasoru_hazirla() -> Path:
    """İlk çalıştırmada Aşama 1'de üretilen gerçek taramayı veri klasörüne kopyalar."""
    VERI_DIZIN.mkdir(parents=True, exist_ok=True)
    if AYAR_DOSYASI.exists():
        try:
            kayit = json.loads(AYAR_DOSYASI.read_text(encoding="utf-8"))
            yol = Path(kayit.get("aktif_klasor", "")).expanduser().resolve()
            if yol.is_dir() and list(yol.glob("*.obj")):
                return yol
        except Exception:
            pass

    if not VARSAYILAN_TARAMA.exists() and ASAMA1_ORNEK.is_dir():
        shutil.copytree(ASAMA1_ORNEK, VARSAYILAN_TARAMA)
    else:
        VARSAYILAN_TARAMA.mkdir(parents=True, exist_ok=True)

    aktif_klasor_kaydet(VARSAYILAN_TARAMA)
    return VARSAYILAN_TARAMA


def aktif_klasor_kaydet(yol: Path) -> None:
    VERI_DIZIN.mkdir(parents=True, exist_ok=True)
    AYAR_DOSYASI.write_text(
        json.dumps({"aktif_klasor": str(yol.resolve())}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


AKTIF_KLASOR: Path = baslangic_klasoru_hazirla()
# OBJ önbelleği: dosya değişmedikçe her istekte 130 bin satırı tekrar okumamak için.
_OBJ_ONBELLEK: dict[str, tuple[float, dict]] = {}


def obj_ozeti_hesapla(obj_yolu: Path) -> dict:
    """OBJ dosyasından gerçek köşe sayısını, üçgen sayısını ve ham kutu boyutunu okur."""
    anahtar = str(obj_yolu.resolve())
    mtime = obj_yolu.stat().st_mtime
    if anahtar in _OBJ_ONBELLEK and _OBJ_ONBELLEK[anahtar][0] == mtime:
        return _OBJ_ONBELLEK[anahtar][1]

    kose_sayisi = 0
    ucgen_sayisi = 0
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")

    with obj_yolu.open("r", encoding="utf-8", errors="ignore") as f:
        for satir in f:
            if satir.startswith("v "):
                parcalar = satir.split()
                if len(parcalar) >= 4:
                    x, y, z = float(parcalar[1]), float(parcalar[2]), float(parcalar[3])
                    kose_sayisi += 1
                    if x < min_x:
                        min_x = x
                    if y < min_y:
                        min_y = y
                    if z < min_z:
                        min_z = z
                    if x > max_x:
                        max_x = x
                    if y > max_y:
                        max_y = y
                    if z > max_z:
                        max_z = z
            elif satir.startswith("f "):
                # Çokgen yüzleri üçgen sayısına çevir (n köşeli yüz = n - 2 üçgen)
                kose_adedi = len(satir.split()) - 1
                if kose_adedi >= 3:
                    ucgen_sayisi += kose_adedi - 2

    if kose_sayisi == 0:
        min_x = min_y = min_z = max_x = max_y = max_z = 0.0

    ozet = {
        "kose_sayisi": kose_sayisi,
        "ucgen_sayisi": ucgen_sayisi,
        "ham_zarf": {
            "min": [round(min_x, 6), round(min_y, 6), round(min_z, 6)],
            "max": [round(max_x, 6), round(max_y, 6), round(max_z, 6)],
            "boyut": [
                round(max_x - min_x, 6),
                round(max_y - min_y, 6),
                round(max_z - min_z, 6),
            ],
        },
    }
    _OBJ_ONBELLEK[anahtar] = (mtime, ozet)
    return ozet


def tarama_bilgisi_oku(klasor: Path) -> dict:
    obj_dosyalari = sorted(klasor.glob("*.obj"))
    if not obj_dosyalari:
        raise HTTPException(
            status_code=404,
            detail=f"Bu klasörde .obj dosyası bulunamadı: {klasor}",
        )

    obj_yolu = obj_dosyalari[0]
    aday_mtl = obj_yolu.with_suffix(".mtl")
    if not aday_mtl.exists():
        mtller = sorted(klasor.glob("*.mtl"))
        aday_mtl = mtller[0] if mtller else None

    ozet = obj_ozeti_hesapla(obj_yolu)
    olcek_yolu = klasor / "olcek.json"
    olcek_verisi = None
    if olcek_yolu.exists():
        try:
            olcek_verisi = json.loads(olcek_yolu.read_text(encoding="utf-8"))
        except Exception:
            olcek_verisi = None

    return {
        "klasor_yolu": str(klasor),
        "klasor_adi": klasor.name,
        "obj_dosyasi": obj_yolu.name,
        "mtl_dosyasi": aday_mtl.name if aday_mtl and aday_mtl.exists() else None,
        "obj_url": f"/api/tarama/dosya/{obj_yolu.name}",
        "mtl_url": (
            f"/api/tarama/dosya/{aday_mtl.name}"
            if aday_mtl and aday_mtl.exists()
            else None
        ),
        **ozet,
        "olcek": olcek_verisi,
    }


class OlcekIstegi(BaseModel):
    nokta_a: list[float] = Field(..., min_length=3, max_length=3)
    nokta_b: list[float] = Field(..., min_length=3, max_length=3)
    gercek_mesafe_mm: float = Field(..., gt=0)
    aciklama: Optional[str] = Field(default="")


class KlasorDegistirIstegi(BaseModel):
    klasor_yolu: str


app = FastAPI(title="Parça Stüdyosu API", version="0.2.0")
app.mount("/static", StaticFiles(directory=str(ARAYUZ_DIZIN)), name="static")


@app.get("/")
def ana_sayfa() -> FileResponse:
    return FileResponse(ARAYUZ_DIZIN / "index.html")


@app.get("/api/tarama")
def tarama_getir() -> dict:
    return tarama_bilgisi_oku(AKTIF_KLASOR)


@app.get("/api/tarama/dosya/{dosya_adi}")
def tarama_dosyasi_sun(dosya_adi: str) -> FileResponse:
    if "/" in dosya_adi or "\\" in dosya_adi or ".." in dosya_adi:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı.")
    hedef = (AKTIF_KLASOR / dosya_adi).resolve()
    if hedef.parent != AKTIF_KLASOR.resolve() or not hedef.is_file():
        raise HTTPException(status_code=404, detail=f"Dosya bulunamadı: {dosya_adi}")
    if hedef.suffix.lower() not in IZINLI_UZANTILAR:
        raise HTTPException(status_code=403, detail="Bu dosya türüne izin verilmiyor.")
    return FileResponse(hedef)


@app.post("/api/tarama/klasor")
def tarama_klasoru_degistir(istek: KlasorDegistirIstegi) -> dict:
    global AKTIF_KLASOR
    yeni_yol = Path(istek.klasor_yolu.strip()).expanduser().resolve()
    if not yeni_yol.is_dir():
        raise HTTPException(status_code=400, detail=f"Klasör bulunamadı: {yeni_yol}")
    if not list(yeni_yol.glob("*.obj")):
        raise HTTPException(
            status_code=400,
            detail=f"Seçilen klasörde .obj uzantılı 3D model yok: {yeni_yol}",
        )
    AKTIF_KLASOR = yeni_yol
    aktif_klasor_kaydet(AKTIF_KLASOR)
    return tarama_bilgisi_oku(AKTIF_KLASOR)


@app.post("/api/olcek")
def olcek_kaydet(istek: OlcekIstegi) -> dict:
    ax, ay, az = istek.nokta_a
    bx, by, bz = istek.nokta_b
    if not all(math.isfinite(v) for v in (ax, ay, az, bx, by, bz, istek.gercek_mesafe_mm)):
        raise HTTPException(status_code=400, detail="Geçersiz sayısal değer gönderildi.")

    ham_mesafe = math.sqrt((bx - ax) ** 2 + (by - ay) ** 2 + (bz - az) ** 2)
    if ham_mesafe < 1e-6:
        raise HTTPException(
            status_code=400,
            detail="A ve B noktaları birbirine çok yakın veya aynı nokta. Lütfen iki ayrı nokta seçin.",
        )

    katsayi = istek.gercek_mesafe_mm / ham_mesafe
    kayit = {
        "nokta_a": [round(ax, 6), round(ay, 6), round(az, 6)],
        "nokta_b": [round(bx, 6), round(by, 6), round(bz, 6)],
        "ham_mesafe": round(ham_mesafe, 6),
        "gercek_mesafe_mm": round(istek.gercek_mesafe_mm, 4),
        "olcek_katsayisi": round(katsayi, 6),
        "aciklama": (istek.aciklama or "").strip()[:120],
        "durum": "olculdu",
        "guncellenme_zamani": datetime.now(timezone.utc).isoformat(),
    }

    olcek_yolu = AKTIF_KLASOR / "olcek.json"
    gecici_yol = AKTIF_KLASOR / "olcek.json.tmp"
    gecici_yol.write_text(json.dumps(kayit, ensure_ascii=False, indent=2), encoding="utf-8")
    gecici_yol.replace(olcek_yolu)

    return tarama_bilgisi_oku(AKTIF_KLASOR)


@app.delete("/api/olcek")
def olcek_sifirla() -> dict:
    olcek_yolu = AKTIF_KLASOR / "olcek.json"
    if olcek_yolu.exists():
        olcek_yolu.unlink()
    return tarama_bilgisi_oku(AKTIF_KLASOR)
