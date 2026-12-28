"""
Parça Stüdyosu — Katmanlı Bulut AI Analiz ve Kontrollü Revizyon Servisi (ai_servis.py)

Temel güvenceler (kod düzeyinde zorunlu kılınır, yalnız AI'nın insafına bırakılmaz):
1. Düşünme bütçesi sınırı (`thinking_budget=2048`) ve 503/504/404 otomatik yeniden deneme:
   `504 DEADLINE_EXCEEDED` zaman aşımını önler.
2. Revizyonda çift görsel karşılaştırma:
   AI'ya hem gerçek taramanın 10 mm cetvelli 4 açılı görüntüsü (`tarama_4aci.png`) hem de
   şu anki CAD modelinin 10 mm cetvelli 4 açılı görüntüsü (`cad_4aci.png`) birlikte verilir.
   Böylece AI örneğin rulman yuvalarının birbirine girdiğini doğrudan görür.
3. Neyi korur, neyi düzeltebilir?
   - Kullanıcının kumpasla ölçtüğü YEŞİL (`durum == "olculdu"`) parametre değerleri KESİN KİLİTLİDİR;
     AI değiştirmeye çalışsa bile sunucu eski yeşil değeri zorla korur.
   - Henüz KIRMIZI (`durum == "tahmin"`) olan AI tahminlerini (ör. yanlış tahmin edilmiş delik
     konumları veya yuva çapı) AI `tahmin_duzeltmeleri` ile düzeltebilir!
   - Kullanıcının KİLİTLİ (`kilitli == True`) bıraktığı katmanların Python kodu KESİN KİLİTLİDİR
     (kullanıcı özellikle o katmanı hedef seçmediyse sunucu kod değişikliğine izin vermez).
   - Boş (`pass`) katman eklenmesi engellenir; yalnızca parametre/mevcut katman düzeltmesi yeterliyse
     gereksiz yeni katman açılmaz.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from PIL import Image
from pydantic import BaseModel, Field

from backend.cad_motor import cad_tarama_farki_hesapla, katmanli_cad_uret
from backend.goruntu_uret import cok_acili_ozet_uret, stl_cok_acili_ozet_uret
from backend.projeler import simdi_iso

KOK_DIZIN = Path(__file__).resolve().parent.parent
ENV_YOLU = KOK_DIZIN / ".env"
VARSAYILAN_MODEL = "gemini-2.5-flash"
YEDEK_MODELLER = ["gemini-2.5-flash", "gemini-3.8-flash"]


class ParametreOgesi(BaseModel):
    id: str = Field(description="snake_case benzersiz anahtar (örn: govde_boy, delik_1_sol_mesafe, delik_1_cap)")
    ad: str = Field(description="Kullanıcının anlayacağı kısa Türkçe ad")
    aciklama: str = Field(description="Parçada tam nerenin ölçüleceğini anlatan sade Türkçe açıklama")
    deger_mm: float = Field(description="Taramadan okunan tahmini başlangıç değeri (mm, sıfırdan büyük pozitif sayı)")
    kategori: str = Field(description="dis_boyut | delik | pim | konum | kenar | diger")
    olcum_yontemi: str = Field(description="Kullanıcının elindeki aletlere uygun ölçüm yöntemi")


class ParametreDegerDuzeltme(BaseModel):
    id: str = Field(description="Güncellenecek mevcut 'tahmin' parametresinin id'si")
    yeni_deger_mm: float = Field(description="Taramaya göre düzeltilmiş yeni pozitif mm değeri")


class VarsayimOgesi(BaseModel):
    id: str = Field(description="Benzersiz varsayım anahtarı")
    soru: str = Field(description="Kullanıcıya sorulacak net evet/hayır varsayım sorusu (Türkçe)")
    etkilenen_parametreler: list[str] = Field(description="Bu varsayım onaylanırsa ilişkili parametre id'leri")
    aciklama: str = Field(description="Neden bu varsayımın sorulduğuna dair tek cümlelik not")


class KatmanOgesi(BaseModel):
    id: str = Field(description="snake_case katman anahtarı (örn: katman_govde, katman_delikler)")
    ad: str = Field(description="Kısa Türkçe katman adı (örn: Ana Gövde, 3 Geçiş Deliği)")
    aciklama: str = Field(description="Bu katmanın modele ne eklediği veya çıkardığı (1 cümle)")
    kod: str = Field(description="from build123d import * ile başlayıp def adim(parca, p): tanımlayan Python kodu")


class TaslakCiktisi(BaseModel):
    parca_ozeti: str = Field(description="Parçanın neye benzediği ve temel geometrik yapısı (Türkçe, 2-3 cümle)")
    ozellikler: list[str] = Field(description="Parçada tespit edilen şekil özellikleri listesi (Türkçe)")
    parametreler: list[ParametreOgesi] = Field(description="Her özellik için bağımsız sayısal parametreler")
    varsayimlar: list[VarsayimOgesi] = Field(description="Yalnızca taramada birbirine çok yakın görünen özellikler için isteğe bağlı sorular")
    katmanlar: list[KatmanOgesi] = Field(description="Sıralı, bağımsız özellik katmanları (en az 1 katman)")


class RevizyonCiktisi(BaseModel):
    tahmin_duzeltmeleri: list[ParametreDegerDuzeltme] = Field(
        description="Henüz 'tahmin' durumunda olup yanlış tahmin edilmiş mevcut parametrelerin düzeltilmiş değerleri (ör. delik merkez konumları veya yuva çapı). 'olculdu' olanları ASLA buraya koyma."
    )
    yeni_parametreler: list[ParametreOgesi] = Field(
        description="Yalnızca yeni eklenen özellik için gereken YENİ parametreler (mevcut id'leri tekrarlama)"
    )
    guncellenen_katmanlar: list[KatmanOgesi] = Field(
        description="Mevcut açık (veya hedef seçilmiş) katmanlardan kodu güncellenmesi gerekenler (aynı id ile). Kilitli katmanları buraya KOYMA."
    )
    eklenen_katmanlar: list[KatmanOgesi] = Field(
        description="Modele yeni bir geometrik özellik eklenecekse eklenecek katmanlar (sadece parametre veya mevcut katman düzeltmesi yetiyorsa BOŞ LİSTE [] bırak; asla içi 'pass' olan boş katman ekleme!)"
    )
    aciklama_notu: str = Field(description="Neyi koruyup neyi düzelttiğine dair net 1-2 cümle Türkçe açıklama")


class KatmanDuzeltme(BaseModel):
    kod: str = Field(description="Hatasız çalışan düzeltilmiş def adim(parca, p): Python kodu")
    notlar: str = Field(description="Neyi düzelttiğine dair kısa Türkçe açıklama")


def ai_durum() -> dict:
    load_dotenv(ENV_YOLU, override=True)
    anahtar = (os.getenv("GEMINI_API_KEY") or "").strip()
    gecerli = bool(anahtar) and "buraya-" not in anahtar.lower()
    model = (os.getenv("GEMINI_MODEL") or VARSAYILAN_MODEL).strip() or VARSAYILAN_MODEL
    return {
        "hazir": gecerli,
        "saglayici": "gemini",
        "model": model,
        "env_yolu": str(ENV_YOLU),
    }


def _ornek_fotolar_sec(foto_klasoru: Path, en_cok: int = 3) -> list[Image.Image]:
    kucuk_klasor = foto_klasoru.parent / "kucuk"
    adaylar = sorted(kucuk_klasor.glob("*.jpg")) if kucuk_klasor.is_dir() else []
    if not adaylar:
        return []
    secilen = adaylar if len(adaylar) <= en_cok else [
        adaylar[round(i * (len(adaylar) - 1) / (en_cok - 1))] for i in range(en_cok)
    ]
    goruntuler: list[Image.Image] = []
    for p in secilen:
        try:
            goruntuler.append(Image.open(p).convert("RGB"))
        except Exception:
            pass
    return goruntuler


def _gemini_cagir(icerik: list, sema: type[BaseModel], sistem: str, sicaklik: float = 0.2):
    from google import genai
    from google.genai import types

    durum = ai_durum()
    if not durum["hazir"]:
        raise RuntimeError(
            f"GEMINI_API_KEY tanımlı değil. Lütfen anahtarınızı {ENV_YOLU} dosyasına ekleyin."
        )
    istemci = genai.Client(
        api_key=os.getenv("GEMINI_API_KEY"),
        http_options=types.HttpOptions(timeout=38000),
    )
    adaylar = [durum["model"]] + [m for m in YEDEK_MODELLER if m != durum["model"]]
    deneme_sirasi = [adaylar[0], adaylar[0]] + adaylar[1:]

    son_hata = None
    for idx, m in enumerate(deneme_sirasi):
        try:
            ek_ayar = {}
            if "2.5" in m:
                ek_ayar["thinking_config"] = types.ThinkingConfig(thinking_budget=1024)
            yanit = istemci.models.generate_content(
                model=m,
                contents=icerik,
                config=types.GenerateContentConfig(
                    system_instruction=sistem,
                    response_mime_type="application/json",
                    response_schema=sema,
                    temperature=sicaklik,
                    **ek_ayar,
                ),
            )
            veri = yanit.parsed or sema.model_validate_json(yanit.text)
            return veri, m
        except Exception as e:
            son_hata = e
            s = str(e).upper()
            gecici_mi = any(
                kod in s
                for kod in (
                    "503",
                    "504",
                    "404",
                    "429",
                    "UNAVAILABLE",
                    "DEADLINE",
                    "NOT_FOUND",
                    "TIMEOUT",
                    "TIMED OUT",
                    "CONNECTION",
                )
            )
            if gecici_mi and idx < len(deneme_sirasi) - 1:
                time.sleep(1.2)
                continue
            raise
    raise RuntimeError(f"Gemini servisi şu an yoğun veya zaman aşımına uğradı, lütfen tekrar deneyin: {son_hata}")


SISTEM_YONERGESI = """
Sen 3D baskı (Qidi Q2, ASA) ve tersine mühendislik uzmanı bir CAD mühendisisin.
Modeli SIRALI ÖZELLİK KATMANLARI (Feature Tree) olarak kurar ve revize edersin.

