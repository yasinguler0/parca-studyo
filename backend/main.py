"""
Parça Stüdyosu — Sunucu (FastAPI) — Aşama 3

Görevleri:
1. Web arayüzünü ve yerel Three.js dosyalarını sunmak.
2. Proje klasörlerini yönetmek (oluşturma, listeleme, yeniden adlandırma, silme).
3. Fotoğraf yükleme/silme ve macOS 'sips' ile küçük önizlemeler üretmek.
4. Swift tarama programını (Apple Object Capture) arka planda çalıştırıp ilerlemesini raporlamak.
5. Taramayı analiz edip altlık kâğıdını temizlemek; ölçeği (A-B veya kareli altlık) ve
   cetvel ölçümlerini proje klasörüne kaydetmek.
"""

from __future__ import annotations

import math
import secrets
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.ag_kalibrasyon import (
    ai_kumpas_belirsizlik_denetle,
    ai_kumpas_plani_olustur,
    kalibre_edilmis_ag_uret,
    kullanici_iki_nokta_kumpas_eslestir,
    yuksek_detay_baski_stl_uret,
)
from backend.ai_servis import (
    ai_durum,
    gemini_ile_analiz_et,
    gemini_katman_revize,
    gemini_olculeri_denetle,
    taslak_katmanlara_gecir,
)
from backend.ayarlar import (
    arayuz_dizini,
    ayarlari_kaydet,
    ayarlari_oku,
    tarayici_yolu,
    veri_dizini,
)
from backend.goruntu_uret import stl_cok_acili_ozet_uret
from backend.cad_motor import (
    cad_tarama_farki_hesapla,
    katmanlari_birlestir_kod,
    katmanli_cad_uret,
)
from backend.disa_aktar import (
    TOLERANS_PROFILLERI,
    baski_modeli_uret,
    dosya_adi_temizle,
    proje_zip_olustur,
    tolerans_kaydet,
    tolerans_oku,
)
from backend.geometri import (
    kaynak_obj_bul,
    kareli_kagit_olcegi_bul,
    taramayi_analiz_et_ve_temizle,
)
from backend.yuzey_onarim import yuzey_onar_ve_tirasla
from backend.projeler import (
    ProjeDeposu,
    TaramaYoneticisi,
    guvenli_dosya_adi,
    json_oku,
    json_yaz,
    kucuk_resim_uret,
    simdi_iso,
    tarama_obj_var_mi,
)

ARAYUZ_DIZIN = arayuz_dizini()
VERI_DIZIN = veri_dizini()
PROJE_DIZIN = VERI_DIZIN / "projeler"
ESKI_ORNEK = VERI_DIZIN / "aktif_tarama"
TARAYICI = tarayici_yolu()
TARAMA_DOSYA_UZANTILARI = {".obj", ".mtl", ".png", ".jpg", ".jpeg", ".webp"}

depo = ProjeDeposu(PROJE_DIZIN)


def _tarama_sonrasi(klasor: Path) -> None:
    taramayi_analiz_et_ve_temizle(klasor, zorla=True)


tarayici = TaramaYoneticisi(depo, TARAYICI, _tarama_sonrasi)


def eski_ornegi_projeye_tasi() -> None:
    """Aşama 2'deki tek örnek taramayı (data/aktif_tarama) ilk açılışta bir projeye dönüştürür."""
    if depo.kimlikler():
        return
    if not (ESKI_ORNEK.is_dir() and kaynak_obj_bul(ESKI_ORNEK)):
        return
    pid = depo.olustur("Test parçası — rulman yuvası")
    shutil.copytree(ESKI_ORNEK, depo.tarama_klasoru(pid))
    depo.meta_guncelle(
        pid,
        son_tarama={
            "basarili": True,
            "tarih": simdi_iso(),
            "detay": "medium",
            "not": "Aşama 1 komut satırı taramasından aktarıldı.",
        },
    )


eski_ornegi_projeye_tasi()


# ---------------------------------------------------------------- yardımcılar
def proje_yolu(pid: str) -> Path:
    try:
        return depo.yol(pid)
    except KeyError:
        raise HTTPException(status_code=404, detail="Proje bulunamadı.")


def ozet(pid: str) -> dict:
    proje_yolu(pid)
    return depo.ozet(pid, tarayici.canli_durum(pid))


def tarama_suruyorsa_engelle(pid: str) -> None:
    if tarayici.calisan_proje() == pid:
        raise HTTPException(
            status_code=409,
            detail="Bu projede tarama sürüyor. Bitmesini bekleyin veya taramayı iptal edin.",
        )


def tarama_klasoru_gerekli(pid: str) -> Path:
    proje_yolu(pid)
    klasor = depo.tarama_klasoru(pid)
    if not tarama_obj_var_mi(klasor):
        raise HTTPException(
            status_code=404,
            detail="Bu projede henüz 3D tarama yok. Önce Tarama adımını tamamlayın.",
        )
    return klasor


def foto_listesi(pid: str) -> list[dict]:
    liste = []
    for f in depo.fotograflar(pid):
        kucuk_var = depo.kucuk_yolu(pid, f.name).exists()
        liste.append(
            {
                "ad": f.name,
                "boyut": f.stat().st_size,
                "kucuk_url": f"/api/projeler/{pid}/kucuk/{quote(f.name)}" if kucuk_var else None,
            }
        )
    return liste


def belirsizlik_listesi_uret(analiz: dict, olcek: Optional[dict]) -> list[dict]:
    """Ana ölçülerin 'Ölçüldü' mü yoksa 'Tahmin' mi olduğunu açıkça listeler."""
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


def model_bilgisi(pid: str) -> dict:
    klasor = tarama_klasoru_gerekli(pid)
    kaynak = kaynak_obj_bul(klasor)
    assert kaynak is not None
    try:
        analiz = taramayi_analiz_et_ve_temizle(klasor)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=f"Tarama analiz edilemedi: {e}")

    mtl = kaynak.with_suffix(".mtl")
    if not mtl.exists():
        adaylar = sorted(klasor.glob("*.mtl"))
        mtl = adaylar[0] if adaylar else None

    olcek = json_oku(klasor / "olcek.json", None)
    kumpas_plani = json_oku(klasor / "kumpas_plani.json", None)
    onarim_meta = yuzey_onar_ve_tirasla(klasor)
    onarilmis_ad = onarim_meta.get("onarilmis_obj")
    onarilmis_var = bool(onarilmis_ad and (klasor / onarilmis_ad).is_file())
    taban = f"/api/projeler/{pid}/tarama-dosya/"
    kalibre_ad = (kumpas_plani or {}).get("kalibre_obj")
    kalibre_var = bool(kalibre_ad and (klasor / kalibre_ad).is_file())
    t_ek = quote((kumpas_plani or {}).get("guncelleme") or onarim_meta.get("tarih") or "")
    temiz_ad_secim = onarilmis_ad if onarilmis_var else analiz["temiz_obj"]
    return {
        "proje_id": pid,
        "obj_dosyasi": kaynak.name,
        "dosya_taban_url": taban,
        "ham_obj_url": taban + quote(kaynak.name),
        "temiz_obj_url": f"{taban}{quote(temiz_ad_secim)}?t={t_ek}",
        "kalibre_obj_url": f"{taban}{quote(kalibre_ad)}?t={t_ek}" if kalibre_var else None,
        "mtl_url": taban + quote(mtl.name) if mtl and mtl.exists() else None,
        "zemin_temizlendi": analiz["zemin_temizlendi"],
        "yuzey_onarim": onarim_meta,
        "ham_kose_sayisi": analiz["ham_kose_sayisi"],
        "ham_ucgen_sayisi": analiz["ham_ucgen_sayisi"],
        "temiz_kose_sayisi": analiz["temiz_kose_sayisi"],
        "temiz_ucgen_sayisi": onarim_meta.get("onarilmis_ucgen_sayisi") or analiz["temiz_ucgen_sayisi"],
        "parca_ham_boyut": analiz["parca_ham_boyut"],
        "yukari_vektor": (analiz.get("obb_cerceve") or {}).get("eksen_z") or [0.0, 1.0, 0.0],
        "onerilen_ab": analiz["onerilen_ab"],
        "olcek": olcek,
        "kumpas_plani": kumpas_plani,
        "ai": ai_durum(),
        "ekipmanlar": {"tum": TUM_EKIPMANLAR, "secili": ekipmanlari_oku()},
        "belirsizlikler": belirsizlik_listesi_uret(analiz, olcek),
        "cetvel": json_oku(klasor / "cetvel.json", []),
    }


