"""
Parça Stüdyosu — Aşama 2 Sunucusu (FastAPI)

Görevleri:
1. Web arayüzünü (HTML, CSS, JS, yerel Three.js dosyaları) sunmak.
2. Aktif tarama klasöründeki gerçek OBJ modelini analiz edip altlık kâğıdını otomatik
   temizlemek (`temiz_*.obj`), parçanın en uzun dış kenarına otomatik A-B referans
   noktaları önermek ve hem temiz hem ham modeli sunmak.
3. Kareli kâğıt (örn. 1 kare = 5 mm) kullanıldıysa kâğıt dokusundan 2D FFT ile
   otomatik ön ölçek tahmin etmek ("durum": "tahmin" olarak işaretlenir) veya
   kullanıcının kumpas/cetvel ölçüsünü ("durum": "olculdu") `olcek.json`a kaydetmek.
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

from backend.geometri import (
    kaynak_obj_bul,
    kareli_kagit_olcegi_bul,
    taramayi_analiz_et_ve_temizle,
)

KOK_DIZIN = Path(__file__).resolve().parent.parent
ARAYUZ_DIZIN = KOK_DIZIN / "frontend"
VERI_DIZIN = KOK_DIZIN / "data"
VARSAYILAN_TARAMA = VERI_DIZIN / "aktif_tarama"
ASAMA1_ORNEK = KOK_DIZIN.parent / "parca-tarama" / "ornek_sonuc"
AYAR_DOSYASI = VERI_DIZIN / "oturum.json"

IZINLI_UZANTILAR = {".obj", ".mtl", ".png", ".jpg", ".jpeg", ".webp"}


def aktif_klasor_kaydet(yol: Path) -> None:
    VERI_DIZIN.mkdir(parents=True, exist_ok=True)
    AYAR_DOSYASI.write_text(
        json.dumps({"aktif_klasor": str(yol.resolve())}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def baslangic_klasoru_hazirla() -> Path:
    VERI_DIZIN.mkdir(parents=True, exist_ok=True)
    if AYAR_DOSYASI.exists():
        try:
            kayit = json.loads(AYAR_DOSYASI.read_text(encoding="utf-8"))
            yol = Path(kayit.get("aktif_klasor", "")).expanduser().resolve()
            if yol.is_dir() and kaynak_obj_bul(yol) is not None:
                return yol
        except Exception:
            pass

    if not VARSAYILAN_TARAMA.exists() and ASAMA1_ORNEK.is_dir():
        shutil.copytree(ASAMA1_ORNEK, VARSAYILAN_TARAMA)
    else:
        VARSAYILAN_TARAMA.mkdir(parents=True, exist_ok=True)

    aktif_klasor_kaydet(VARSAYILAN_TARAMA)
    return VARSAYILAN_TARAMA


AKTIF_KLASOR: Path = baslangic_klasoru_hazirla()


def belirsizlik_listesi_uret(analiz: dict, olcek: Optional[dict]) -> list[dict]:
    """
    Modeldeki her ana ölçünün 'Ölçüldü' (yeşil) mü yoksa 'Tahmin / Varsayım' (kırmızı)
    mı olduğunu açıkça listeler. Ölçülmeyen hiçbir değer kesin gösterilmez.
    """
    boy_br, en_br, yuk_br = analiz["parca_ham_boyut"]
    katsayi = olcek["olcek_katsayisi"] if olcek else None
    olcek_kesin_mi = bool(olcek and olcek.get("durum") == "olculdu")

    liste: list[dict] = []
    if olcek_kesin_mi:
        liste.append(
            {
                "ad": olcek.get("aciklama") or "Referans uzunluk (A ↔ B)",
                "deger": f"{olcek['gercek_mesafe_mm']:.2f} mm",
                "durum": "olculdu",
                "etiket": "Ölçüldü",
            }
        )
    elif katsayi:
        liste.append(
            {
                "ad": "Parça toplam boyu (A ↔ B)",
                "deger": f"~{boy_br * katsayi:.1f} mm",
                "durum": "tahmin",
                "etiket": "Tahmin (Kumpasla doğrulayın)",
            }
        )
    else:
        liste.append(
            {
                "ad": "Parça toplam boyu (A ↔ B)",
                "deger": "Henüz ölçeklenmedi",
                "durum": "tahmin",
                "etiket": "İlk ölçü bekleniyor",
            }
        )

    liste.append(
        {
            "ad": "Parça dış genişliği",
            "deger": f"~{en_br * katsayi:.1f} mm" if katsayi else f"{en_br:.3f} br",
            "durum": "tahmin",
            "etiket": "Tahmin (Ölçü alınacak)",
        }
    )
    liste.append(
        {
            "ad": "Parça dış kalınlığı / yüksekliği",
            "deger": f"~{yuk_br * katsayi:.1f} mm" if katsayi else f"{yuk_br:.3f} br",
            "durum": "tahmin",
            "etiket": "Tahmin (Ölçü alınacak)",
        }
    )
    return liste


def tarama_bilgisi_oku(klasor: Path) -> dict:
    kaynak_obj = kaynak_obj_bul(klasor)
    if kaynak_obj is None:
        raise HTTPException(
            status_code=404,
            detail=f"Bu klasörde .obj dosyası bulunamadı: {klasor}",
        )

    analiz = taramayi_analiz_et_ve_temizle(klasor)
    aday_mtl = kaynak_obj.with_suffix(".mtl")
    if not aday_mtl.exists():
        mtller = sorted(klasor.glob("*.mtl"))
        aday_mtl = mtller[0] if mtller else None

    olcek_yolu = klasor / "olcek.json"
    olcek_verisi = None
    if olcek_yolu.exists():
        try:
            olcek_verisi = json.loads(olcek_yolu.read_text(encoding="utf-8"))
        except Exception:
            olcek_verisi = None

    temiz_obj_adi = analiz["temiz_obj"]
    return {
        "klasor_yolu": str(klasor),
        "klasor_adi": klasor.name,
        "obj_dosyasi": kaynak_obj.name,
        "temiz_obj_dosyasi": temiz_obj_adi,
        "mtl_dosyasi": aday_mtl.name if aday_mtl and aday_mtl.exists() else None,
        "ham_obj_url": f"/api/tarama/dosya/{kaynak_obj.name}",
        "temiz_obj_url": f"/api/tarama/dosya/{temiz_obj_adi}",
        "mtl_url": (
            f"/api/tarama/dosya/{aday_mtl.name}"
            if aday_mtl and aday_mtl.exists()
            else None
        ),
        "zemin_temizlendi": analiz["zemin_temizlendi"],
        "ham_kose_sayisi": analiz["ham_kose_sayisi"],
        "ham_ucgen_sayisi": analiz["ham_ucgen_sayisi"],
        "temiz_kose_sayisi": analiz["temiz_kose_sayisi"],
        "temiz_ucgen_sayisi": analiz["temiz_ucgen_sayisi"],
        "parca_ham_boyut": analiz["parca_ham_boyut"],
        "onerilen_ab": analiz["onerilen_ab"],
        "olcek": olcek_verisi,
        "belirsizlikler": belirsizlik_listesi_uret(analiz, olcek_verisi),
    }


class OlcekIstegi(BaseModel):
    nokta_a: list[float] = Field(..., min_length=3, max_length=3)
    nokta_b: list[float] = Field(..., min_length=3, max_length=3)
    gercek_mesafe_mm: float = Field(..., gt=0)
    aciklama: Optional[str] = Field(default="")


class KareliAltlikIstegi(BaseModel):
    kare_mm: float = Field(default=5.0, gt=0.5, le=100.0)


class KlasorDegistirIstegi(BaseModel):
    klasor_yolu: str


app = FastAPI(title="Parça Stüdyosu API", version="0.2.1")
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
    if kaynak_obj_bul(yeni_yol) is None:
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
    if not all(
        math.isfinite(v) for v in (ax, ay, az, bx, by, bz, istek.gercek_mesafe_mm)
    ):
        raise HTTPException(status_code=400, detail="Geçersiz sayısal değer gönderildi.")

    ham_mesafe = math.sqrt((bx - ax) ** 2 + (by - ay) ** 2 + (bz - az) ** 2)
    if ham_mesafe < 1e-6:
        raise HTTPException(
            status_code=400,
            detail="A ve B noktaları birbirine çok yakın veya aynı nokta.",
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
        "kaynak": "kullanici_olcumu",
        "guncellenme_zamani": datetime.now(timezone.utc).isoformat(),
    }

    olcek_yolu = AKTIF_KLASOR / "olcek.json"
    gecici_yol = AKTIF_KLASOR / "olcek.json.tmp"
    gecici_yol.write_text(json.dumps(kayit, ensure_ascii=False, indent=2), encoding="utf-8")
    gecici_yol.replace(olcek_yolu)

    return tarama_bilgisi_oku(AKTIF_KLASOR)


@app.post("/api/olcek/kareli-kagit")
def kareli_kagit_olcekle(istek: KareliAltlikIstegi) -> dict:
    try:
        analiz = taramayi_analiz_et_ve_temizle(AKTIF_KLASOR)
        bulgu = kareli_kagit_olcegi_bul(AKTIF_KLASOR, kare_mm=istek.kare_mm)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    onerilen = analiz["onerilen_ab"]
    katsayi = bulgu["olcek_katsayisi"]
    tahmini_ab_mm = round(onerilen["ham_mesafe"] * katsayi, 2)

    kayit = {
        "nokta_a": onerilen["nokta_a"],
        "nokta_b": onerilen["nokta_b"],
        "ham_mesafe": onerilen["ham_mesafe"],
        "gercek_mesafe_mm": tahmini_ab_mm,
        "olcek_katsayisi": katsayi,
        "aciklama": f"Kareli altlık ({istek.kare_mm:g} mm kare) ön tahmini",
        "durum": "tahmin",
        "kaynak": "kareli_kagit",
        "kare_mm": bulgu["kare_mm"],
        "sinyal_orani": bulgu["sinyal_orani"],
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
