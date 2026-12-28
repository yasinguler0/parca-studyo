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

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.ai_servis import (
    ai_durum,
    gemini_ile_analiz_et,
    gemini_katman_revize,
    taslak_katmanlara_gecir,
)
from backend.goruntu_uret import stl_cok_acili_ozet_uret
from backend.cad_motor import (
    cad_tarama_farki_hesapla,
    katmanlari_birlestir_kod,
    katmanli_cad_uret,
)
from backend.geometri import (
    kaynak_obj_bul,
    kareli_kagit_olcegi_bul,
    taramayi_analiz_et_ve_temizle,
)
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

KOK_DIZIN = Path(__file__).resolve().parent.parent
ARAYUZ_DIZIN = KOK_DIZIN / "frontend"
VERI_DIZIN = KOK_DIZIN / "data"
PROJE_DIZIN = VERI_DIZIN / "projeler"
ESKI_ORNEK = VERI_DIZIN / "aktif_tarama"
TARAYICI = KOK_DIZIN / "scanner" / ".build" / "release" / "parca-tarama"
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
    taban = f"/api/projeler/{pid}/tarama-dosya/"
    return {
        "proje_id": pid,
        "obj_dosyasi": kaynak.name,
        "dosya_taban_url": taban,
        "ham_obj_url": taban + quote(kaynak.name),
        "temiz_obj_url": taban + quote(analiz["temiz_obj"]),
        "mtl_url": taban + quote(mtl.name) if mtl and mtl.exists() else None,
        "zemin_temizlendi": analiz["zemin_temizlendi"],
        "ham_kose_sayisi": analiz["ham_kose_sayisi"],
        "ham_ucgen_sayisi": analiz["ham_ucgen_sayisi"],
        "temiz_kose_sayisi": analiz["temiz_kose_sayisi"],
        "temiz_ucgen_sayisi": analiz["temiz_ucgen_sayisi"],
        "parca_ham_boyut": analiz["parca_ham_boyut"],
        "onerilen_ab": analiz["onerilen_ab"],
        "olcek": olcek,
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


@app.delete("/api/projeler/{pid}/olcek")
def olcek_sifirla(pid: str) -> dict:
    klasor = tarama_klasoru_gerekli(pid)
    (klasor / "olcek.json").unlink(missing_ok=True)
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
    # Henüz ölçek yoksa ve kareli kâğıt varsa sessizce 5 mm ön ölçek dene
    if not olcek:
        try:
            bulgu = kareli_kagit_olcegi_bul(tarama_dir, kare_mm=5.0)
            analiz = taramayi_analiz_et_ve_temizle(tarama_dir)
            onerilen = analiz["onerilen_ab"]
            katsayi = bulgu["olcek_katsayisi"]
            olcek = {
                "nokta_a": onerilen["nokta_a"],
                "nokta_b": onerilen["nokta_b"],
                "ham_mesafe": onerilen["ham_mesafe"],
                "gercek_mesafe_mm": round(onerilen["ham_mesafe"] * katsayi, 2),
                "olcek_katsayisi": katsayi,
                "aciklama": "Kareli altlık (5 mm kare) otomatik ön tahmini",
                "durum": "tahmin",
                "kaynak": "kareli_kagit",
                "guncellenme_zamani": simdi_iso(),
            }
            json_yaz(tarama_dir / "olcek.json", olcek)
        except Exception:
            olcek = None
    katsayi = olcek.get("olcek_katsayisi") if olcek else None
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