def nokta_dogrula(*degerler: float) -> None:
    if not all(math.isfinite(v) for v in degerler):
        raise HTTPException(status_code=400, detail="Geçersiz sayısal değer gönderildi.")


# ---------------------------------------------------------------- istek modelleri
class ProjeIstegi(BaseModel):
    ad: str = Field(..., min_length=1, max_length=80)
    aciklama: str = Field(default="", max_length=500)


class ProjeGuncelleIstegi(BaseModel):
    ad: Optional[str] = Field(default=None, max_length=80)
    aciklama: Optional[str] = Field(default=None, max_length=500)


class TaramaIstegi(BaseModel):
    detay: str = "medium"
    hassas: bool = True
    sirali: bool = True


class OlcekIstegi(BaseModel):
    nokta_a: list[float] = Field(..., min_length=3, max_length=3)
    nokta_b: list[float] = Field(..., min_length=3, max_length=3)
    gercek_mesafe_mm: float = Field(..., gt=0)
    aciklama: Optional[str] = Field(default="")


class KareliAltlikIstegi(BaseModel):
    kare_mm: float = Field(default=5.0, gt=0.5, le=100.0)


class CetvelIstegi(BaseModel):
    nokta_1: list[float] = Field(..., min_length=3, max_length=3)
    nokta_2: list[float] = Field(..., min_length=3, max_length=3)


app = FastAPI(title="Parça Stüdyosu API", version="0.5.1")
app.mount("/static", StaticFiles(directory=str(ARAYUZ_DIZIN)), name="static")


@app.middleware("http")
async def onbellek_kontrolu(istek_nesnesi: Request, sonraki):
    yanit = await sonraki(istek_nesnesi)
    yol = istek_nesnesi.url.path
    if yol == "/" or (yol.startswith("/static/") and not yol.startswith("/static/vendor/")):
        yanit.headers["Cache-Control"] = "no-cache"
    return yanit


@app.get("/")
def ana_sayfa() -> FileResponse:
    return FileResponse(ARAYUZ_DIZIN / "index.html")


# ---------------------------------------------------------------- projeler
@app.get("/api/projeler")
def projeleri_listele() -> dict:
    liste = [depo.ozet(pid, tarayici.canli_durum(pid)) for pid in depo.kimlikler()]
    liste.sort(key=lambda p: p.get("guncelleme") or "", reverse=True)
    return {"projeler": liste}


@app.post("/api/projeler")
def proje_olustur(istek: ProjeIstegi) -> dict:
    pid = depo.olustur(istek.ad, istek.aciklama)
    return ozet(pid)


@app.get("/api/projeler/{pid}")
def proje_getir(pid: str) -> dict:
    return ozet(pid)


@app.patch("/api/projeler/{pid}")
def proje_guncelle(pid: str, istek: ProjeGuncelleIstegi) -> dict:
    proje_yolu(pid)
    guncellenecek: dict = {}
    if istek.ad is not None:
        guncellenecek["ad"] = istek.ad.strip()[:80] or "Adsız parça"
    if istek.aciklama is not None:
        guncellenecek["aciklama"] = istek.aciklama.strip()[:500]
    if guncellenecek:
        depo.meta_guncelle(pid, **guncellenecek)
    return ozet(pid)


@app.delete("/api/projeler/{pid}")
def proje_sil(pid: str) -> dict:
    proje_yolu(pid)
    tarama_suruyorsa_engelle(pid)
    depo.sil(pid)
    return {"silindi": pid}


# ---------------------------------------------------------------- fotoğraflar
@app.get("/api/projeler/{pid}/fotograflar")
def fotograflari_listele(pid: str) -> dict:
    proje_yolu(pid)
    return {"fotograflar": foto_listesi(pid)}


@app.post("/api/projeler/{pid}/fotograflar")
def fotograf_yukle(pid: str, dosyalar: list[UploadFile] = File(...)) -> dict:
    proje_yolu(pid)
    tarama_suruyorsa_engelle(pid)
    kaydedilen: list[str] = []
    reddedilen: list[dict] = []
    for d in dosyalar:
        try:
            kaydedilen.append(depo.fotograf_kaydet(pid, d.filename or "", d.file))
        except ValueError as e:
            reddedilen.append({"ad": d.filename, "neden": str(e)})

    foto_klasoru = proje_yolu(pid) / "fotograflar"
    with ThreadPoolExecutor(max_workers=4) as havuz:
        sonuclar = list(
            havuz.map(
                lambda ad: kucuk_resim_uret(foto_klasoru / ad, depo.kucuk_yolu(pid, ad)),
                kaydedilen,
            )
        )
    onizlemesiz = [ad for ad, ok in zip(kaydedilen, sonuclar) if not ok]
    if kaydedilen:
        depo.dokun(pid)
    return {
        "kaydedilen": kaydedilen,
        "reddedilen": reddedilen,
        "onizlemesiz": onizlemesiz,
        "fotograflar": foto_listesi(pid),
        "proje": ozet(pid),
    }


@app.delete("/api/projeler/{pid}/fotograflar/{ad}")
def fotograf_sil(pid: str, ad: str) -> dict:
    proje_yolu(pid)
    tarama_suruyorsa_engelle(pid)
    try:
        depo.fotograf_sil(pid, ad)
    except (ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="Fotoğraf bulunamadı.")
    depo.dokun(pid)
    return {"fotograflar": foto_listesi(pid), "proje": ozet(pid)}


@app.get("/api/projeler/{pid}/kucuk/{ad}")
def kucuk_resim(pid: str, ad: str) -> FileResponse:
    proje_yolu(pid)
    try:
        ad = guvenli_dosya_adi(ad)
    except ValueError:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı.")
    kucuk = depo.kucuk_yolu(pid, ad)
    if not kucuk.exists():
        foto = proje_yolu(pid) / "fotograflar" / ad
        if not (foto.is_file() and kucuk_resim_uret(foto, kucuk)):
            raise HTTPException(status_code=404, detail="Önizleme bulunamadı.")
    return FileResponse(kucuk, media_type="image/jpeg")


# ---------------------------------------------------------------- tarama
@app.post("/api/projeler/{pid}/tarama")
def tarama_baslat(pid: str, istek: TaramaIstegi) -> dict:
    proje_yolu(pid)
    try:
        return tarayici.baslat(pid, istek.detay, istek.hassas, istek.sirali)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.get("/api/projeler/{pid}/tarama/durum")
def tarama_durumu(pid: str) -> dict:
    proje_yolu(pid)
    canli = tarayici.canli_durum(pid)
    if canli:
        return canli
    return {"calisiyor": False, "gunluk": [], "sonuc": depo.meta(pid).get("son_tarama")}


@app.post("/api/projeler/{pid}/tarama/iptal")
def tarama_iptal(pid: str) -> dict:
    proje_yolu(pid)
    try:
        tarayici.iptal(pid)
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return tarama_durumu(pid)


@app.get("/api/projeler/{pid}/model")
def model_getir(pid: str) -> dict:
    return model_bilgisi(pid)


@app.get("/api/projeler/{pid}/tarama-dosya/{ad}")
def tarama_dosyasi(pid: str, ad: str) -> FileResponse:
    klasor = tarama_klasoru_gerekli(pid)
    try:
        ad = guvenli_dosya_adi(ad)
    except ValueError:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı.")
    hedef = (klasor / ad).resolve()
    if hedef.parent != klasor.resolve() or not hedef.is_file():
        raise HTTPException(status_code=404, detail=f"Dosya bulunamadı: {ad}")
    if hedef.suffix.lower() not in TARAMA_DOSYA_UZANTILARI:
        raise HTTPException(status_code=403, detail="Bu dosya türüne izin verilmiyor.")
    return FileResponse(hedef)


