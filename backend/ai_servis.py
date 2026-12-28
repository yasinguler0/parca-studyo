"""
Parça Stüdyosu — Katmanlı Bulut AI Analiz ve Bozmadan Revizyon Servisi (ai_servis.py)

Özellikler:
1. İlk analiz (`gemini_ile_analiz_et`): Parçayı tek monolitik kod yerine sıralı özellik
   katmanlarına böler (`1. Ana Gövde`, `2. Delikler`, `3. Rulman Basamakları`...) ve her özellik
   için bağımsız parametreler üretir.
2. Bozmadan katman ekleme veya tek katman düzeltme (`gemini_katman_revize`):
   - Önceki kilitli katmanların kodu ASLA değiştirilmez.
   - Kullanıcının kumpasla ölçüp yeşile çevirdiği mevcut parametre değerleri korunur.
   - AI yalnızca yeni eklenen (veya seçilen tek) katmanın `def adim(parca, p):` kodunu ve
     yalnızca o yeni özelliğin parametrelerini üretir.
3. Ekipman profili: Kullanıcının "Ekipmanlarım" listesine göre ölçüm yöntemlerini uyarlar.
"""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from PIL import Image
from pydantic import BaseModel, Field

from backend.cad_motor import cad_tarama_farki_hesapla, katmanli_cad_uret
from backend.goruntu_uret import cok_acili_ozet_uret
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


class TekKatmanCiktisi(BaseModel):
    katman: KatmanOgesi = Field(description="Sadece istenen değişikliği yapan tek katman")
    yeni_parametreler: list[ParametreOgesi] = Field(description="Yalnızca bu katman için gereken YENİ bağımsız parametreler (mevcutları tekrarlama)")
    aciklama_notu: str = Field(description="Önceki katmanlara dokunmadan ne eklendiğine dair 1-2 cümle Türkçe açıklama")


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


def _ornek_fotolar_sec(foto_klasoru: Path, en_cok: int = 4) -> list[Image.Image]:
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
        http_options=types.HttpOptions(timeout=75000),
    )
    adaylar = [durum["model"]] + [m for m in YEDEK_MODELLER if m != durum["model"]]
    son_hata = None
    for m in adaylar:
        try:
            yanit = istemci.models.generate_content(
                model=m,
                contents=icerik,
                config=types.GenerateContentConfig(
                    system_instruction=sistem,
                    response_mime_type="application/json",
                    response_schema=sema,
                    temperature=sicaklik,
                ),
            )
            veri = yanit.parsed or sema.model_validate_json(yanit.text)
            return veri, m
        except Exception as e:
            son_hata = e
            s = str(e)
            if "503" in s or "404" in s or "UNAVAILABLE" in s or "NOT_FOUND" in s:
                continue
            raise
    raise RuntimeError(f"Gemini servisi şu an yanıt vermiyor: {son_hata}")


SISTEM_YONERGESI = """
Sen 3D baskı (Qidi Q2, ASA) ve tersine mühendislik uzmanı bir CAD mühendisisin.
Modeli TEK DEV FONKSİYON yerine SIRALI ÖZELLİK KATMANLARI (Feature Tree) olarak kurarsın.

KESİN KURALLAR:
1. BAĞIMSIZ PARAMETRELER: Her delik, yuva, pim veya kesik için KENDİ BAĞIMSIZ konum ve ölçü
   parametrelerini tanımla (örn: delik_1_sol_mesafe, delik_1_cap, delik_2_sol_mesafe, delik_2_cap).
   ASLA delikleri veya aralıkları zorla eşit kabul edip tek değişkene kilitleme (GridLocations kullanma).
   Tüm `deger_mm` değerleri sıfırdan büyük pozitif sayı olmalıdır.
2. KATMANLI BUILD123D KODU (ÇOK ÖNEMLİ):
   - Her katman `from build123d import *` ile başlamalı ve `def adim(parca, p):` tanımlamalıdır.
   - İLK KATMAN (`parca is None`): ana gövdeyi oluşturur ve `return b.part` döndürür:
     ```python
     from build123d import *

     def adim(parca, p):
         with BuildPart() as b:
             Box(p["govde_boy"], p["govde_en"], p["govde_kalinlik"], align=(Align.CENTER, Align.CENTER, Align.MIN))
         return b.part
     ```
   - SONRAKİ HER KATMAN: `with BuildPart() as b:` içinde MUTLAKA `add(parca)` ile önceki kilitli
     katmanların sonucunu alır ve SADECE kendi özelliğini ekler/çıkarır (`mode=Mode.ADD` veya
     `mode=Mode.SUBTRACT`), sonra `return b.part` döndürür:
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
   - Kademeli delik / rulman yuvası üstten açılırken:
     `z = p["govde_kalinlik"] - p["yuva_derinlik"]` yüksekliğinden `height=p["yuva_derinlik"]+0.2`,
     `align=(Align.CENTER, Align.CENTER, Align.MIN)`, `mode=Mode.SUBTRACT` ile `Cylinder` çıkar.
   - `Mode.SUBTRACT` kullanıldığında `with BuildPart() as b:` ZORUNLUDUR!
   - Sabit gömülü ölçü kullanma; tüm ölçüler `p["<id>"]` sözlüğünden gelsin.
3. DİL: Tüm metinler sade Türkçe olsun.
"""


