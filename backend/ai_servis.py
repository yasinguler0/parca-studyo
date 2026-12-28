"""
Parça Stüdyosu — Bulut AI Analiz Servisi (ai_servis.py)

Değiştirilebilir sağlayıcı katmanı:
- Varsayılan sağlayıcı: Google Gemini API (`google-genai` resmî SDK'sı).
- API anahtarı yalnızca proje kökündeki `.env` dosyasından okunur (koda gömülmez).
- Fotoğraflar + milimetre ölçekli 4 açılı 3D tarama özetini gönderip:
    1) Parça özeti ve özellik listesi
    2) Her özellik için BAĞIMSIZ parametreler (tamamı başlangıçta "tahmin" durumunda)
    3) Yalnızca isteğe bağlı varsayım soruları
    4) Çalışabilir parametrik `build123d` kodu (`def model_uret(p: dict)`)
  üretir; `build123d` derleme hatası verirse en fazla 2 kez otomatik onarım ister.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from PIL import Image
from pydantic import BaseModel, Field

from backend.cad_motor import cad_model_uret
from backend.goruntu_uret import cok_acili_ozet_uret
from backend.projeler import simdi_iso

KOK_DIZIN = Path(__file__).resolve().parent.parent
ENV_YOLU = KOK_DIZIN / ".env"
VARSAYILAN_MODEL = "gemini-2.5-flash"
YEDEK_MODELLER = ["gemini-2.5-flash", "gemini-3.8-flash"]


class ParametreOgesi(BaseModel):
    id: str = Field(description="snake_case benzersiz anahtar (örn: govde_boy, delik_1_x, delik_1_cap)")
    ad: str = Field(description="Kullanıcının anlayacağı kısa Türkçe ad")
    aciklama: str = Field(description="Parçada tam nerenin ölçüleceğini anlatan sade Türkçe açıklama")
    deger_mm: float = Field(description="Taramadan okunan tahmini başlangıç değeri (mm, sıfırdan büyük pozitif sayı)")
    kategori: str = Field(description="dis_boyut | delik | pim | konum | kenar | diger")
    olcum_yontemi: str = Field(description="Örn: Dijital kumpas dış çenesiyle / iç çenesiyle / derinlik çubuğuyla")


class VarsayimOgesi(BaseModel):
    id: str = Field(description="Benzersiz varsayım anahtarı")
    soru: str = Field(description="Kullanıcıya sorulacak net evet/hayır varsayım sorusu (Türkçe)")
    etkilenen_parametreler: list[str] = Field(description="Bu varsayım onaylanırsa ilişkili parametre id'leri")
    aciklama: str = Field(description="Neden bu varsayımın sorulduğuna dair tek cümlelik not")


class TaslakCiktisi(BaseModel):
    parca_ozeti: str = Field(description="Parçanın neye benzediği ve temel geometrik yapısı (Türkçe, 2-3 cümle)")
    ozellikler: list[str] = Field(description="Parçada tespit edilen şekil özellikleri listesi (Türkçe)")
    parametreler: list[ParametreOgesi] = Field(description="Her özellik için bağımsız sayısal parametreler")
    varsayimlar: list[VarsayimOgesi] = Field(description="Yalnızca taramada birbirine çok yakın görünen özellikler için isteğe bağlı sorular")
    build123d_kodu: str = Field(description="from build123d import * ile başlayan, def model_uret(p: dict): tanımlayan tam Python kodu")


class KodDuzeltme(BaseModel):
    build123d_kodu: str = Field(description="Hatasız çalışan düzeltilmiş tam build123d Python kodu")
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


def _ornek_fotolar_sec(foto_klasoru: Path, en_cok: int = 5) -> list[Image.Image]:
    """Projede fotoğraf varsa eşit aralıklarla en çok `en_cok` adet önizleme JPEG açar."""
    kucuk_klasor = foto_klasoru.parent / "kucuk"
    adaylar = sorted(kucuk_klasor.glob("*.jpg")) if kucuk_klasor.is_dir() else []
    if not adaylar:
        return []
    if len(adaylar) <= en_cok:
        secilen = adaylar
    else:
        adim = (len(adaylar) - 1) / (en_cok - 1)
        secilen = [adaylar[round(i * adim)] for i in range(en_cok)]
    goruntuler: list[Image.Image] = []
    for p in secilen:
        try:
            goruntuler.append(Image.open(p).convert("RGB"))
        except Exception:
            pass
    return goruntuler


SISTEM_YONERGESI = """
Sen 3D baskı ve tersine mühendislik uzmanı bir CAD mühendisisin.
Görevin: Kullanıcının paylaştığı milimetre ölçekli 4 açılı 3D tarama görüntüsüne ve varsa parça
fotoğraflarına bakarak parçanın temel geometrisini (düz yüzey, blok, delik, kademeli delik, pim,
yuvarlatma/pah) analiz etmek ve parametrik `build123d` Python kodu üretmektir.