# ---------------------------------------------------------------- ölçek
@app.post("/api/projeler/{pid}/olcek")
def olcek_kaydet(pid: str, istek: OlcekIstegi) -> dict:
    klasor = tarama_klasoru_gerekli(pid)
    ax, ay, az = istek.nokta_a
    bx, by, bz = istek.nokta_b
    nokta_dogrula(ax, ay, az, bx, by, bz, istek.gercek_mesafe_mm)
    ham = math.dist(istek.nokta_a, istek.nokta_b)
    if ham < 1e-6:
        raise HTTPException(status_code=400, detail="A ve B noktaları birbirine çok yakın veya aynı nokta.")
    json_yaz(
        klasor / "olcek.json",
        {
            "nokta_a": [round(v, 6) for v in istek.nokta_a],
            "nokta_b": [round(v, 6) for v in istek.nokta_b],
            "ham_mesafe": round(ham, 6),
            "gercek_mesafe_mm": round(istek.gercek_mesafe_mm, 4),
            "olcek_katsayisi": round(istek.gercek_mesafe_mm / ham, 6),
            "aciklama": (istek.aciklama or "").strip()[:120],
            "durum": "olculdu",
            "kaynak": "kullanici_olcumu",
            "guncellenme_zamani": simdi_iso(),
        },
    )
    mevcut_plan = json_oku(klasor / "kumpas_plani.json", None)
    if mevcut_plan:
        kalibre_edilmis_ag_uret(klasor, mevcut_plan)
    _baski_onbellek_temizle(proje_yolu(pid))
    depo.dokun(pid)
    return model_bilgisi(pid)


@app.post("/api/projeler/{pid}/olcek/kareli-kagit")
def kareli_kagit_olcekle(pid: str, istek: KareliAltlikIstegi) -> dict:
    klasor = tarama_klasoru_gerekli(pid)
    try:
        analiz = taramayi_analiz_et_ve_temizle(klasor)
        bulgu = kareli_kagit_olcegi_bul(klasor, kare_mm=istek.kare_mm)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    onerilen = analiz["onerilen_ab"]
    katsayi = bulgu["olcek_katsayisi"]
    json_yaz(
        klasor / "olcek.json",
        {
            "nokta_a": onerilen["nokta_a"],
            "nokta_b": onerilen["nokta_b"],
            "ham_mesafe": onerilen["ham_mesafe"],
            "gercek_mesafe_mm": round(onerilen["ham_mesafe"] * katsayi, 2),
            "olcek_katsayisi": katsayi,
            "aciklama": f"Kareli altlık ({istek.kare_mm:g} mm kare) ön tahmini",
            "durum": "tahmin",
            "kaynak": "kareli_kagit",
            "kare_mm": bulgu["kare_mm"],
            "sinyal_orani": bulgu["sinyal_orani"],
            "guncellenme_zamani": simdi_iso(),
        },
    )
    depo.dokun(pid)
    return model_bilgisi(pid)


@app.post("/api/projeler/{pid}/olcek/onayla")
def olcek_onayla(pid: str) -> dict:
    """Kullanıcı kareli altlık ön ölçeğini inceleyip onayladığında ölçek adımını tamamlanmış ('olculdu') işaretler."""
    klasor = tarama_klasoru_gerekli(pid)
    olcek = json_oku(klasor / "olcek.json", None)
    if not olcek or not olcek.get("olcek_katsayisi"):
        raise HTTPException(status_code=400, detail="Onaylanacak bir ön ölçek bulunamadı. Önce A-B ölçüsü girin veya kareli altlıktan hesaplayın.")
    olcek["durum"] = "olculdu"
    olcek["guncellenme_zamani"] = simdi_iso()
    json_yaz(klasor / "olcek.json", olcek)
    mevcut_plan = json_oku(klasor / "kumpas_plani.json", None)
    if mevcut_plan:
        kalibre_edilmis_ag_uret(klasor, mevcut_plan)
    _baski_onbellek_temizle(proje_yolu(pid))
    depo.dokun(pid)
    return model_bilgisi(pid)


@app.delete("/api/projeler/{pid}/olcek")
def olcek_sifirla(pid: str) -> dict:
    klasor = tarama_klasoru_gerekli(pid)
    (klasor / "olcek.json").unlink(missing_ok=True)
    (klasor / "kumpas_plani.json").unlink(missing_ok=True)
    for f in klasor.glob("kalibre_*.obj"):
        f.unlink(missing_ok=True)
    _baski_onbellek_temizle(proje_yolu(pid))
    depo.dokun(pid)
    return model_bilgisi(pid)


# ---------------------------------------------------------------- Gerçek 3B Ağ Üzerinde Kumpas Kalibrasyonu
class KumpasOlcuGuncelleIstegi(BaseModel):
    deger_mm: float = Field(..., gt=0)
    durum: str = Field(default="olculdu")
    alet: Optional[str] = Field(default=None)
    nokta_1: Optional[list[float]] = Field(default=None, min_length=3, max_length=3)
    nokta_2: Optional[list[float]] = Field(default=None, min_length=3, max_length=3)


class ManuelKumpasEkleIstegi(BaseModel):
    ad: str = Field(..., min_length=1, max_length=80)
    olcum_tipi: str = Field(default="dis_cene")
    nokta_1: list[float] = Field(..., min_length=3, max_length=3)
    nokta_2: list[float] = Field(..., min_length=3, max_length=3)
    deger_mm: Optional[float] = Field(default=None, gt=0)


def _baski_onbellek_temizle(p: Path) -> None:
    (p / "cad" / "baski_meta.json").unlink(missing_ok=True)


@app.post("/api/projeler/{pid}/kumpas/planla")
def kumpas_plani_olustur_uc(pid: str, istek: AiAnalizIstegi) -> dict:
    p = proje_yolu(pid)
    klasor = tarama_klasoru_gerekli(pid)
    try:
        ai_kumpas_plani_olustur(p, klasor, ek_not=istek.ek_not, ekipmanlar=ekipmanlari_oku())
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Kumpas ölçüm planı oluşturulamadı: {e}")
    _baski_onbellek_temizle(p)
    depo.dokun(pid)
    return model_bilgisi(pid)


@app.patch("/api/projeler/{pid}/kumpas/olcu/{olcu_id}")
def kumpas_olcusu_guncelle_uc(pid: str, olcu_id: str, istek: KumpasOlcuGuncelleIstegi) -> dict:
    p = proje_yolu(pid)
    klasor = tarama_klasoru_gerekli(pid)
    plan = json_oku(klasor / "kumpas_plani.json", None)
    if not plan:
        raise HTTPException(status_code=404, detail="Önce AI ile kumpas ölçüm planını oluşturun.")
    if istek.durum not in {"olculdu", "tahmin", "deneme"}:
        raise HTTPException(status_code=400, detail="Geçersiz ölçü durumu.")

    olcek = json_oku(klasor / "olcek.json", None)
    s0 = float(olcek["olcek_katsayisi"]) if olcek and olcek.get("olcek_katsayisi") else 1.0

    hedef = None
    for o in plan.get("olculer") or []:
        if o["id"] == olcu_id:
            hedef = o
            break
    if hedef is None:
        raise HTTPException(status_code=404, detail="Ölçü bulunamadı.")

    # Kullanıcı 3B model üzerinde özel P1-P2 noktası seçtiyse o köşelere ve eksene kilitle
    if istek.nokta_1 and istek.nokta_2:
        nokta_dogrula(*istek.nokta_1, *istek.nokta_2)
        eslesme = kullanici_iki_nokta_kumpas_eslestir(klasor, istek.nokta_1, istek.nokta_2)
        hedef.update(eslesme)

    hedef["deger_mm"] = round(float(istek.deger_mm), 3)
    hedef["durum"] = istek.durum
    if istek.alet:
        hedef["kullanilan_alet"] = istek.alet

    kalibre_edilmis_ag_uret(klasor, plan)
    _baski_onbellek_temizle(p)
    depo.dokun(pid)
    return model_bilgisi(pid)