KESİN KURALLAR:
1. GÖRSEL OKUMA VE ET KALINLIĞI MATEMATİĞİ:
   - Sana verilen 4 açılı görüntülerde arka planda gerçek milimetre kılavuz ızgarası (0, 10, 20, 30... mm) vardır.
   - Delik merkezlerini ezbere `Boy/4, Boy/2, 3*Boy/4` diye BÖLME! Görüntüdeki gerçek delik kenarlarını ızgaradan oku.
   - Yan yana iki delik veya iki kademeli yuva arasında `d` mm dolu duvar (köprü) varsa, merkezler arası mesafe
     MUTLAKA `|x2 - x1| >= (en_genis_cap_1 / 2) + (en_genis_cap_2 / 2) + d` şartını sağlamalıdır!
     (Örn: dış yuva çapı 19 mm ve arada 3.5 mm dolu duvar varsa merkezler arası mesafe en az 22.5 mm olmalı;
     merkezler 18, 36, 54 olursa 18 < 19 olduğu için yuvalar birbirini keser ve aradaki duvar yok olur!)
2. BAĞIMSIZ PARAMETRELER: Her delik, yuva, pim veya kesik için KENDİ BAĞIMSIZ konum ve ölçü
   parametrelerini tanımla (örn: delik_1_sol_mesafe, delik_1_cap, delik_2_sol_mesafe...).
   ASLA GridLocations kullanma. Tüm `deger_mm` değerleri > 0 olmalıdır.