KESİN KURALLAR:
1. BAĞIMSIZ PARAMETRELER: Her delik, yuva, pim veya kesik için KENDİ BAĞIMSIZ konum ve ölçü
   parametrelerini tanımla (ör. delik_1_x, delik_1_y, delik_1_cap, delik_2_x, delik_2_y, delik_2_cap).
   ASLA delikleri veya aralıkları kod içinde zorla eşit kabul edip tek değişkene kilitleme
   (GridLocations kullanma; her deliği kendi bağımsız Locations((p["..."], p["..."])) konumuyla koy).
   Eğer deliklerin konumları merkezden (X=0, Y=0) ölçülüyorsa, eksen mesafelerini negatif değer
   vermek yerine sol kenardan veya merkezden pozitif/açık parametrelerle kurabilirsin (deger_mm > 0 olmalı;
   örneğin sol kenardan X mesafesi: delik_1_sol_mesafe > 0, kodda x = -p["govde_boy"]/2 + p["delik_1_sol_mesafe"]).
2. VARSAYIMLAR: Yalnızca taramada birbirine çok yakın görünen özellikler için "Eşit mi?" sorusu ekle;
   bariz farklı olanlar için eşitlik varsayma.
3. BUILD123D KOD KURALLARI (ÇOK ÖNEMLİ — KESİN UYULMALI):
   - Kod `from build123d import *` ile başlamalı.
   - `def model_uret(p: dict):` fonksiyonunun içi MUTLAKA `with BuildPart() as parca:` bloğu ile yazılmalı ve `return parca.part` döndürmelidir! (`with BuildPart()` olmadan `mode=Mode.SUBTRACT` çalışmaz ve delikler açılmaz!)
   - Örnek iskelet:
     ```python
     from build123d import *

     def model_uret(p: dict):
         with BuildPart() as parca:
             Box(p["govde_boy"], p["govde_en"], p["govde_kalinlik"], align=(Align.CENTER, Align.CENTER, Align.MIN))
             with Locations((-p["govde_boy"]/2 + p["delik_1_sol_mesafe"], 0, -0.1)):
                 Cylinder(radius=p["delik_1_cap"]/2, height=p["govde_kalinlik"]+0.2, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
         return parca.part
     ```
   - Kademeli delik (üstte geniş yuva + altta dar delik) varsa üst yuvayı da aynı `with BuildPart() as parca:` içinde `z = p["govde_kalinlik"] - p["..._derinlik"]` konumundan `mode=Mode.SUBTRACT` ile çıkar.
   - Kod içinde sabit gömülü ölçü bırakma; tüm sayılar `p["<id>"]` sözlüğünden gelsin.