@app.post("/api/projeler/{pid}/kumpas/manuel-ekle")
def kumpas_manuel_olcu_ekle(pid: str, istek: ManuelKumpasEkleIstegi) -> dict:
    p = proje_yolu(pid)
    klasor = tarama_klasoru_gerekli(pid)
    nokta_dogrula(*istek.nokta_1, *istek.nokta_2)
    olcek = json_oku(klasor / "olcek.json", None)
    if not olcek or not olcek.get("olcek_katsayisi"):
        raise HTTPException(status_code=400, detail="Önce ana referans ölçeğini (A ↔ B) kaydedin.")

    eslesme = kullanici_iki_nokta_kumpas_eslestir(klasor, istek.nokta_1, istek.nokta_2)
    plan = json_oku(klasor / "kumpas_plani.json", None) or {
        "tarih": simdi_iso(),
        "model": "manuel",
        "parca_ozeti": "Kullanıcı tanımlı 3B kumpas kalibrasyonu",
        "plan_ozeti": "Model üzerinden seçilen kumpas ölçüleri",
        "denetim_turu": 0,
        "son_denetim": None,
        "olculer": [],
    }
    yeni_deger = round(float(istek.deger_mm), 3) if istek.deger_mm else eslesme["tahmini_mm"]
    plan["olculer"].append({
        "id": f"manuel_{secrets.token_hex(3)}",
        "ad": istek.ad.strip(),
        "bolge": "Elle Seçilen",
        "aciklama": f"3B model üzerinde seçilen iki yüzey noktası arası ({eslesme['eksen']} ekseni)",
        "olcum_tipi": istek.olcum_tipi if istek.olcum_tipi in ("dis_cene", "ic_cene", "derinlik_cubugu") else "dis_cene",
        "olcum_yontemi": "Dijital kumpas",
        **eslesme,
        "deger_mm": yeni_deger,
        "durum": "olculdu" if istek.deger_mm else "tahmin",
        "tur": 1,
    })
    kalibre_edilmis_ag_uret(klasor, plan)
    _baski_onbellek_temizle(p)
    depo.dokun(pid)
    return model_bilgisi(pid)


@app.delete("/api/projeler/{pid}/kumpas/olcu/{olcu_id}")
def kumpas_olcusu_sil_uc(pid: str, olcu_id: str) -> dict:
    p = proje_yolu(pid)
    klasor = tarama_klasoru_gerekli(pid)
    plan = json_oku(klasor / "kumpas_plani.json", None)
    if not plan:
        raise HTTPException(status_code=404, detail="Kumpas ölçüm planı bulunamadı.")
    eski = plan.get("olculer") or []
    yeni = [o for o in eski if o.get("id") != olcu_id]
    if len(yeni) == len(eski):
        raise HTTPException(status_code=404, detail="Silinecek ölçü bulunamadı.")
    plan["olculer"] = yeni
    kalibre_edilmis_ag_uret(klasor, plan)
    _baski_onbellek_temizle(p)
    depo.dokun(pid)
    return model_bilgisi(pid)


@app.post("/api/projeler/{pid}/kumpas/denetle")
def kumpas_belirsizlik_denetle_uc(pid: str) -> dict:
    p = proje_yolu(pid)
    klasor = tarama_klasoru_gerekli(pid)
    try:
        ai_kumpas_belirsizlik_denetle(p, klasor, ekipmanlar=ekipmanlari_oku())
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Belirsizlik denetiminde hata oluştu: {e}")
    depo.dokun(pid)
    return model_bilgisi(pid)


# ---------------------------------------------------------------- cetvel
@app.post("/api/projeler/{pid}/cetvel")
def cetvel_ekle(pid: str, istek: CetvelIstegi) -> dict:
    klasor = tarama_klasoru_gerekli(pid)
    nokta_dogrula(*istek.nokta_1, *istek.nokta_2)
    ham = math.dist(istek.nokta_1, istek.nokta_2)
    if ham < 1e-6:
        raise HTTPException(status_code=400, detail="İki nokta aynı; farklı iki noktaya tıklayın.")
    liste = json_oku(klasor / "cetvel.json", [])
    liste.append(
        {
            "id": secrets.token_hex(4),
            "no": max((o.get("no", 0) for o in liste), default=0) + 1,
            "nokta_1": [round(v, 6) for v in istek.nokta_1],
            "nokta_2": [round(v, 6) for v in istek.nokta_2],
            "ham_mesafe": round(ham, 6),
            "tarih": simdi_iso(),
        }
    )
    json_yaz(klasor / "cetvel.json", liste)
    depo.dokun(pid)
    return {"cetvel": liste}


@app.delete("/api/projeler/{pid}/cetvel/{olcum_id}")
def cetvel_sil(pid: str, olcum_id: str) -> dict:
    klasor = tarama_klasoru_gerekli(pid)
    liste = [o for o in json_oku(klasor / "cetvel.json", []) if o.get("id") != olcum_id]
    json_yaz(klasor / "cetvel.json", liste)
    depo.dokun(pid)
    return {"cetvel": liste}


@app.delete("/api/projeler/{pid}/cetvel")
def cetvel_temizle(pid: str) -> dict:
    klasor = tarama_klasoru_gerekli(pid)
    json_yaz(klasor / "cetvel.json", [])
    depo.dokun(pid)
    return {"cetvel": []}


# ---------------------------------------------------------------- Aşama 4 & 5: AI Analiz, Katmanlı CAD ve Ekipmanlar
EKIPMAN_DOSYASI = VERI_DIZIN / "ekipmanlar.json"
TUM_EKIPMANLAR = [
    "Dijital kumpas",
    "Cetvel",
    "Tarayıcı",
    "Kâğıt-kalem",
    "Oyun hamuru",
    "Radyüs mastarı",
    "Profil tarağı",
    "Diş tarağı",
]


def ekipmanlari_oku() -> list[str]:
    kayit = json_oku(EKIPMAN_DOSYASI, None)
    if isinstance(kayit, list) and kayit:
        return [str(x) for x in kayit if x in TUM_EKIPMANLAR]
    return ["Dijital kumpas", "Cetvel"]


class EkipmanIstegi(BaseModel):
    secili: list[str]


class AiAnalizIstegi(BaseModel):
    ek_not: str = Field(default="", max_length=500)


class KatmanRevizeIstegi(BaseModel):
    duzeltme: str = Field(..., min_length=3, max_length=600)
    hedef_katman_id: Optional[str] = Field(default=None)


class KatmanDurumIstegi(BaseModel):
    aktif: Optional[bool] = None
    kilitli: Optional[bool] = None


class ParametreGuncelleIstegi(BaseModel):
    deger_mm: float = Field(..., gt=0)
    durum: str = Field(default="olculdu")  # "olculdu" | "tahmin" | "deneme"
    alet: Optional[str] = Field(default=None)


class VarsayimKararIstegi(BaseModel):
    karar: str = Field(..., pattern="^(evet|hayir|bekliyor)$")


def _gecmis_oku(p: Path) -> list[dict]:
    veri = json_oku(p / "cad" / "gecmis.json", [])
    return veri if isinstance(veri, list) else []


def _gecmise_yedekle(p: Path) -> None:
    mevcut = json_oku(p / "cad" / "taslak.json", None)
    if not mevcut:
        return
    gecmis = _gecmis_oku(p)
    gecmis.append(mevcut)
    if len(gecmis) > 15:
        gecmis = gecmis[-15:]
    (p / "cad").mkdir(parents=True, exist_ok=True)
    json_yaz(p / "cad" / "gecmis.json", gecmis)


def _cad_taslak_yaniti(pid: str, taslak: Optional[dict]) -> dict:
    p = proje_yolu(pid)
    durum = ai_durum()
    ekipman = {"tum": TUM_EKIPMANLAR, "secili": ekipmanlari_oku()}
    gecmis_sayisi = len(_gecmis_oku(p))
    if not taslak:
        return {"ai": durum, "ekipmanlar": ekipman, "gecmis_sayisi": gecmis_sayisi, "taslak": None}
    taslak = taslak_katmanlara_gecir(dict(taslak))
    cad_taban = f"/api/projeler/{pid}/cad-dosya/"
    stl_ad = (taslak.get("cad_sonuc") or {}).get("stl_dosyasi")
    step_ad = (taslak.get("cad_sonuc") or {}).get("step_dosyasi")
    cad_4aci_var = (p / "cad" / "cad_4aci.png").is_file()
    t_ek = quote(taslak.get("tarih", ""))
    kopya = {
        **taslak,
        "build123d_kodu": katmanlari_birlestir_kod(taslak.get("katmanlar", [])),
        "stl_url": f"{cad_taban}{stl_ad}?t={t_ek}" if stl_ad else None,
        "step_url": f"{cad_taban}{step_ad}" if step_ad else None,
        "ozet_gorsel_url": f"{cad_taban}tarama_4aci.png?t={t_ek}",
        "cad_gorsel_url": f"{cad_taban}cad_4aci.png?t={t_ek}" if cad_4aci_var else None,
    }
    return {"ai": durum, "ekipmanlar": ekipman, "gecmis_sayisi": gecmis_sayisi, "taslak": kopya}