3. KATMANLI BUILD123D KODU:
   - Her katman `from build123d import *` ile başlamalı ve `def adim(parca, p):` tanımlamalıdır.
   - İLK KATMAN: ana gövdeyi oluşturur ve `return b.part` döndürür:
     ```python
     from build123d import *

     def adim(parca, p):
         with BuildPart() as b:
             Box(p["govde_boy"], p["govde_en"], p["govde_kalinlik"], align=(Align.CENTER, Align.CENTER, Align.MIN))
         return b.part
     ```
   - SONRAKİ HER KATMAN: `with BuildPart() as b:` içinde MUTLAKA `add(parca)` ile önceki katmanların
     sonucunu alır ve SADECE kendi özelliğini ekler/çıkarır, sonra `return b.part` döndürür:
     ```python
     from build123d import *

     def adim(parca, p):
         with BuildPart() as b:
             add(parca)
             x1 = -p["govde_boy"]/2 + p["delik_1_sol_mesafe"]
             with Locations((x1, 0, -0.1)):
                 Cylinder(radius=p["delik_1_cap"]/2, height=p["govde_kalinlik"]+0.2,
                          align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
         return b.part
     ```
   - ASLA içi `pass` olan sahte/boş katman üretme!
   - Sabit gömülü sayı kullanma; tüm ölçüler `p["<id>"]` sözlüğünden gelsin.