4. DİL: Tüm metinler sade Türkçe olsun. Tüm ölçüler başlangıçta tahmindir; kesinlik iddiasında bulunma.
"""


def gemini_ile_analiz_et(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    katsayi: Optional[float],
    ek_not: str = "",
) -> dict:
    durum = ai_durum()
    if not durum["hazir"]:
        raise RuntimeError(
            f"GEMINI_API_KEY tanımlı değil. Lütfen anahtarınızı {ENV_YOLU} dosyasına ekleyin."
        )

    from google import genai
    from google.genai import types

    cad_klasoru = proje_klasoru / "cad"
    cad_klasoru.mkdir(parents=True, exist_ok=True)
    ozet_png = cad_klasoru / "tarama_4aci.png"
    eksen_ozeti = cok_acili_ozet_uret(tarama_klasoru, katsayi, ozet_png)

    goruntuler = [Image.open(ozet_png).convert("RGB")]
    fotolar = _ornek_fotolar_sec(proje_klasoru / "fotograflar", en_cok=4)
    goruntuler.extend(fotolar)

    olcek_notu = (
        f"Ölçekli tarama dış boyutları (yaklaşık): "
        f"Boy (X) = {eksen_ozeti['boy_x']} mm, En (Y) = {eksen_ozeti['en_y']} mm, "
        f"Yükseklik (Z) = {eksen_ozeti['yukseklik_z']} mm."
        if katsayi
        else (
            "UYARI: Tarama henüz milimetreye ölçeklenmemiş! "
            f"Ham oranlar: X={eksen_ozeti['boy_x']}, Y={eksen_ozeti['en_y']}, Z={eksen_ozeti['yukseklik_z']}. "
            "Tahmini mm boyutları oranları koruyarak oluştur (sonra kullanıcı ölçekleyecek)."
        )
    )
    istek_metni = (
        f"İlk görüntü temizlenmiş 3D taramanın 4 açılı (Üst, İzometrik, Ön, Yan) ölçekli çizimidir.\n"
        f"{olcek_notu}\n"
        f"Toplam eklenen parça fotoğrafı sayısı: {len(fotolar)}.\n"
    )
    if ek_not.strip():
        istek_metni += f"Kullanıcı notu: {ek_not.strip()}\n"
    istek_metni += (
        "Bu parçayı analiz et, her özellik için bağımsız parametreler ve çalışabilir `build123d` kodu üret."
    )

    istemci = genai.Client(
        api_key=os.getenv("GEMINI_API_KEY"),
        http_options=types.HttpOptions(timeout=75000),
    )
    aday_modeller = [durum["model"]] + [m for m in YEDEK_MODELLER if m != durum["model"]]
    yanit = None
    model_adi = durum["model"]
    son_api_hatasi = None
    for m in aday_modeller:
        try:
            yanit = istemci.models.generate_content(
                model=m,
                contents=[istek_metni, *goruntuler],
                config=types.GenerateContentConfig(
                    system_instruction=SISTEM_YONERGESI,
                    response_mime_type="application/json",
                    response_schema=TaslakCiktisi,
                    temperature=0.2,
                ),
            )
            model_adi = m
            break
        except Exception as e:
            son_api_hatasi = e
            hata_metni = str(e)
            if "503" in hata_metni or "404" in hata_metni or "UNAVAILABLE" in hata_metni or "NOT_FOUND" in hata_metni:
                continue
            raise
    if yanit is None:
        raise RuntimeError(f"Gemini servisi şu an yanıt vermiyor: {son_api_hatasi}")
    cikti: TaslakCiktisi = yanit.parsed
    if cikti is None:
        cikti = TaslakCiktisi.model_validate_json(yanit.text)

    param_sozluk = {p.id: float(p.deger_mm) for p in cikti.parametreler}
    kod = cikti.build123d_kodu
    cad_sonuc = None
    son_hata = None
    onarim_sayisi = 0

    for deneme in range(3):
        try:
            cad_sonuc = cad_model_uret(kod, param_sozluk, cad_klasoru)
            break
        except RuntimeError as e:
            son_hata = str(e)
            if deneme == 2:
                raise RuntimeError(f"AI kodu 3 denemede çalıştırılamadı: {son_hata}")
            onarim_sayisi += 1
            duzeltme_istegi = (
                "Ürettiğin build123d kodu çalıştırılırken şu hatayı verdi:\n"
                f"HATA:\n{son_hata}\n\n"
                f"PARAMETRELER:\n{json.dumps(param_sozluk, ensure_ascii=False)}\n\n"
                f"MEVCUT KOD:\n```python\n{kod}\n```\n\n"
                "Lütfen aynı parametre adlarını (`p[...]`) koruyarak hatasız çalışan tam Python kodunu döndür."
            )
            duz_yanit = istemci.models.generate_content(
                model=model_adi,
                contents=[duzeltme_istegi],
                config=types.GenerateContentConfig(
                    system_instruction=SISTEM_YONERGESI,
                    response_mime_type="application/json",
                    response_schema=KodDuzeltme,
                    temperature=0.1,
                ),
            )
            duz: KodDuzeltme = duz_yanit.parsed or KodDuzeltme.model_validate_json(duz_yanit.text)
            kod = duz.build123d_kodu

    assert cad_sonuc is not None
    parametreler_kayit = [
        {
            **p.model_dump(),
            "tahmini_deger_mm": round(float(p.deger_mm), 3),
            "deger_mm": round(float(p.deger_mm), 3),
            "durum": "tahmin",  # Tüm ölçüler başlangıçta kırmızı/tahmin
        }
        for p in cikti.parametreler
    ]
    varsayimlar_kayit = [
        {**v.model_dump(), "karar": "bekliyor"}  # "bekliyor" | "evet" | "hayir"
        for v in cikti.varsayimlar
    ]

    return {
        "tarih": simdi_iso(),
        "saglayici": "gemini",
        "model": model_adi,
        "onarim_sayisi": onarim_sayisi,
        "eksen_ozeti": eksen_ozeti,
        "parca_ozeti": cikti.parca_ozeti,
        "ozellikler": cikti.ozellikler,
        "parametreler": parametreler_kayit,
        "varsayimlar": varsayimlar_kayit,
        "build123d_kodu": kod,
        "cad_sonuc": cad_sonuc,
    }