@app.get("/api/ai/durum")
def ai_durum_getir() -> dict:
    return ai_durum()


class AyarGuncelleIstegi(BaseModel):
    api_anahtari: Optional[str] = Field(default=None, max_length=300)
    model: Optional[str] = Field(default=None, max_length=80)


@app.get("/api/ayarlar")
def ayarlari_getir() -> dict:
    return ayarlari_oku()


@app.put("/api/ayarlar")
def ayarlari_guncelle(istek: AyarGuncelleIstegi) -> dict:
    return ayarlari_kaydet(istek.api_anahtari, istek.model)


@app.get("/api/ekipmanlar")
def ekipmanlari_getir() -> dict:
    return {"tum": TUM_EKIPMANLAR, "secili": ekipmanlari_oku()}


@app.put("/api/ekipmanlar")
def ekipmanlari_kaydet(istek: EkipmanIstegi) -> dict:
    temiz = [x for x in istek.secili if x in TUM_EKIPMANLAR]
    json_yaz(EKIPMAN_DOSYASI, temiz)
    return {"tum": TUM_EKIPMANLAR, "secili": temiz}


@app.get("/api/projeler/{pid}/cad")
def cad_taslak_getir(pid: str) -> dict:
    p = proje_yolu(pid)
    taslak_yolu = p / "cad" / "taslak.json"
    taslak = json_oku(taslak_yolu, None)
    if taslak and taslak.get("sapma") is None:
        tarama_dir = depo.tarama_klasoru(pid)
        olcek = json_oku(tarama_dir / "olcek.json", None)
        katsayi = olcek.get("olcek_katsayisi") if olcek else None
        stl_ad = (taslak.get("cad_sonuc") or {}).get("stl_dosyasi")
        if katsayi and stl_ad:
            taslak["sapma"] = cad_tarama_farki_hesapla(tarama_dir, p / "cad" / stl_ad, katsayi)
            json_yaz(taslak_yolu, taslak)
    return _cad_taslak_yaniti(pid, taslak)


@app.post("/api/projeler/{pid}/cad/analiz")
def cad_ai_analiz_baslat(pid: str, istek: AiAnalizIstegi) -> dict:
    p = proje_yolu(pid)
    tarama_dir = tarama_klasoru_gerekli(pid)
    olcek = json_oku(tarama_dir / "olcek.json", None)
    if not olcek or olcek.get("durum") != "olculdu" or not olcek.get("olcek_katsayisi"):
        raise HTTPException(
            status_code=400,
            detail="AI analizine ve ölçüme geçmeden önce 3. Ölçek adımında referans ölçeği kaydedip onaylamanız gerekir.",
        )
    katsayi = olcek.get("olcek_katsayisi")
    try:
        taslak = gemini_ile_analiz_et(
            p, tarama_dir, katsayi, ek_not=istek.ek_not, ekipmanlar=ekipmanlari_oku()
        )
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI analizi sırasında hata oluştu: {e}")

    _gecmise_yedekle(p)
    json_yaz(p / "cad" / "taslak.json", taslak)
    depo.dokun(pid)
    return _cad_taslak_yaniti(pid, taslak)


@app.post("/api/projeler/{pid}/cad/denetle")
def cad_olculeri_denetle(pid: str) -> dict:
    p = proje_yolu(pid)
    tarama_dir = tarama_klasoru_gerekli(pid)
    taslak_yolu = p / "cad" / "taslak.json"
    taslak = json_oku(taslak_yolu, None)
    if not taslak:
        raise HTTPException(status_code=404, detail="Önce AI taslak modeli oluşturun.")
    olcek = json_oku(tarama_dir / "olcek.json", None)
    katsayi = olcek.get("olcek_katsayisi") if olcek else None
    try:
        yeni_taslak = gemini_olculeri_denetle(
            p, tarama_dir, taslak, katsayi, ekipmanlar=ekipmanlari_oku()
        )
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ölçü ve belirsizlik denetiminde hata oluştu: {e}")

    _gecmise_yedekle(p)
    json_yaz(taslak_yolu, yeni_taslak)
    depo.dokun(pid)
    return _cad_taslak_yaniti(pid, yeni_taslak)


@app.post("/api/projeler/{pid}/cad/revize")
def cad_katman_revize_et(pid: str, istek: KatmanRevizeIstegi) -> dict:
    p = proje_yolu(pid)
    tarama_dir = tarama_klasoru_gerekli(pid)
    taslak_yolu = p / "cad" / "taslak.json"
    taslak = json_oku(taslak_yolu, None)
    if not taslak:
        raise HTTPException(status_code=404, detail="Önce ilk AI taslak modelini oluşturun.")
    olcek = json_oku(tarama_dir / "olcek.json", None)
    katsayi = olcek.get("olcek_katsayisi") if olcek else None
    try:
        yeni_taslak = gemini_katman_revize(
            p,
            tarama_dir,
            taslak,
            katsayi,
            duzeltme_istegi=istek.duzeltme,
            hedef_katman_id=istek.hedef_katman_id,
            ekipmanlar=ekipmanlari_oku(),
        )
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Katman revizyonunda hata oluştu: {e}")

    _gecmise_yedekle(p)
    json_yaz(taslak_yolu, yeni_taslak)
    depo.dokun(pid)
    return _cad_taslak_yaniti(pid, yeni_taslak)


@app.post("/api/projeler/{pid}/cad/geri-al")
def cad_geri_al(pid: str) -> dict:
    p = proje_yolu(pid)
    gecmis = _gecmis_oku(p)
    if not gecmis:
        raise HTTPException(status_code=400, detail="Geri alınacak önceki sürüm yok.")
    onceki = gecmis.pop()
    json_yaz(p / "cad" / "gecmis.json", gecmis)
    return _katmanlarla_yeniden_uret(pid, p, onceki, yedekle=False)


def _katmanlarla_yeniden_uret(pid: str, p: Path, taslak: dict, yedekle: bool = True) -> dict:
    tarama_dir = tarama_klasoru_gerekli(pid)
    taslak = taslak_katmanlara_gecir(taslak)
    param_sozluk = {o["id"]: float(o["deger_mm"]) for o in taslak.get("parametreler", [])}
    try:
        cad_sonuc = katmanli_cad_uret(taslak["katmanlar"], param_sozluk, p / "cad")
    except RuntimeError as e:
        raise HTTPException(
            status_code=422,
            detail=f"3D CAD modeli yeniden üretilemedi: {e}",
        )
    if yedekle:
        _gecmise_yedekle(p)
    olcek = json_oku(tarama_dir / "olcek.json", None)
    katsayi = olcek.get("olcek_katsayisi") if olcek else None
    stl_yolu = p / "cad" / cad_sonuc["stl_dosyasi"]
    stl_cok_acili_ozet_uret(stl_yolu, p / "cad" / "cad_4aci.png")
    taslak["cad_sonuc"] = cad_sonuc
    taslak["sapma"] = cad_tarama_farki_hesapla(tarama_dir, stl_yolu, katsayi)
    taslak["tarih"] = simdi_iso()
    json_yaz(p / "cad" / "taslak.json", taslak)
    depo.dokun(pid)
    return _cad_taslak_yaniti(pid, taslak)


@app.patch("/api/projeler/{pid}/cad/katman/{katman_id}")
def cad_katman_durum_guncelle(pid: str, katman_id: str, istek: KatmanDurumIstegi) -> dict:
    p = proje_yolu(pid)
    taslak = json_oku(p / "cad" / "taslak.json", None)
    if not taslak:
        raise HTTPException(status_code=404, detail="Önce AI taslak modeli oluşturun.")
    taslak = taslak_katmanlara_gecir(taslak)
    bulundu = False
    for k in taslak["katmanlar"]:
        if k["id"] == katman_id:
            if istek.aktif is not None:
                k["aktif"] = istek.aktif
            if istek.kilitli is not None:
                k["kilitli"] = istek.kilitli
            bulundu = True
            break
    if not bulundu:
        raise HTTPException(status_code=404, detail="Katman bulunamadı.")
    if not any(k.get("aktif", True) for k in taslak["katmanlar"]):
        raise HTTPException(status_code=400, detail="En az bir katman aktif kalmalıdır.")
    return _katmanlarla_yeniden_uret(pid, p, taslak)