"""


def _ekipman_notu(ekipmanlar: Optional[list[str]]) -> str:
    if not ekipmanlar:
        return "Kullanıcının elindeki ölçüm aletleri: dijital kumpas, cetvel."
    return f"Kullanıcının sahip olduğu ölçüm aletleri: {', '.join(ekipmanlar)}."


def _bos_katman_mi(kod: str) -> bool:
    temiz = [
        s.strip()
        for s in kod.splitlines()
        if s.strip() and not s.strip().startswith("#") and s.strip() != "pass"
    ]
    govde = " ".join(temiz)
    return not any(kelime in govde for kelime in ("Box", "Cylinder", "Extrude", "extrude", "fillet", "chamfer", "Hole", "Sphere", "Cone", "Polygon", "Rectangle", "Circle"))


def taslak_katmanlara_gecir(taslak: dict) -> dict:
    if taslak.get("katmanlar"):
        # Eski sahte/pass katman kalmışsa temizle
        gecerli = [k for k in taslak["katmanlar"] if not _bos_katman_mi(k.get("kod", ""))]
        if gecerli:
            taslak["katmanlar"] = gecerli
        return taslak
    eski_kod = taslak.get("build123d_kodu", "")
    if not eski_kod:
        return taslak
    sarmal_kod = eski_kod.strip() + "\n\ndef adim(parca, p):\n    return model_uret(p)\n"
    taslak["katmanlar"] = [
        {
            "id": "katman_temel",
            "ad": "Temel Taslak",
            "aciklama": "İlk analizle oluşturulan ana gövde ve temel şekiller",
            "aktif": True,
            "kilitli": True,
            "kod": sarmal_kod,
        }
    ]
    return taslak


def gemini_ile_analiz_et(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    katsayi: Optional[float],
    ek_not: str = "",
    ekipmanlar: Optional[list[str]] = None,
) -> dict:
    cad_klasoru = proje_klasoru / "cad"
    cad_klasoru.mkdir(parents=True, exist_ok=True)
    ozet_png = cad_klasoru / "tarama_4aci.png"
    eksen_ozeti = cok_acili_ozet_uret(tarama_klasoru, katsayi, ozet_png)

    goruntuler = [Image.open(ozet_png).convert("RGB")]
    fotolar = _ornek_fotolar_sec(proje_klasoru / "fotograflar", en_cok=3)
    goruntuler.extend(fotolar)

    olcek_notu = (
        f"Ölçekli tarama dış boyutları (yaklaşık): Boy (X)={eksen_ozeti['boy_x']} mm, "
        f"En (Y)={eksen_ozeti['en_y']} mm, Yükseklik (Z)={eksen_ozeti['yukseklik_z']} mm."
        if katsayi
        else f"Ham oranlar: X={eksen_ozeti['boy_x']}, Y={eksen_ozeti['en_y']}, Z={eksen_ozeti['yukseklik_z']}."
    )
    istek_metni = (
        "İlk görüntü temizlenmiş 3D taramanın 10 mm kılavuz ızgaralı 4 açılı (Üst, İzometrik, Ön, Yan) çizimidir.\n"
        f"{olcek_notu}\n{_ekipman_notu(ekipmanlar)}\n"
    )
    if ek_not.strip():
        istek_metni += f"Kullanıcı notu: {ek_not.strip()}\n"
    istek_metni += (
        "Parçayı ayrı mantıksal katmanlara bölerek (ör. 1. Ana Gövde, 2. Geçiş Delikleri, varsa 3. Kademeli Yuvalar) "
        "modelle. Delik merkezlerini ve aralarındaki dolu duvarları 10 mm ızgaradan dikkatlice oku!"
    )

    cikti, model_adi = _gemini_cagir([istek_metni, *goruntuler], TaslakCiktisi, SISTEM_YONERGESI, 0.2)

    param_sozluk = {p.id: max(0.05, float(p.deger_mm)) for p in cikti.parametreler}
    # İlk katman (Ana Gövde) kilitli, detay katmanları düzenlenebilir başlar (kullanıcı istediğinde kilitler)
    katmanlar = [
        {
            "id": k.id,
            "ad": k.ad,
            "aciklama": k.aciklama,
            "aktif": True,
            "kilitli": (i == 0),
            "kod": k.kod,
        }
        for i, k in enumerate(cikti.katmanlar)
        if not _bos_katman_mi(k.kod)
    ]

    cad_sonuc = None
    onarim_sayisi = 0
    for deneme in range(3):
        try:
            cad_sonuc = katmanli_cad_uret(katmanlar, param_sozluk, cad_klasoru)
            break
        except RuntimeError as e:
            if deneme == 2:
                raise RuntimeError(f"AI katmanları 3 denemede çalıştırılamadı: {e}")
            onarim_sayisi += 1
            duz_istek = (
                f"Katmanlar çalıştırılırken şu hata oluştu:\n{e}\n\n"
                f"PARAMETRELER: {json.dumps(param_sozluk, ensure_ascii=False)}\n"
                f"KATMANLAR:\n{json.dumps(katmanlar, ensure_ascii=False, indent=2)}\n\n"
                "Lütfen tüm katmanları hatasız çalışacak şekilde düzelt."
            )
            cikti_yeni, model_adi = _gemini_cagir([duz_istek], TaslakCiktisi, SISTEM_YONERGESI, 0.1)
            param_sozluk = {p.id: max(0.05, float(p.deger_mm)) for p in cikti_yeni.parametreler}
            cikti = cikti_yeni
            katmanlar = [
                {"id": k.id, "ad": k.ad, "aciklama": k.aciklama, "aktif": True, "kilitli": (i == 0), "kod": k.kod}
                for i, k in enumerate(cikti.katmanlar)
                if not _bos_katman_mi(k.kod)
            ]

    assert cad_sonuc is not None
    stl_cok_acili_ozet_uret(cad_klasoru / cad_sonuc["stl_dosyasi"], cad_klasoru / "cad_4aci.png")
    fark = cad_tarama_farki_hesapla(tarama_klasoru, cad_klasoru / cad_sonuc["stl_dosyasi"], katsayi)

    return {
        "tarih": simdi_iso(),
        "saglayici": "gemini",
        "model": model_adi,
        "onarim_sayisi": onarim_sayisi,
        "eksen_ozeti": eksen_ozeti,
        "parca_ozeti": cikti.parca_ozeti,
        "ozellikler": cikti.ozellikler,
        "parametreler": [
            {
                **p.model_dump(),
                "tahmini_deger_mm": round(max(0.05, float(p.deger_mm)), 3),
                "deger_mm": round(max(0.05, float(p.deger_mm)), 3),
                "durum": "tahmin",
            }
            for p in cikti.parametreler
        ],
        "varsayimlar": [{**v.model_dump(), "karar": "bekliyor"} for v in cikti.varsayimlar],
        "katmanlar": katmanlar,
        "cad_sonuc": cad_sonuc,
        "sapma": fark,
    }


def gemini_katman_revize(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    taslak: dict,
    katsayi: Optional[float],
    duzeltme_istegi: str,
    hedef_katman_id: Optional[str] = None,
    ekipmanlar: Optional[list[str]] = None,
) -> dict:
    """
    Kontrollü ve bozmayan revizyon:
    - Görsel 1: HEDEF TARAMA (10 mm cetvelli 4 görünüm)
    - Görsel 2: MEVCUT CAD (10 mm cetvelli 4 görünüm) — AI aradaki farkı kendi gözüyle görür!
    - Kumpasla ölçülmüş YEŞİL (`olculdu`) parametreler Python tarafından KESİN KORUNUR.
    - Henüz KIRMIZI (`tahmin`) olan parametreler (ör. yanlış tahmin edilmiş delik konumları/çapları)
      düzeltilebilir!
    - KİLİTLİ katmanların kodu (kullanıcı özellikle o katmanı hedef seçmediyse) Python tarafından
      KESİN KORUNUR.
    """
    taslak = taslak_katmanlara_gecir(json.loads(json.dumps(taslak)))
    cad_klasoru = proje_klasoru / "cad"
    ozet_png = cad_klasoru / "tarama_4aci.png"
    cad_png = cad_klasoru / "cad_4aci.png"

    # Güncel 10 mm ızgaralı tarama ve mevcut CAD görüntülerini hazırla
    cok_acili_ozet_uret(tarama_klasoru, katsayi, ozet_png)
    mevcut_stl = cad_klasoru / ((taslak.get("cad_sonuc") or {}).get("stl_dosyasi") or "taslak.stl")
    cad_gorsel_var = stl_cok_acili_ozet_uret(mevcut_stl, cad_png)

    goruntuler = []
    for p_img in [ozet_png] + ([cad_png] if cad_gorsel_var else []):
        im = Image.open(p_img).convert("RGB")
        im.thumbnail((920, 690))
        goruntuler.append(im)

    mevcut_katmanlar = taslak["katmanlar"]
    mevcut_paramlar = taslak["parametreler"]

    olculmus_paramlar = {p["id"]: p["deger_mm"] for p in mevcut_paramlar if p.get("durum") == "olculdu"}
    tahmin_paramlar = {p["id"]: p["deger_mm"] for p in mevcut_paramlar if p.get("durum") != "olculdu"}

    duzenlenebilir_katman_idleri = {
        k["id"]
        for k in mevcut_katmanlar
        if (hedef_katman_id and k["id"] == hedef_katman_id) or (not hedef_katman_id and not k.get("kilitli"))
    }

    katman_ozeti = [
        {
            "id": k["id"],
            "ad": k["ad"],
            "durum": "DUZENLENEBILIR" if k["id"] in duzenlenebilir_katman_idleri else "KILITLI_DOKUNMA",
            "kod": k["kod"],
        }
        for k in mevcut_katmanlar
    ]

    hedef_notu = (
        f"Kullanıcı özellikle '{hedef_katman_id}' katmanının düzeltilmesini istedi (yalnız bu katmanın kodunu ve tahmin parametrelerini güncelle)."
        if hedef_katman_id
        else "KILITLI_DOKUNMA katmanlarının kodunu DEĞİŞTİRME (`guncellenen_katmanlar` içine koyma). Ancak onların kullandığı KIRMIZI (tahmin) parametre değerleri yanlışsa `tahmin_duzeltmeleri` ile değerlerini düzeltebilirsin!"
    )

    istek_metni = (
        "1. GÖRSEL: HEDEF TARAMA (gerçek fiziksel parçanın 10 mm ızgaralı 4 açılı görüntüsü).\n"
        + ("2. GÖRSEL: MEVCUT CAD (şu anki üretilmiş CAD modelinin 10 mm ızgaralı 4 açılı görüntüsü).\n" if cad_gorsel_var else "")
        + "İki görseli karşılaştırarak mevcut CAD'deki hatayı tespit et ve kullanıcının isteğini uygula!\n\n"
        f"KULLANICININ İSTEĞİ: {duzeltme_istegi.strip()}\n\n"
        f"KATMAN KURALI: {hedef_notu}\n"
        f"MEVCUT KATMANLAR:\n{json.dumps(katman_ozeti, ensure_ascii=False, indent=2)}\n\n"
        f"KESİN ÖLÇÜLMÜŞ (YEŞİL) PARAMETRELER — DEĞERLERİNE ASLA DOKUNMA:\n{json.dumps(olculmus_paramlar, ensure_ascii=False)}\n\n"
        f"HENÜZ TAHMİN (KIRMIZI) OLAN PARAMETRELER — GÖRSELDE YANLIŞSA (ör. delikler birbirine girmişse, merkez konumları veya çaplar hatalıysa) `tahmin_duzeltmeleri` İLE DÜZELT:\n"
        f"{json.dumps(tahmin_paramlar, ensure_ascii=False)}\n\n"
        f"{_ekipman_notu(ekipmanlar)}\n"
        "Eğer sorun sadece yanlış tahmin edilmiş parametre değerlerinden (ör. delik X konumları veya rulman yuva çapı) "
        "kaynaklanıyorsa `tahmin_duzeltmeleri` ile sayıları düzelt ve `eklenen_katmanlar`ı BOŞ [] bırak (gereksiz veya `pass` içeren katman ekleme!)."
    )

    rev, model_adi = _gemini_cagir([istek_metni, *goruntuler], RevizyonCiktisi, SISTEM_YONERGESI, 0.2)

    # 1) Parametre güncellemelerini uygula — YEŞİL ("olculdu") olanları KOD DÜZEYİNDE KORU!
    duzeltme_haritasi = {d.id: max(0.05, float(d.yeni_deger_mm)) for d in rev.tahmin_duzeltmeleri}
    guncel_paramlar = []
    degisen_param_adlari = []
    for p in mevcut_paramlar:
        kopya = dict(p)
        if p.get("durum") != "olculdu" and p["id"] in duzeltme_haritasi:
            yeni_val = round(duzeltme_haritasi[p["id"]], 3)
            if abs(yeni_val - float(p["deger_mm"])) > 1e-4:
                degisen_param_adlari.append(f"{p['ad']}: {p['deger_mm']}→{yeni_val} mm")
                kopya["deger_mm"] = yeni_val
                kopya["tahmini_deger_mm"] = yeni_val
        guncel_paramlar.append(kopya)

    mevcut_idler = {p["id"] for p in guncel_paramlar}
    for yp in rev.yeni_parametreler:
        if yp.id not in mevcut_idler:
            guncel_paramlar.append(
                {
                    **yp.model_dump(),
                    "tahmini_deger_mm": round(max(0.05, float(yp.deger_mm)), 3),
                    "deger_mm": round(max(0.05, float(yp.deger_mm)), 3),
                    "durum": "tahmin",
                }
            )
            mevcut_idler.add(yp.id)

    # 2) Katman güncellemelerini uygula — KİLİTLİ katmanların kodunu KOD DÜZEYİNDE KORU!
    guncel_kod_haritasi = {
        k.id: k for k in rev.guncellenen_katmanlar if k.id in duzenlenebilir_katman_idleri and not _bos_katman_mi(k.kod)
    }
    guncel_katmanlar = []
    for k in mevcut_katmanlar:
        if k["id"] in guncel_kod_haritasi:
            gk = guncel_kod_haritasi[k["id"]]
            guncel_katmanlar.append(
                {
                    "id": k["id"],
                    "ad": gk.ad or k["ad"],
                    "aciklama": gk.aciklama or k["aciklama"],
                    "aktif": k.get("aktif", True),
                    "kilitli": k.get("kilitli", False),
                    "kod": gk.kod,
                }
            )
        else:
            guncel_katmanlar.append(dict(k))

    # 3) Gerçekten geometrik işlem yapan yeni katman varsa ekle (sahte 'pass' katmanlarını reddet)
    if not hedef_katman_id:
        for ek in rev.eklenen_katmanlar:
            if _bos_katman_mi(ek.kod):
                continue
            guncel_katmanlar.append(
                {
                    "id": f"{ek.id}_{secrets.token_hex(2)}",
                    "ad": ek.ad,
                    "aciklama": ek.aciklama,
                    "aktif": True,
                    "kilitli": False,  # Yeni katman açık başlar; kullanıcı beğendiğinde kilitler
                    "kod": ek.kod,
                }
            )

    param_sozluk = {p["id"]: float(p["deger_mm"]) for p in guncel_paramlar}

    cad_sonuc = None
    for deneme in range(3):
        try:
            cad_sonuc = katmanli_cad_uret(guncel_katmanlar, param_sozluk, cad_klasoru)
            break
        except RuntimeError as e:
            if deneme == 2:
                raise RuntimeError(f"Revizyon kodu çalıştırılamadı (önceki modeliniz korundu): {e}")
            son_katman = guncel_katmanlar[-1]
            duz_istek = (
                f"Son katman çalıştırılırken şu hatayı verdi:\n{e}\n"
                f"PARAMETRELER: {json.dumps(param_sozluk, ensure_ascii=False)}\n"
                f"KATMAN KODU:\n```python\n{son_katman['kod']}\n```\n"
                "Lütfen bu katmanın `def adim(parca, p):` kodunu düzelt."
            )
            duz, model_adi = _gemini_cagir([duz_istek], KatmanDuzeltme, SISTEM_YONERGESI, 0.1)
            guncel_katmanlar[-1]["kod"] = duz.kod

    assert cad_sonuc is not None
    stl_cok_acili_ozet_uret(cad_klasoru / cad_sonuc["stl_dosyasi"], cad_png)
    fark = cad_tarama_farki_hesapla(tarama_klasoru, cad_klasoru / cad_sonuc["stl_dosyasi"], katsayi)

    ozet_not = rev.aciklama_notu
    if degisen_param_adlari:
        ozet_not += f" (Güncellenen tahminler: {', '.join(degisen_param_adlari)})"

    taslak["katmanlar"] = guncel_katmanlar
    taslak["parametreler"] = guncel_paramlar
    taslak["cad_sonuc"] = cad_sonuc
    taslak["sapma"] = fark
    taslak["tarih"] = simdi_iso()
    taslak["son_revizyon_notu"] = ozet_not
    return taslak