def _ekipman_notu(ekipmanlar: Optional[list[str]]) -> str:
    if not ekipmanlar:
        return "Kullanıcının elindeki ölçüm aletleri: dijital kumpas, cetvel."
    return f"Kullanıcının sahip olduğu ölçüm aletleri (yalnızca bunlara göre yöntem öner): {', '.join(ekipmanlar)}."


def taslak_katmanlara_gecir(taslak: dict) -> dict:
    """Aşama 4'te tek kod olarak üretilmiş eski `taslak.json` kayıtlarını otomatik katmanlı yapıya çevirir."""
    if taslak.get("katmanlar"):
        return taslak
    eski_kod = taslak.get("build123d_kodu", "")
    if not eski_kod:
        return taslak
    sarmal_kod = (
        eski_kod.strip()
        + "\n\ndef adim(parca, p):\n"
        + "    return model_uret(p)\n"
    )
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
    fotolar = _ornek_fotolar_sec(proje_klasoru / "fotograflar", en_cok=4)
    goruntuler.extend(fotolar)

    olcek_notu = (
        f"Ölçekli tarama dış boyutları (yaklaşık): Boy (X)={eksen_ozeti['boy_x']} mm, "
        f"En (Y)={eksen_ozeti['en_y']} mm, Yükseklik (Z)={eksen_ozeti['yukseklik_z']} mm."
        if katsayi
        else (
            f"Tarama henüz ölçeklenmemiş; ham oranlar: X={eksen_ozeti['boy_x']}, "
            f"Y={eksen_ozeti['en_y']}, Z={eksen_ozeti['yukseklik_z']}. Oranları koruyan tahmini mm değerleri kullan."
        )
    )
    istek_metni = (
        "İlk görüntü temizlenmiş 3D taramanın 4 açılı (Üst, İzometrik, Ön, Yan) ölçekli çizimidir.\n"
        f"{olcek_notu}\n{_ekipman_notu(ekipmanlar)}\n"
        f"Eklenen parça fotoğrafı: {len(fotolar)}.\n"
    )
    if ek_not.strip():
        istek_metni += f"Kullanıcı notu: {ek_not.strip()}\n"
    istek_metni += (
        "Parçayı katmanlı (1. Ana Gövde, 2. Delikler/Yuvalar, varsa 3. Basamaklar/Çıkıntılar) "
        "olarak modelle; her özellik bağımsız parametrelerle gelsin."
    )

    cikti, model_adi = _gemini_cagir([istek_metni, *goruntuler], TaslakCiktisi, SISTEM_YONERGESI, 0.2)

    param_sozluk = {p.id: max(0.05, float(p.deger_mm)) for p in cikti.parametreler}
    katmanlar = [
        {
            "id": k.id,
            "ad": k.ad,
            "aciklama": k.aciklama,
            "aktif": True,
            "kilitli": True,
            "kod": k.kod,
        }
        for k in cikti.katmanlar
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
                "Lütfen tüm katmanları hatasız çalışacak şekilde düzeltip aynı JSON şemasıyla döndür."
            )
            cikti_yeni, model_adi = _gemini_cagir([duz_istek], TaslakCiktisi, SISTEM_YONERGESI, 0.1)
            param_sozluk = {p.id: max(0.05, float(p.deger_mm)) for p in cikti_yeni.parametreler}
            cikti = cikti_yeni
            katmanlar = [
                {"id": k.id, "ad": k.ad, "aciklama": k.aciklama, "aktif": True, "kilitli": True, "kod": k.kod}
                for k in cikti.katmanlar
            ]

    assert cad_sonuc is not None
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
    Önceki kilitli katmanlara ve kullanıcının ölçtüğü (yeşil) değerlere HİÇ DOKUNMADAN:
    - `hedef_katman_id` boşsa: yeni bir özellik katmanı ekler (örn. 'Rulman Basamakları').
    - `hedef_katman_id` verilmişse: YALNIZCA o tek katmanı yeniden yazar; diğer tüm katmanlar
      birebir aynı kalır.
    """
    taslak = taslak_katmanlara_gecir(json.loads(json.dumps(taslak)))
    cad_klasoru = proje_klasoru / "cad"
    ozet_png = cad_klasoru / "tarama_4aci.png"
    goruntuler = [Image.open(ozet_png).convert("RGB")] if ozet_png.is_file() else []

    mevcut_katmanlar = taslak["katmanlar"]
    mevcut_paramlar = taslak["parametreler"]
    mevcut_param_sozluk = {p["id"]: float(p["deger_mm"]) for p in mevcut_paramlar}

    if hedef_katman_id:
        hedef_idx = next((i for i, k in enumerate(mevcut_katmanlar) if k["id"] == hedef_katman_id), None)
        if hedef_idx is None:
            raise ValueError(f"Katman bulunamadı: {hedef_katman_id}")
        kilitli_baglam = mevcut_katmanlar[:hedef_idx]
        gorev_metni = (
            f"GÖREV: Aşağıdaki '{mevcut_katmanlar[hedef_idx]['ad']}' katmanını kullanıcının isteğine göre "
            f"düzelt. Önceki katmanlara DOKUNMA.\n"
            f"ESKİ KATMAN KODU:\n```python\n{mevcut_katmanlar[hedef_idx]['kod']}\n```\n"
        )
    else:
        hedef_idx = None
        kilitli_baglam = mevcut_katmanlar
        gorev_metni = (
            "GÖREV: Önceki kilitli katmanları HİÇ DEĞİŞTİRMEDEN, onların ürettiği `parca` üzerine "
            "`add(parca)` ile YALNIZCA kullanıcının istediği yeni özelliği/düzeltmeyi ekleyen TEK BİR "
            "yeni katman (`def adim(parca, p):`) yaz.\n"
        )

    istek_metni = (
        f"{gorev_metni}\n"
        f"KULLANICININ DÜZELTME İSTEĞİ: {duzeltme_istegi.strip()}\n\n"
        f"MEVCUT KİLİTLİ KATMANLAR (SALT OKUNUR — BUNLARA DOKUNMA, SADECE KOORDİNATLARI REFERANS AL):\n"
        f"{json.dumps([{'id': k['id'], 'ad': k['ad'], 'kod': k['kod']} for k in kilitli_baglam], ensure_ascii=False, indent=2)}\n\n"
        f"MEVCUT PARAMETRELER (KULLANABİLİRSİN, ADLARINI DEĞİŞTİRME; SADECE YENİ GEREKENLERİ `yeni_parametreler`e EKLE):\n"
        f"{json.dumps(mevcut_param_sozluk, ensure_ascii=False)}\n\n"
        f"{_ekipman_notu(ekipmanlar)}\n"
        "ÖNEMLİ: Eğer mevcut deliklerin X konumları parametrelerde varsa (ör. delik_1_sol_mesafe veya "
        "sol_delik_x_konumu gibi), yeni katmanda o mevcut parametre anahtarlarını birebir kullan ki "
        "kullanıcı konumu değiştirdiğinde yeni özellik de birlikte hizalı kaysın!"
    )

    sonuc_ai, model_adi = _gemini_cagir(
        [istek_metni, *goruntuler], TekKatmanCiktisi, SISTEM_YONERGESI, 0.2
    )

    yeni_katman_id = hedef_katman_id or f"{sonuc_ai.katman.id}_{secrets.token_hex(2)}"
    yeni_katman = {
        "id": yeni_katman_id,
        "ad": sonuc_ai.katman.ad,
        "aciklama": sonuc_ai.katman.aciklama,
        "aktif": True,
        "kilitli": True,
        "kod": sonuc_ai.katman.kod,
    }

    # Yeni parametreleri mevcutlara zarar vermeden ekle
    mevcut_idler = {p["id"] for p in mevcut_paramlar}
    guncel_paramlar = list(mevcut_paramlar)
    for yp in sonuc_ai.yeni_parametreler:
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

    guncel_katmanlar = list(mevcut_katmanlar)
    if hedef_idx is not None:
        guncel_katmanlar[hedef_idx] = yeni_katman
    else:
        guncel_katmanlar.append(yeni_katman)

    param_sozluk = {p["id"]: float(p["deger_mm"]) for p in guncel_paramlar}

    cad_sonuc = None
    for deneme in range(3):
        try:
            cad_sonuc = katmanli_cad_uret(guncel_katmanlar, param_sozluk, cad_klasoru)
            break
        except RuntimeError as e:
            if deneme == 2:
                raise RuntimeError(f"Yeni katman 3 denemede çalıştırılamadı (mevcut model korundu): {e}")
            duz_istek = (
                f"Yazdığın yeni katman çalıştırılırken şu hatayı verdi:\n{e}\n\n"
                f"MEVCUT PARAMETRELER: {json.dumps(param_sozluk, ensure_ascii=False)}\n"
                f"KATMAN KODU:\n```python\n{yeni_katman['kod']}\n```\n"
                "Lütfen YALNIZCA bu katmanın `def adim(parca, p):` kodunu hatasız olacak şekilde düzelt."
            )
            duz, model_adi = _gemini_cagir([duz_istek], KatmanDuzeltme, SISTEM_YONERGESI, 0.1)
            yeni_katman["kod"] = duz.kod
            if hedef_idx is not None:
                guncel_katmanlar[hedef_idx] = yeni_katman
            else:
                guncel_katmanlar[-1] = yeni_katman

    assert cad_sonuc is not None
    fark = cad_tarama_farki_hesapla(tarama_klasoru, cad_klasoru / cad_sonuc["stl_dosyasi"], katsayi)

    taslak["katmanlar"] = guncel_katmanlar
    taslak["parametreler"] = guncel_paramlar
    taslak["cad_sonuc"] = cad_sonuc
    taslak["sapma"] = fark
    taslak["tarih"] = simdi_iso()
    taslak["son_revizyon_notu"] = sonuc_ai.aciklama_notu
    return taslak