@app.delete("/api/projeler/{pid}/cad/katman/{katman_id}")
def cad_katman_sil(pid: str, katman_id: str) -> dict:
    p = proje_yolu(pid)
    taslak = json_oku(p / "cad" / "taslak.json", None)
    if not taslak:
        raise HTTPException(status_code=404, detail="Önce AI taslak modeli oluşturun.")
    taslak = taslak_katmanlara_gecir(taslak)
    if len(taslak["katmanlar"]) <= 1:
        raise HTTPException(status_code=400, detail="Son kalan ana katman silinemez.")
    yeni = [k for k in taslak["katmanlar"] if k["id"] != katman_id]
    if len(yeni) == len(taslak["katmanlar"]):
        raise HTTPException(status_code=404, detail="Katman bulunamadı.")
    taslak["katmanlar"] = yeni
    return _katmanlarla_yeniden_uret(pid, p, taslak)


@app.patch("/api/projeler/{pid}/cad/parametre/{param_id}")
def cad_parametre_guncelle(pid: str, param_id: str, istek: ParametreGuncelleIstegi) -> dict:
    p = proje_yolu(pid)
    taslak = json_oku(p / "cad" / "taslak.json", None)
    if not taslak:
        raise HTTPException(status_code=404, detail="Önce AI taslak modeli oluşturun.")
    if istek.durum not in {"olculdu", "tahmin", "deneme"}:
        raise HTTPException(status_code=400, detail="Geçersiz ölçü durumu.")

    hedef_oge = None
    for oge in taslak.get("parametreler", []):
        if oge["id"] == param_id:
            oge["deger_mm"] = round(float(istek.deger_mm), 3)
            oge["durum"] = istek.durum
            if istek.alet:
                oge["kullanilan_alet"] = istek.alet
            hedef_oge = oge
            break
    if hedef_oge is None:
        raise HTTPException(status_code=404, detail=f"Parametre bulunamadı: {param_id}")

    # Kullanıcı bir eşitlik varsayımına "evet" dediyse aynı kategorideki kardeş parametreleri de eşitle
    if istek.durum == "olculdu":
        es_idler: set[str] = set()
        for v in taslak.get("varsayimlar", []):
            etkilenen = v.get("etkilenen_parametreler") or []
            if v.get("karar") == "evet" and param_id in etkilenen:
                es_idler.update(etkilenen)
        es_idler.discard(param_id)
        if es_idler:
            for oge in taslak.get("parametreler", []):
                if oge["id"] in es_idler and oge.get("kategori") == hedef_oge.get("kategori"):
                    oge["deger_mm"] = round(float(istek.deger_mm), 3)
                    oge["durum"] = "olculdu"
                    if istek.alet:
                        oge["kullanilan_alet"] = f"{istek.alet} (eşitlik varsayımıyla)"

    return _katmanlarla_yeniden_uret(pid, p, taslak)


@app.patch("/api/projeler/{pid}/cad/varsayim/{varsayim_id}")
def cad_varsayim_karar(pid: str, varsayim_id: str, istek: VarsayimKararIstegi) -> dict:
    p = proje_yolu(pid)
    taslak_yolu = p / "cad" / "taslak.json"
    taslak = json_oku(taslak_yolu, None)
    if not taslak:
        raise HTTPException(status_code=404, detail="Önce AI taslak modeli oluşturun.")
    bulundu = False
    for v in taslak.get("varsayimlar", []):
        if v["id"] == varsayim_id:
            v["karar"] = istek.karar
            bulundu = True
            break
    if not bulundu:
        raise HTTPException(status_code=404, detail=f"Varsayım bulunamadı: {varsayim_id}")
    json_yaz(taslak_yolu, taslak)
    depo.dokun(pid)
    return _cad_taslak_yaniti(pid, taslak)


@app.get("/api/projeler/{pid}/cad-dosya/{ad}")
def cad_dosyasi_sun(pid: str, ad: str) -> FileResponse:
    p = proje_yolu(pid)
    cad_dir = p / "cad"
    try:
        ad = guvenli_dosya_adi(ad)
    except ValueError:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı.")
    hedef = (cad_dir / ad).resolve()
    if hedef.parent != cad_dir.resolve() or not hedef.is_file():
        raise HTTPException(status_code=404, detail=f"CAD dosyası bulunamadı: {ad}")
    if hedef.suffix.lower() not in {".stl", ".step", ".png", ".py"}:
        raise HTTPException(status_code=403, detail="Bu dosya türüne izin verilmiyor.")
    return FileResponse(hedef)


# ---------------------------------------------------------------- Aşama 6: Baskıya Hazırlama, Tolerans, Deneme Parçası, Günlük, Sürümler ve Dışa Aktar
BASKI_SONUC_ETIKETLERI = {
    "tam_oturdu": "Tam oturdu",
    "siki": "Sıkı geldi",
    "gevsek": "Gevşek kaldı",
    "olmadi": "Uymadı / yeniden ölçülecek",
}


class ToleransIstegi(BaseModel):
    profil: str = Field(default="qidi_q2_asa", max_length=40)
    yazici_malzeme: str = Field(default="Qidi Q2 — ASA", max_length=80)
    cekme_xy_yuzde: float = Field(default=0.50, ge=-5.0, le=10.0)
    cekme_z_yuzde: float = Field(default=0.20, ge=-5.0, le=10.0)
    delik_payi_mm: float = Field(default=0.20, ge=-2.0, le=5.0)
    pim_payi_mm: float = Field(default=-0.10, ge=-5.0, le=2.0)


class DenemeKesimIstegi(BaseModel):
    min_x: float
    max_x: float
    min_y: float
    max_y: float
    min_z: float
    max_z: float


class SurumKaydetIstegi(BaseModel):
    etiket: str = Field(..., min_length=1, max_length=80)
    notlar: str = Field(default="", max_length=300)


def _surumleri_oku(p: Path) -> list[dict]:
    veri = json_oku(p / "cad" / "surumler.json", [])
    return veri if isinstance(veri, list) else []


def _baski_gunlugu_oku(pid: str, p: Path) -> list[dict]:
    ham = json_oku(p / "baski_gunlugu.json", [])
    if not isinstance(ham, list):
        return []
    sonuc = []
    for k in reversed(ham):
        kopya = dict(k)
        foto_ad = kopya.get("foto_adi")
        if foto_ad and (p / "baski_fotolar" / foto_ad).is_file():
            kopya["foto_url"] = f"/api/projeler/{pid}/baski-foto/{quote(foto_ad)}"
        else:
            kopya["foto_url"] = None
        sonuc.append(kopya)
    return sonuc


def _disa_aktar_durumu(pid: str) -> dict:
    p = proje_yolu(pid)
    cad_dir = p / "cad"
    tarama_dir = depo.tarama_klasoru(pid)
    tarama_var = tarama_obj_var_mi(tarama_dir)
    olcek = json_oku(tarama_dir / "olcek.json", None) if tarama_var else None
    olcek_hazir = bool(tarama_var and olcek and olcek.get("durum") == "olculdu" and olcek.get("olcek_katsayisi"))
    kumpas_plani = json_oku(tarama_dir / "kumpas_plani.json", None) if tarama_var else None

    tolerans = tolerans_oku(p)
    gunluk = _baski_gunlugu_oku(pid, p)
    surumler_ham = _surumleri_oku(p)
    surumler_ozet = [
        {
            "id": s["id"],
            "etiket": s["etiket"],
            "notlar": s.get("notlar", ""),
            "tarih": s["tarih"],
            "katman_sayisi": 1,
            "olculen_sayisi": sum(
                1 for prm in ((s.get("kumpas_plani") or {}).get("olculer") or []) if prm.get("durum") == "olculdu"
            ),
            "toplam_parametre": len((s.get("kumpas_plani") or {}).get("olculer") or []),
        }
        for s in reversed(surumler_ham)
    ]

    if not olcek_hazir:
        return {
            "hazir": False,
            "proje": ozet(pid),
            "profiller": TOLERANS_PROFILLERI,
            "tolerans": tolerans,
            "baski_sonuc": None,
            "deneme_sonuc": None,
            "nominal_sonuc": None,
            "olcu_ozeti": None,
            "surumler": surumler_ozet,
            "baski_gunlugu": gunluk,
        }

    baski_meta_yolu = cad_dir / "baski_meta.json"
    baski_meta = json_oku(baski_meta_yolu, None)

    imza = f"ag|{(kumpas_plani or {}).get('guncelleme', '')}|{olcek.get('guncellenme_zamani', '')}|{tolerans.get('guncelleme', '')}"
    if (
        not baski_meta
        or baski_meta.get("kaynak_imza") != imza
        or not (cad_dir / "baski_hazir.stl").is_file()
    ):
        baski_meta = yuksek_detay_baski_stl_uret(p, tarama_dir, tolerans, kesim=None)
        baski_meta["kaynak_imza"] = imza
        json_yaz(baski_meta_yolu, baski_meta)

    cad_taban = f"/api/projeler/{pid}/cad-dosya/"
    b_ek = quote(baski_meta.get("tarih", ""))
    baski_yanit = {
        **baski_meta,
        "stl_url": f"{cad_taban}{baski_meta['stl_dosyasi']}?t={b_ek}",
        "step_url": None,
    }

    deneme_meta = json_oku(cad_dir / "deneme_meta.json", None)
    deneme_yanit = None
    if deneme_meta and (cad_dir / "deneme_parcasi.stl").is_file():
        d_ek = quote(deneme_meta.get("tarih", ""))
        deneme_yanit = {
            **deneme_meta,
            "stl_url": f"{cad_taban}deneme_parcasi.stl?t={d_ek}",
            "step_url": None,
        }

    nominal_yanit = {
        "stl_dosyasi": "taslak.stl",
        "stl_url": f"{cad_taban}taslak.stl?t={b_ek}" if (cad_dir / "taslak.stl").is_file() else None,
        "step_url": None,
    }

    olculer = (kumpas_plani or {}).get("olculer") or []
    if olculer:
        olcu_ozeti = {
            "toplam": len(olculer),
            "olculdu": sum(1 for x in olculer if x.get("durum") == "olculdu"),
            "deneme": sum(1 for x in olculer if x.get("durum") == "deneme"),
            "tahmin": sum(1 for x in olculer if x.get("durum") not in ("olculdu", "deneme")),
        }
    else:
        olcu_ozeti = {"toplam": 1, "olculdu": 1, "deneme": 0, "tahmin": 0}

    # 4. Baskı & Aktar adımında da onarılmış ve kalibre edilmiş modeli GERÇEK RENKLİ dokusuyla gösterebilmek için:
    analiz_d = taramayi_analiz_et_ve_temizle(tarama_dir)
    onarim_d = yuzey_onar_ve_tirasla(tarama_dir)
    kaynak_d = kaynak_obj_bul(tarama_dir)
    mtl_d = kaynak_d.with_suffix(".mtl") if kaynak_d else None
    if not (mtl_d and mtl_d.exists()):
        aday_mtller = sorted(tarama_dir.glob("*.mtl"))
        mtl_d = aday_mtller[0] if aday_mtller else None
    kal_ad_d = (kumpas_plani or {}).get("kalibre_obj")
    renkli_ad = (
        kal_ad_d
        if kal_ad_d and (tarama_dir / kal_ad_d).is_file()
        else (onarim_d.get("onarilmis_obj") or analiz_d["temiz_obj"])
    )
    tarama_taban = f"/api/projeler/{pid}/tarama-dosya/"
    r_ek = quote((kumpas_plani or {}).get("guncelleme") or onarim_d.get("tarih") or "")
    renkli_model = {
        "obj_url": f"{tarama_taban}{quote(renkli_ad)}?t={r_ek}",
        "mtl_url": f"{tarama_taban}{quote(mtl_d.name)}" if mtl_d and mtl_d.exists() else None,
        "dosya_taban_url": tarama_taban,
        "yukari_vektor": (analiz_d.get("obb_cerceve") or {}).get("eksen_z") or [0.0, 1.0, 0.0],
        "utulenen_duzlemler": onarim_d.get("utulenen_duzlemler", []),
        "silinen_capak_ucgen": onarim_d.get("silinen_capak_ucgen", 0),
    }

    return {
        "hazir": True,
        "proje": ozet(pid),
        "profiller": TOLERANS_PROFILLERI,
        "tolerans": tolerans,
        "baski_sonuc": baski_yanit,
        "deneme_sonuc": deneme_yanit,
        "nominal_sonuc": nominal_yanit,
        "renkli_model": renkli_model,
        "olcu_ozeti": olcu_ozeti,
        "surumler": surumler_ozet,
        "baski_gunlugu": gunluk,
    }


@app.get("/api/projeler/{pid}/disa-aktar")
def disa_aktar_getir(pid: str) -> dict:
    try:
        return _disa_aktar_durumu(pid)
    except RuntimeError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/projeler/{pid}/disa-aktar/tolerans")
def disa_aktar_tolerans_uygula(pid: str, istek: ToleransIstegi) -> dict:
    p = proje_yolu(pid)
    cad_dir = p / "cad"
    tarama_dir = tarama_klasoru_gerekli(pid)
    tolerans = tolerans_kaydet(p, istek.model_dump())
    try:
        baski_meta = yuksek_detay_baski_stl_uret(p, tarama_dir, tolerans, kesim=None)
    except RuntimeError as e:
        raise HTTPException(status_code=422, detail=str(e))

    olcek = json_oku(tarama_dir / "olcek.json", {})
    kumpas_plani = json_oku(tarama_dir / "kumpas_plani.json", None)
    baski_meta["kaynak_imza"] = f"ag|{(kumpas_plani or {}).get('guncelleme', '')}|{olcek.get('guncellenme_zamani', '')}|{tolerans.get('guncelleme', '')}"
    json_yaz(cad_dir / "baski_meta.json", baski_meta)

    eski_deneme = json_oku(cad_dir / "deneme_meta.json", None)
    if eski_deneme and eski_deneme.get("kesim"):
        try:
            yeni_deneme = yuksek_detay_baski_stl_uret(p, tarama_dir, tolerans, kesim=eski_deneme["kesim"])
            yeni_deneme["kesim"] = eski_deneme["kesim"]
            json_yaz(cad_dir / "deneme_meta.json", yeni_deneme)
        except RuntimeError:
            (cad_dir / "deneme_meta.json").unlink(missing_ok=True)
            (cad_dir / "deneme_parcasi.stl").unlink(missing_ok=True)

    depo.dokun(pid)
    return _disa_aktar_durumu(pid)


@app.post("/api/projeler/{pid}/disa-aktar/deneme-kes")
def disa_aktar_deneme_parcasi_kes(pid: str, istek: DenemeKesimIstegi) -> dict:
    p = proje_yolu(pid)
    cad_dir = p / "cad"
    tarama_dir = tarama_klasoru_gerekli(pid)
    nokta_dogrula(istek.min_x, istek.max_x, istek.min_y, istek.max_y, istek.min_z, istek.max_z)
    tolerans = tolerans_oku(p)
    kesim = istek.model_dump()
    try:
        deneme_meta = yuksek_detay_baski_stl_uret(p, tarama_dir, tolerans, kesim=kesim)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    deneme_meta["kesim"] = kesim
    json_yaz(cad_dir / "deneme_meta.json", deneme_meta)
    depo.dokun(pid)
    return _disa_aktar_durumu(pid)


@app.delete("/api/projeler/{pid}/disa-aktar/deneme-kes")
def disa_aktar_deneme_parcasi_temizle(pid: str) -> dict:
    p = proje_yolu(pid)
    cad_dir = p / "cad"
    for ad in ("deneme_meta.json", "deneme_parcasi.stl", "deneme_parcasi.step"):
        (cad_dir / ad).unlink(missing_ok=True)
    depo.dokun(pid)
    return _disa_aktar_durumu(pid)


@app.post("/api/projeler/{pid}/surumler")
def surum_kaydet(pid: str, istek: SurumKaydetIstegi) -> dict:
    p = proje_yolu(pid)
    tarama_dir = tarama_klasoru_gerekli(pid)
    kumpas_plani = json_oku(tarama_dir / "kumpas_plani.json", None)
    olcek = json_oku(tarama_dir / "olcek.json", None)
    if not olcek:
        raise HTTPException(status_code=404, detail="Kaydedilecek ölçek/kalibrasyon verisi yok.")
    surumler = _surumleri_oku(p)
    surumler.append(
        {
            "id": f"s-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2)}",
            "etiket": istek.etiket.strip()[:80],
            "notlar": istek.notlar.strip()[:300],
            "tarih": simdi_iso(),
            "olcek": olcek,
            "kumpas_plani": kumpas_plani,
            "tolerans": tolerans_oku(p),
        }
    )
    (p / "cad").mkdir(parents=True, exist_ok=True)
    json_yaz(p / "cad" / "surumler.json", surumler[-30:])
    depo.dokun(pid)
    return _disa_aktar_durumu(pid)


@app.post("/api/projeler/{pid}/surumler/{sid}/yukle")
def surum_geri_yukle(pid: str, sid: str) -> dict:
    p = proje_yolu(pid)
    tarama_dir = tarama_klasoru_gerekli(pid)
    surumler = _surumleri_oku(p)
    hedef = next((s for s in surumler if s.get("id") == sid), None)
    if not hedef:
        raise HTTPException(status_code=404, detail="Sürüm bulunamadı.")
    if hedef.get("olcek"):
        json_yaz(tarama_dir / "olcek.json", hedef["olcek"])
    if hedef.get("kumpas_plani"):
        kalibre_edilmis_ag_uret(tarama_dir, dict(hedef["kumpas_plani"]))
    if hedef.get("tolerans"):
        tolerans_kaydet(p, hedef["tolerans"])
    _baski_onbellek_temizle(p)
    depo.dokun(pid)
    return _disa_aktar_durumu(pid)


@app.delete("/api/projeler/{pid}/surumler/{sid}")
def surum_sil(pid: str, sid: str) -> dict:
    p = proje_yolu(pid)
    surumler = [s for s in _surumleri_oku(p) if s.get("id") != sid]
    json_yaz(p / "cad" / "surumler.json", surumler)
    depo.dokun(pid)
    return _disa_aktar_durumu(pid)


@app.post("/api/projeler/{pid}/baski-gunlugu")
def baski_gunlugu_ekle(
    pid: str,
    malzeme: str = Form(default="Qidi Q2 — ASA"),
    sonuc: str = Form(default="tam_oturdu"),
    ayarlar: str = Form(default=""),
    notlar: str = Form(default=""),
    foto: Optional[UploadFile] = File(default=None),
) -> dict:
    p = proje_yolu(pid)
    if sonuc not in BASKI_SONUC_ETIKETLERI:
        raise HTTPException(status_code=400, detail="Geçersiz baskı sonucu durumu.")
    tolerans = tolerans_oku(p)
    foto_adi: Optional[str] = None
    if foto and foto.filename:
        uzanti = Path(foto.filename).suffix.lower()
        if uzanti not in {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}:
            raise HTTPException(status_code=400, detail="Desteklenmeyen fotoğraf türü.")
        bf_dir = p / "baski_fotolar"
        bf_dir.mkdir(parents=True, exist_ok=True)
        kayit_id = secrets.token_hex(4)
        ham_yol = bf_dir / f"ham_{kayit_id}{uzanti}"
        with ham_yol.open("wb") as f:
            shutil.copyfileobj(foto.file, f, length=1024 * 1024)
        if uzanti in {".heic", ".heif"}:
            jpg_yol = bf_dir / f"baski_{kayit_id}.jpg"
            if kucuk_resim_uret(ham_yol, jpg_yol, boyut=1200):
                ham_yol.unlink(missing_ok=True)
                foto_adi = jpg_yol.name
            else:
                foto_adi = ham_yol.name
        else:
            hedef_yol = bf_dir / f"baski_{kayit_id}{uzanti}"
            ham_yol.replace(hedef_yol)
            foto_adi = hedef_yol.name

    liste = json_oku(p / "baski_gunlugu.json", [])
    if not isinstance(liste, list):
        liste = []
    liste.append(
        {
            "id": f"bg-{secrets.token_hex(4)}",
            "tarih": simdi_iso(),
            "malzeme": (malzeme or "Qidi Q2 — ASA").strip()[:80],
            "ayarlar": (ayarlar or "").strip()[:160],
            "tolerans_ozeti": (
                f"XY %{tolerans['cekme_xy_yuzde']:+.2f}, Z %{tolerans['cekme_z_yuzde']:+.2f}, "
                f"Delik {tolerans['delik_payi_mm']:+.2f} mm, Pim {tolerans['pim_payi_mm']:+.2f} mm"
            ),
            "sonuc": sonuc,
            "sonuc_metni": BASKI_SONUC_ETIKETLERI[sonuc],
            "notlar": (notlar or "").strip()[:500],
            "foto_adi": foto_adi,
        }
    )
    json_yaz(p / "baski_gunlugu.json", liste)
    depo.dokun(pid)
    return _disa_aktar_durumu(pid)


@app.delete("/api/projeler/{pid}/baski-gunlugu/{gid}")
def baski_gunlugu_sil(pid: str, gid: str) -> dict:
    p = proje_yolu(pid)
    liste = json_oku(p / "baski_gunlugu.json", [])
    if isinstance(liste, list):
        kalan = []
        for k in liste:
            if k.get("id") == gid:
                if k.get("foto_adi"):
                    (p / "baski_fotolar" / k["foto_adi"]).unlink(missing_ok=True)
            else:
                kalan.append(k)
        json_yaz(p / "baski_gunlugu.json", kalan)
    depo.dokun(pid)
    return _disa_aktar_durumu(pid)


@app.get("/api/projeler/{pid}/baski-foto/{ad}")
def baski_fotosu_sun(pid: str, ad: str) -> FileResponse:
    p = proje_yolu(pid)
    try:
        ad = guvenli_dosya_adi(ad)
    except ValueError:
        raise HTTPException(status_code=400, detail="Geçersiz dosya adı.")
    hedef = (p / "baski_fotolar" / ad).resolve()
    if hedef.parent != (p / "baski_fotolar").resolve() or not hedef.is_file():
        raise HTTPException(status_code=404, detail="Baskı fotoğrafı bulunamadı.")
    return FileResponse(hedef)


@app.get("/api/projeler/{pid}/disa-aktar/indir/{tur}")
def disa_aktar_dosya_indir(pid: str, tur: str) -> FileResponse:
    p = proje_yolu(pid)
    cad_dir = p / "cad"
    tarama_dir = depo.tarama_klasoru(pid)
    kok_ad = dosya_adi_temizle(depo.meta(pid).get("ad") or pid)
    if tur == "kalibre-obj":
        plan = json_oku(tarama_dir / "kumpas_plani.json", None) or {}
        kal_ad = plan.get("kalibre_obj")
        hedef_obj = (tarama_dir / kal_ad) if kal_ad and (tarama_dir / kal_ad).is_file() else None
        if hedef_obj is None:
            onarim_m = yuzey_onar_ve_tirasla(tarama_dir)
            on_ad = onarim_m.get("onarilmis_obj")
            if on_ad and (tarama_dir / on_ad).is_file():
                hedef_obj = tarama_dir / on_ad
            else:
                analiz = taramayi_analiz_et_ve_temizle(tarama_dir)
                hedef_obj = tarama_dir / analiz["temiz_obj"]
        return FileResponse(hedef_obj, filename=f"{kok_ad}_dokulu_kalibre.obj", media_type="application/octet-stream")

    harita = {
        "baski-stl": ("baski_hazir.stl", f"{kok_ad}_baski_hazir.stl"),
        "deneme-stl": ("deneme_parcasi.stl", f"{kok_ad}_deneme_parcasi.stl"),
        "ham-stl": ("taslak.stl", f"{kok_ad}_tam_olcu_kalibre.stl"),
    }
    if tur not in harita:
        raise HTTPException(status_code=400, detail="Bilinmeyen dışa aktarma türü.")
    kaynak_ad, indirme_adi = harita[tur]
    if tur in ("baski-stl", "ham-stl") and not (cad_dir / kaynak_ad).is_file():
        _disa_aktar_durumu(pid)
    hedef = cad_dir / kaynak_ad
    if not hedef.is_file():
        raise HTTPException(status_code=404, detail=f"İstenen dosya henüz üretilmemiş: {kaynak_ad}")
    return FileResponse(hedef, filename=indirme_adi, media_type="application/octet-stream")


@app.get("/api/projeler/{pid}/disa-aktar/zip")
def disa_aktar_proje_zip(pid: str) -> Response:
    p = proje_yolu(pid)
    if not (p / "cad" / "baski_hazir.stl").is_file():
        try:
            _disa_aktar_durumu(pid)
        except Exception:
            pass
    veri, zip_adi = proje_zip_olustur(p)
    return Response(
        content=veri,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_adi}"'},
    )
