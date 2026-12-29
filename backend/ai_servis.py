"""
Parça Stüdyosu — Tam Bağlamlı Katmanlı Bulut AI Servisi (ai_servis.py)

Sistemdeki 3 AI çağrısının tamamı (`gemini_ile_analiz_et`, `gemini_katman_revize` ve
`build123d` otomatik hata onarımı) ortak bir bağlam paketi (`proje_ai_baglami_hazirla`)
üzerinden beslenir:
  1. Proje kimliği (parça adı + kullanıcının yazdığı parça açıklaması / çalışma şekli) + hedef yazıcı/malzeme (Qidi Q2 + ASA)
  2. Orijinal fotoğraflardan üretilmiş 1024px yüksek çözünürlüklü gerçek fotoğraflar (hem ilk analiz hem revizyonda!)
  3. 10 mm cetvel ızgaralı yoğun yüzey görünümleri (`tarama_4aci.png` ve revizyonda `cad_4aci.png`)
  4. Matematiksel 2.5B oyuk ve kademe analizi (boydan boya delikler + kademeli üst yuvalar + basamak derinliği)
  5. 3. Adımdaki ölçek kaynağı (`olcek.json` — kesin kumpas mı, 5 mm kareli altlık mı) ve 3D Cetvel ölçümleri (`cetvel.json`)
  6. CAD–Tarama sapma raporu (`sapma`: ortalama, %98 en büyük fark ve en çok sapan bölge koordinatı)
  7. Parametrelerin 3 ayrı güven durumu (Yeşil=Ölçüldü KİLİTLİ, Sarı=Baskıyla denenecek, Kırmızı=Tahmin) +
     kullanıcının onayladığı/reddettiği Varsayım kararları + Ekipmanlarım listesi.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Optional

from PIL import Image
from pydantic import BaseModel, Field

from backend.ayarlar import ayarlari_oku
from backend.cad_motor import cad_tarama_farki_hesapla, katmanli_cad_uret
from backend.goruntu_uret import cok_acili_ozet_uret, stl_cok_acili_ozet_uret
from backend.projeler import FOTO_UZANTILARI, json_oku, kucuk_resim_uret, simdi_iso

VARSAYILAN_MODEL = "gemini-2.5-flash"
YEDEK_MODELLER = ["gemini-2.5-flash", "gemini-3.8-flash"]


class ParametreOgesi(BaseModel):
    id: str = Field(description="snake_case benzersiz anahtar (örn: govde_boy, yarik_genislik, kilit_pim_cap)")
    ad: str = Field(description="Kullanıcının anlayacağı kısa Türkçe ad")
    bolge: str = Field(default="Ana Gövde", description="Bu ölçünün ait olduğu parça bölgesi (örn: Ana Gövde, Disk Yarığı, Üst Kol, Kilit Silindiri)")
    aciklama: str = Field(description="Kumpas uçlarının parçada tam olarak hangi iki yüzeye/noktaya değeceğini anlatan net Türkçe açıklama")
    deger_mm: float = Field(description="Taramadan okunan tahmini başlangıç değeri (mm, sıfırdan büyük pozitif sayı)")
    kategori: str = Field(description="dis_boyut | delik | pim | yarik | konum | kenar | diger")
    olcum_tipi: str = Field(
        default="dis_cene",
        description="Kumpas kullanım şekli: 'dis_cene' (dış boy/çap/et kalınlığı) | 'ic_cene' (iki iç yüzey arası boşluk/yarık/delik iç çapı) | 'derinlik_cubugu' (yarık derinliği/kademe derinliği/çıkıntı boyu)",
    )
    olcum_yontemi: str = Field(description="Kullanıcının elindeki aletlere uygun kısa ölçüm yöntemi")
    hedef_konum_mm: list[float] = Field(
        default_factory=list,
        description="Parça üzerinde bu ölçünün alındığı yerin yaklaşık [X, Y, Z] mm koordinatı (0..boy, 0..en, 0..kalinlik ekseninde, 3 elemanlı liste)",
    )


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
    olcum_plani_ozeti: str = Field(description="Sistemin kaç bölgeden toplam kaç adet kritik ölçü almaya karar verdiğinin net özeti (Türkçe, 1-2 cümle)")
    olcum_bolgeleri: list[str] = Field(description="Bölge bazlı ölçüm dağılımı (örn: ['1. Kavisli Ana Gövde (3 ölçü)', '2. Disk Geçiş Yarığı (3 ölçü)', '3. Kilit Silindiri (3 ölçü)'])")
    ozellikler: list[str] = Field(description="Parçada tespit edilen şekil özellikleri listesi (Türkçe)")
    parametreler: list[ParametreOgesi] = Field(description="Her özellik için bağımsız sayısal parametreler")
    varsayimlar: list[VarsayimOgesi] = Field(description="Yalnızca taramada birbirine çok yakın görünen özellikler için isteğe bağlı sorular")
    katmanlar: list[KatmanOgesi] = Field(description="Sıralı, bağımsız özellik katmanları (en az 2 katman; her özellik ayrı katman)")


class BelirsizlikDenetimCiktisi(BaseModel):
    durum: str = Field(description="'ek_olcu_gerekli' (hâlâ varsayıma dayalı veya taramadan sapan kısım varsa) | 'tamamlandi' (tüm kritik geometrik ölçüler doğrulanmışsa)")
    denetim_ozeti: str = Field(description="Mevcut ölçülerin gözden geçirme sonucu: hangi bölgelerin doğrulandığı ve hangi kısmın hâlâ tahmin/varsayım üzerine kurulu olduğu (Türkçe, 2-3 cümle)")
    supheli_bolgeler: list[str] = Field(description="Varsayıma veya tahmine dayalı kaldığı tespit edilen bölgeler/özellikler listesi")
    ek_parametreler: list[ParametreOgesi] = Field(description="Varsayıma dayalı kalan kısımları kesinleştirmek için kullanıcıdan istenecek YENİ ek ölçüler (mevcut id'leri tekrarlama; her şey kesinse boş liste [])")
    guncellenen_katmanlar: list[KatmanOgesi] = Field(description="Yeni ek parametreleri kullanacak şekilde güncellenen mevcut katmanlar (yeşil ölçüleri bozmadan)")
    eklenen_katmanlar: list[KatmanOgesi] = Field(description="Varsayımlı bölgeyi (ör. üst kol Z kademesi, pah, ek yuva) doğru modellemek için eklenen yeni katmanlar")


class RevizyonCiktisi(BaseModel):
    tahmin_duzeltmeleri: list[ParametreDegerDuzeltme] = Field(
        description="Henüz 'tahmin' durumunda olup yanlış tahmin edilmiş mevcut parametrelerin düzeltilmiş değerleri. 'olculdu' olanları ASLA buraya koyma."
    )
    yeni_parametreler: list[ParametreOgesi] = Field(
        description="Yalnızca yeni eklenen özellik için gereken YENİ parametreler (mevcut id'leri tekrarlama)"
    )
    guncellenen_katmanlar: list[KatmanOgesi] = Field(
        description="Mevcut DUZENLENEBILIR katmanlardan kodu güncellenmesi gerekenler (aynı id ile). KILITLI_DOKUNMA katmanlarını buraya KOYMA."
    )
    eklenen_katmanlar: list[KatmanOgesi] = Field(
        description="Modele yeni bir geometrik özellik eklenecekse eklenecek katmanlar (sadece parametre veya mevcut katman düzeltmesi yetiyorsa BOŞ LİSTE [] bırak; asla içi 'pass' olan boş katman ekleme!)"
    )
    aciklama_notu: str = Field(description="Neyi koruyup neyi düzelttiğine dair net 1-2 cümle Türkçe açıklama")


class KatmanDuzeltme(BaseModel):
    kod: str = Field(description="Hatasız çalışan düzeltilmiş def adim(parca, p): Python kodu")
    notlar: str = Field(description="Neyi düzelttiğine dair kısa Türkçe açıklama")


def ai_durum() -> dict:
    bilgi = ayarlari_oku()
    return {
        "hazir": bilgi["hazir"],
        "saglayici": bilgi["saglayici"],
        "model": bilgi["model"],
        "env_yolu": bilgi["env_yolu"],
    }


def _yuksek_cozunurluklu_fotolar_sec(proje_klasoru: Path, en_cok: int = 4) -> list[Image.Image]:
    """
    Orijinal `fotograflar/` klasöründen eşit aralıklı en çok `en_cok` fotoğraf seçer ve
    ince detaylar (pah, klips, rulman basamağı, vida yuvası) görünsün diye 1024px JPEG
    önbelleği (`cad/ai_fotolar/`) oluşturup döndürür.
    """
    foto_dir = proje_klasoru / "fotograflar"
    if not foto_dir.is_dir():
        return []
    ham_fotolar = sorted(
        (
            f for f in foto_dir.iterdir()
            if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in FOTO_UZANTILARI
        ),
        key=lambda f: f.name.lower(),
    )
    if not ham_fotolar:
        return []

    secilen = (
        ham_fotolar
        if len(ham_fotolar) <= en_cok
        else [ham_fotolar[round(i * (len(ham_fotolar) - 1) / (en_cok - 1))] for i in range(en_cok)]
    )
    onbellek_dir = proje_klasoru / "cad" / "ai_fotolar"
    onbellek_dir.mkdir(parents=True, exist_ok=True)

    goruntuler: list[Image.Image] = []
    for kaynak in secilen:
        hedef = onbellek_dir / f"{kaynak.name}.1024.jpg"
        if not hedef.exists():
            kucuk_resim_uret(kaynak, hedef, boyut=1024)
        yuklenecek = hedef if hedef.exists() else (proje_klasoru / "kucuk" / f"{kaynak.name}.jpg")
        if yuklenecek.exists():
            try:
                im = Image.open(yuklenecek).convert("RGB")
                im.thumbnail((1024, 1024))
                goruntuler.append(im)
            except Exception:
                pass
    return goruntuler


def _gorsel_kucult(yol: Path, maks_boy: tuple[int, int] = (960, 720)) -> Image.Image:
    im = Image.open(yol).convert("RGB")
    im.thumbnail(maks_boy)
    return im


def proje_ai_baglami_hazirla(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    eksen_ozeti: dict,
    katsayi: Optional[float],
    ekipmanlar: Optional[list[str]],
    mevcut_taslak: Optional[dict] = None,
    foto_adedi: int = 0,
    cad_gorsel_var: bool = False,
) -> tuple[str, dict]:
    """
    Sistemdeki tüm verileri (parça adı, ölçek kesinliği, 3D cetvel ölçümleri, 2.5B oyuk/kademe
    analizi, CAD-tarama sapması, varsayım kararları, ekipmanlar) tek bir yapılandırılmış metin
    ve şeffaf özet sözlüğü olarak derler.
    """
    proje_meta = json_oku(proje_klasoru / "proje.json", {})
    parca_adi = proje_meta.get("ad") or proje_klasoru.name
    parca_aciklamasi = (proje_meta.get("aciklama") or "").strip()
    olcek = json_oku(tarama_klasoru / "olcek.json", None)
    cetvel = json_oku(tarama_klasoru / "cetvel.json", [])
    baski_gunlugu = json_oku(proje_klasoru / "baski_gunlugu.json", [])

    satirlar = [
        f"PARÇA ADI: {parca_adi}",
    ]
    if parca_aciklamasi:
        satirlar.append(f"PARÇA AÇIKLAMASI VE ÇALIŞMA ŞEKLİ (KULLANICI BİLGİSİ): {parca_aciklamasi}")
    else:
        satirlar.append("PARÇA AÇIKLAMASI VE ÇALIŞMA ŞEKLİ: (Kullanıcı ek açıklama girmedi)")
    satirlar.append("HEDEF ÜRETİM: 3D yazıcıda (FDM) basılabilir, ölçülebilir parametrik katı model.")

    if olcek and katsayi:
        kesinlik = "KESİN KUMPAS/CETVEL ÖLÇÜSÜ" if olcek.get("durum") == "olculdu" else "KARELİ ALTLIK ÖN TAHMİNİ (±0.8 mm sapabilir)"
        yer = olcek.get("aciklama") or "A ↔ B referansı"
        satirlar.append(
            f"ÖLÇEK DURUMU: {kesinlik} — {yer} = {olcek.get('gercek_mesafe_mm')} mm (1 br = {katsayi:.2f} mm)."
        )
        satirlar.append(
            f"DIŞ ZARF (TARAMADAN): Boy (X) = {eksen_ozeti['boy_x']} mm, "
            f"En (Y) = {eksen_ozeti['en_y']} mm, Yükseklik (Z) = {eksen_ozeti['yukseklik_z']} mm."
        )
    else:
        satirlar.append(
            f"ÖLÇEK DURUMU: Henüz milimetre ölçeği yok. Ham oranlar: "
            f"X={eksen_ozeti['boy_x']}, Y={eksen_ozeti['en_y']}, Z={eksen_ozeti['yukseklik_z']}."
        )

    # 2.5B Matematiksel Oyuk, Kademe ve Doluluk Analizi
    oyuk = eksen_ozeti.get("oyuk_analizi")
    if oyuk:
        doluluk = oyuk.get("ust_gorunum_doluluk_yuzde")
        if doluluk is not None and doluluk < 86.0:
            satirlar.append(
                f"GEOMETRİ UYARISI: Üst görünümde bounding-box doluluk oranı yalnızca %{doluluk}! "
                "Bu obje kesinlikle düz bir dikdörtgen prizma (tek Box) DEĞİLDİR; görsellerdeki yarık, "
                "çıkıntı, silindirik pim/kilit gövdesi, basamak veya kavislerin tamamını ayrı katmanlar "
                "ve bağımsız kumpas parametreleriyle modellemek ZORUNDASIN."
            )
        siluet = oyuk.get("ust_siluet_haritasi") or []
        if siluet:
            satirlar.append(
                f"ÜST GÖRÜNÜM (X-Y) DOLU (#) / BOŞ (.) SİLUET HARİTASI (soldan sağa X=0..{eksen_ozeti['boy_x']} mm, alttan üste Y=0..{eksen_ozeti['en_y']} mm):\n"
                + "\n".join(siluet)
            )
        dis_kontur = oyuk.get("dis_kontur_xy") or []
        if dis_kontur and (doluluk is not None and doluluk < 90.0):
            satirlar.append(
                "TARAMADAN ÇIKARILAN GERÇEK 2B DIŞ SINIR KONTURU [X, Y] (mm, 0..boy ve 0..en ekseninde):\n"
                + json.dumps(dis_kontur, ensure_ascii=False)
            )
        ana_kabuk = oyuk.get("ana_kabuk_xy") or []
        if ana_kabuk and (doluluk is not None and doluluk < 90.0):
            satirlar.append(
                "ANA GÖVDENİN KAVİSLİ DIŞ KABUK KONTURU (yan orta-Z çıkıntıları hariç, açık yarık köprülenmiş pürüzsüz dış sırt [X, Y] mm):\n"
                + json.dumps(ana_kabuk, ensure_ascii=False)
            )
        yan_cikintilar = oyuk.get("yan_cikintilar") or []
        if yan_cikintilar:
            satirlar.append(
                "ORTA-Z YÜKSEKLİĞİNDE YANDAN TAŞAN ÇIKINTILAR / KADEMELİ KOLLAR (mm): "
                + json.dumps(yan_cikintilar, ensure_ascii=False)
            )
        ust_oyuklar = oyuk.get("ust_yuzey_oyuklari") or []
        alt_delikler = oyuk.get("boydan_boya_delikler") or []
        if ust_oyuklar:
            satirlar.append(
                "OTOMATİK 3B YÜKSEKLİK HARİTASI — ÜST YÜZEY OYUKLARI / KADEMELİ YUVALAR (yaklaşık mm): "
                + json.dumps(ust_oyuklar, ensure_ascii=False)
            )
        if alt_delikler:
            satirlar.append(
                "OTOMATİK 3B YÜKSEKLİK HARİTASI — BOYDAN BOYA ALT DELİKLER (yaklaşık mm): "
                + json.dumps(alt_delikler, ensure_ascii=False)
            )
        if ust_oyuklar and alt_delikler:
            satirlar.append(
                "İPUCU: Üst yüzey oyuk çapı boydan boya alt delik çapından büyükse orada KADEMELİ YUVA (rulman/vida başı basamağı) vardır!"
            )

    # 3. Adımdaki 3D Cetvel ölçümleri
    cetvel_ozet = []
    if cetvel:
        for o in cetvel:
            no = o.get("no", "?")
            ham = float(o.get("ham_mesafe", 0.0))
            if katsayi:
                cetvel_ozet.append(f"#{no}: ~{ham * katsayi:.2f} mm")
            else:
                cetvel_ozet.append(f"#{no}: {ham:.4f} br")
        satirlar.append("KULLANICININ 3B CETVEL ÖLÇÜMLERİ (yaklaşık referans): " + ", ".join(cetvel_ozet))

    # Ekipmanlar
    aletler = ekipmanlar if ekipmanlar else ["Dijital kumpas", "Cetvel"]
    satirlar.append("KULLANICININ ELİNDEKİ ÖLÇÜM ALETLERİ (yalnızca bunlara uygun yöntem öner): " + ", ".join(aletler))

    # Baskı günlüğü geri bildirimleri (deneme baskılarında sıkı/gevşek kalan yerler)
    baski_notlari = []
    if isinstance(baski_gunlugu, list) and baski_gunlugu:
        for kayit in baski_gunlugu[-3:]:
            sonuc_etiket = kayit.get("sonuc_metni") or kayit.get("sonuc") or "-"
            not_metni = (kayit.get("notlar") or "").strip()
            malz = kayit.get("malzeme") or "ASA"
            baski_notlari.append(f"[{malz} -> {sonuc_etiket}] {not_metni}".strip())
        satirlar.append("ÖNCEKİ DENEME BASKISI GÜNLÜĞÜ (revizyonda dikkate al): " + " | ".join(baski_notlari))

    # Mevcut taslak varsa sapma ve varsayım kararları
    onayli_varsayimlar = []
    reddedilen_varsayimlar = []
    sapma_metni = None
    if mevcut_taslak:
        sapma = mevcut_taslak.get("sapma")
        if sapma:
            sapma_metni = (
                f"Ort. fark={sapma['ortalama_mm']} mm, En büyük(%98)={sapma['en_buyuk_mm']} mm, "
                f"En çok sapan bölge={sapma['en_cok_sapan_bolge']}"
            )
            satirlar.append("MEVCUT CAD – TARAMA SAPMA RAPORU: " + sapma_metni)
        for v in mevcut_taslak.get("varsayimlar", []):
            if v.get("karar") == "evet":
                onayli_varsayimlar.append(f"{v['soru']} -> EVET ({', '.join(v.get('etkilenen_parametreler', []))})")
            elif v.get("karar") == "hayir":
                reddedilen_varsayimlar.append(f"{v['soru']} -> HAYIR, EŞİT DEĞİL ({', '.join(v.get('etkilenen_parametreler', []))})")
        if onayli_varsayimlar:
            satirlar.append("KULLANICININ ONAYLADIĞI VARSAYIMLAR (EŞİT KABUL EDİLDİ): " + " | ".join(onayli_varsayimlar))
        if reddedilen_varsayimlar:
            satirlar.append("KULLANICININ REDDETTİĞİ VARSAYIMLAR (KESİNLİKLE EŞİTLEME, BAĞIMSIZ TUT): " + " | ".join(reddedilen_varsayimlar))

    baglam_raporu = {
        "parca_adi": parca_adi,
        "parca_aciklamasi": parca_aciklamasi,
        "gonderilen_gercek_foto_sayisi": foto_adedi,
        "tarama_4aci_gorseli": True,
        "mevcut_cad_4aci_gorseli": cad_gorsel_var,
        "olcek_kaynagi": olcek.get("kaynak") if olcek else None,
        "olcek_durumu": olcek.get("durum") if olcek else None,
        "cetvel_olcumleri": cetvel_ozet,
        "tespit_edilen_ust_oyuk_sayisi": len((oyuk or {}).get("ust_yuzey_oyuklari") or []),
        "tespit_edilen_alt_delik_sayisi": len((oyuk or {}).get("boydan_boya_delikler") or []),
        "cad_tarama_sapmasi": sapma_metni,
        "ekipmanlar": aletler,
        "baski_gunlugu_kayit_sayisi": len(baski_gunlugu) if isinstance(baski_gunlugu, list) else 0,
        "onaylanan_varsayim_sayisi": len(onayli_varsayimlar),
        "reddedilen_varsayim_sayisi": len(reddedilen_varsayimlar),
    }
    return "\n".join(satirlar), baglam_raporu


def _gemini_cagir(icerik: list, sema: type[BaseModel], sistem: str, sicaklik: float = 0.2):
    from google import genai
    from google.genai import types

    durum = ai_durum()
    if not durum["hazir"]:
        raise RuntimeError(
            "GEMINI_API_KEY tanımlı değil. Sağ üstteki '⚙ AI Ayarları' düğmesinden Gemini API anahtarınızı kaydedin."
        )
    istemci = genai.Client(
        api_key=os.getenv("GEMINI_API_KEY"),
        http_options=types.HttpOptions(timeout=48000),
    )
    adaylar = [durum["model"]] + [m for m in YEDEK_MODELLER if m != durum["model"]]
    deneme_sirasi = [adaylar[0], adaylar[0]] + adaylar[1:]

    son_hata = None
    for idx, m in enumerate(deneme_sirasi):
        try:
            ek_ayar = {}
            if "2.5" in m:
                butce = 1792 if idx == 0 else 1024
                ek_ayar["thinking_config"] = types.ThinkingConfig(thinking_budget=butce)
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
Sen 3D baskı ve tersine mühendislik uzmanı bir CAD mühendisisin.
Modeli SIRALI ÖZELLİK KATMANLARI (Feature Tree) olarak kurar ve revize edersin.

KESİN KURALLAR:
1. GÖRSEL + SAYISAL + İŞLEVSEL VERİ BİRLEŞTİRME:
   - Kullanıcı `PARÇA AÇIKLAMASI VE ÇALIŞMA ŞEKLİ` girdiyse (örn. objenin görevi, nereye oturduğu, pim/tırnak/yarık/yay yuvası gibi çalışma şekli), objenin işlevini, kritik geçme yüzeylerini, katman kurgusunu ve kullanıcıya soracağın ölçü açıklamalarını bu bilgiye göre şekillendir.
   - Sana hem 10 mm kılavuz ızgaralı 4 açılı görüntüler (Üst X-Y, İzometrik, Ön X-Z, Yan Y-Z), hem (varsa) gerçek fotoğraflar, hem de 3B yükseklik haritası analizi verilir.
   - `ozellikler` listesinde belirttiğin HER geometrik özelliği (yarık/kanal, dışa taşan silindirik pim/boss, yan çıkıntı, kademe, delik, eğik kesim, kavis) MUTLAKA `katmanlar` içinde gerçek `build123d` geometrisi olarak modelle!
   - ASLA yalnızca tek bir dikdörtgen kutu (`1 katman, 3 parametre`) üretip diğer özellikleri metinde bırakma! Karmaşık bir objede en az 2–5 mantıksal katman ve kullanıcının kumpasla tek tek ölçmesi gereken 6–15 bağımsız parametre olmalıdır (örn: gövde boy/en/kalınlık, yarık genişliği/derinliği, üst kol et kalınlığı, silindirik pim çapı, pim çıkıntı uzunluğu, pim merkez konumu, delik çapı ve konumları).
   - Delik merkezlerini ezbere `Boy/4, Boy/2, 3*Boy/4` diye BÖLME! Görseldeki 10 mm ızgaradan ve sayısal oyuk tablosundan gerçek konumları oku.
   - Yan yana iki yuva/delik arasında `d` mm dolu duvar varsa merkezler arası mesafe MUTLAKA
     `|x2 - x1| >= (en_genis_cap_1 / 2) + (en_genis_cap_2 / 2) + d` şartını sağlamalıdır.
2. ÖLÇÜM PLANI, BAĞIMSIZ PARAMETRELER VE CANLI KUMPAS REHBERİ:
   - Önce objede KAÇ FARKLI BÖLGEDEN TOPLAM KAÇ ÖLÇÜ alınması gerektiğine karar ver (`olcum_plani_ozeti` ve `olcum_bolgeleri`).
   - Her delik, yarık (iki yüzey arası boşluk), çıkıntı, silindirik pim (çap + çıkıntı boyu + merkez konumu), üst/alt kol et kalınlığı, kademe yüksekliği için KENDİ BAĞIMSIZ parametresini tanımla.
   - Her parametre için `olcum_tipi` alanını doğru seç:
     * `'dis_cene'`: dış boy, dış genişlik, kalınlık, silindir/pim dış çapı, kol et kalınlığı
     * `'ic_cene'`: yarık genişliği (iki metal yüzey arası iç boşluk), delik/yuva iç çapı
     * `'derinlik_cubugu'`: yarık derinliği, kademe/basamak derinliği, pimin gövdeden dışa çıkıntı uzunluğu
   - Her parametre için `hedef_konum_mm` alanına o ölçünün parça üzerindeki yaklaşık `[X, Y, Z]` (mm, `0..govde_boy, 0..govde_en, 0..govde_kalinlik`) noktasını yaz (3B sahnede kullanıcıya turuncu halkayla gösterilecek!).
   - ASLA `GridLocations` kullanma. Tüm `deger_mm` değerleri > 0 olmalıdır.
3. KATMANLI BUILD123D KODU VE KAVİSLİ GÖVDE KURALI (ÇOK ÖNEMLİ!):
   - Tüm koordinatlar `tarama_4aci.png` üzerindeki 10 mm cetvel eksenleriyle BİREBİR aynıdır (`X: 0..govde_boy, Y: 0..govde_en, Z: 0..govde_kalinlik`).
   - Her katman `from build123d import *` ile başlamalı ve `def adim(parca, p):` tanımlamalıdır.
   - **KAVİSLİ / U-FORMLU / EĞİMLİ OBJELERDE 1. KATMAN (`Ana Gövde`) KURALI:**
     * Eğer `doluluk < %86` ise veya sana `ANA GÖVDENİN KAVİSLİ DIŞ KABUK KONTURU` verildiyse, 1. katmanda ASLA dikdörtgen `Box` KULLANMA!
     * Bunun yerine sana verilen kavisli dış kabuk noktalarını (`KABUK_REF`) referans boy/ene göre oranlayıp `BuildSketch() + Polygon(..., align=None) + extrude(amount=p["govde_kalinlik"])` ile GERÇEK KAVİSLİ GÖVDEYİ üret! Örnek:
       ```python
       from build123d import *

       KABUK_REF = [(82.5, 11.8), (82.5, 47.2), (76.0, 64.0), (12.8, 65.8), (2.0, 58.0), (0.0, 48.0), (4.0, 33.4), (20.6, 17.7), (43.2, 10.0), (62.0, 10.0)]
       REF_X, REF_Y0, REF_Y1 = 87.6, 10.0, 66.8

       def adim(parca, p):
           y_alt = p.get("kilit_cikinti", 10.0)
           sx = p["govde_boy"] / REF_X
           sy = max(5.0, p["govde_en"] - y_alt) / max(1.0, REF_Y1 - REF_Y0)
           noktalar = [(x * sx, y_alt + max(0.0, y - REF_Y0) * sy) for x, y in KABUK_REF]
           with BuildPart() as b:
               with BuildSketch():
                   Polygon(noktalar, align=None)
               extrude(amount=p["govde_kalinlik"])
           return b.part
       ```
     * Böylece ana gövde gerçek taramanın kavisli sırtına birebir oturur, `Y = 0..kilit_cikinti` bölgesi boş kaldığı için yan silindir gerçekten dışarı taşar!
   - SONRAKİ HER KATMAN: `with BuildPart() as b:` içinde MUTLAKA `add(parca)` ile önceki katmanların sonucunu alır ve SADECE kendi özelliğini ekler/çıkarır:
     * **Açık yarık / kanal kesimi (örn. sağdan `+X` yönünden giren disk yarığı):**
       Yarık üst kolun altında (`y_ust = p["govde_en"] - p["ust_kol_kalinlik"]`, `y_alt = y_ust - p["yarik_genislik"]`) yer alır; ASLA yarığın içine silindir koyma!
       `with Locations((p["govde_boy"] - p["yarik_derinlik"], y_alt, -1)): Box(p["yarik_derinlik"] + 5, p["yarik_genislik"], p["govde_kalinlik"] + 2, align=(Align.MIN, Align.MIN, Align.MIN), mode=Mode.SUBTRACT)`
       (İç yarık dibini yuvarlatmak için yarık dibine dikey `Cylinder(radius=p["yarik_genislik"]/2, height=p["govde_kalinlik"]+2, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)` da ekleyebilirsin!)
     * **Üst kol Z-yüksekliği kademesi (eğer üst kol ana gövdeden daha inceyse, örn. Z=6..25 mm):**
       Üst ve alt yüzeyden `Mode.SUBTRACT` ile simetrik kademe indir (`p["ust_kol_z_kalinlik"]`).
     * **Alt kenardan (`Y=0` yönüne, `-Y` dışına) taşan yatay silindirik kilit pimi / çıkıntı:**
       Silindir YARIĞIN İÇİNDE DEĞİL, `Y = 0 .. p["kilit_cikinti"]` arasında DIŞARIDA durmalıdır (`merkez_y = p["kilit_cikinti"] / 2`).
       ÖNEMLİ BUILD123D KURALI: ASLA `with Locations(...) * Rotation(...):` YAZMA (`TypeError` verir)! Döndürme için doğrudan `Cylinder(..., rotation=(90, 0, 0))` (Y ekseni için `(90, 0, 0)`, X ekseni için `(0, 90, 0)`) parametresini kullan:
       `with Locations((p["kilit_x"], p["kilit_cikinti"] / 2, p["govde_kalinlik"] / 2)): Cylinder(radius=p["kilit_cap"] / 2, height=p["kilit_cikinti"] + 6, rotation=(90, 0, 0), align=(Align.CENTER, Align.CENTER, Align.CENTER), mode=Mode.ADD)`
   - ASLA içi `pass` olan sahte/boş katman üretme! Tüm ölçüler `p["<id>"]` sözlüğünden gelsin.
"""


def _bos_katman_mi(kod: str) -> bool:
    temiz = [
        s.strip()
        for s in kod.splitlines()
        if s.strip() and not s.strip().startswith("#") and s.strip() != "pass"
    ]
    govde = " ".join(temiz)
    return not any(
        kelime in govde
        for kelime in ("Box", "Cylinder", "Extrude", "extrude", "fillet", "chamfer", "Hole", "Sphere", "Cone", "Polygon", "Rectangle", "Circle")
    )


def taslak_katmanlara_gecir(taslak: dict) -> dict:
    if taslak.get("katmanlar"):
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

    tarama_im = _gorsel_kucult(ozet_png)
    fotolar = _yuksek_cozunurluklu_fotolar_sec(proje_klasoru, en_cok=4)
    goruntuler = [tarama_im, *fotolar]

    baglam_metni, baglam_raporu = proje_ai_baglami_hazirla(
        proje_klasoru,
        tarama_klasoru,
        eksen_ozeti,
        katsayi,
        ekipmanlar,
        mevcut_taslak=None,
        foto_adedi=len(fotolar),
        cad_gorsel_var=False,
    )

    istek_metni = (
        "1. GÖRSEL: Temizlenmiş 3B taramanın 10 mm ızgaralı 4 açılı (Üst, İzometrik, Ön, Yan) görünümüdür.\n"
        + (f"SONRAKİ {len(fotolar)} GÖRSEL: Parçanın gerçek yüksek çözünürlüklü fotoğraflarıdır (ince kademe, pah, klips detayları için incele).\n" if fotolar else "")
        + f"\n{baglam_metni}\n"
    )
    if ek_not.strip():
        istek_metni += f"\nKULLANICI NOTU: {ek_not.strip()}\n"
    istek_metni += (
        "\nObjeyi ayrı mantıksal katmanlara bölerek (ör. 1. Ana Gövde, 2. Yarık / Kanal / Kesikler, "
        "3. Çıkıntı / Silindirik Pim / Kilit Gövdesi, 4. Delikler / Kademeli Yuvalar / Yuvarlatmalar) "
        "eksiksiz modelle. Sadece dış kutu üretme! Görsellerde gördüğün her çıkıntı, yarık, boşluk, pim "
        "ve delik için hem gerçek CAD katmanı hem de kullanıcının kumpasla ölçeceği bağımsız parametreleri oluştur."
    )

    cikti, model_adi = _gemini_cagir([istek_metni, *goruntuler], TaslakCiktisi, SISTEM_YONERGESI, 0.2)

    def _katmanlari_hazirla(kaynak_cikti: TaslakCiktisi) -> tuple[dict[str, float], list[dict]]:
        p_soz = {p.id: max(0.05, float(p.deger_mm)) for p in kaynak_cikti.parametreler}
        k_list = [
            {
                "id": k.id,
                "ad": k.ad,
                "aciklama": k.aciklama,
                "aktif": True,
                "kilitli": (i == 0),
                "kod": k.kod,
            }
            for i, k in enumerate(kaynak_cikti.katmanlar)
            if not _bos_katman_mi(k.kod)
        ]
        return p_soz, k_list

    def _calistir_ve_onar(kaynak_cikti: TaslakCiktisi, mevcut_onarim: int) -> tuple[TaslakCiktisi, dict[str, float], list[dict], dict, str, int]:
        p_soz, k_list = _katmanlari_hazirla(kaynak_cikti)
        aktif_model = model_adi
        son_cad = None
        for deneme in range(3):
            try:
                son_cad = katmanli_cad_uret(k_list, p_soz, cad_klasoru)
                break
            except RuntimeError as e:
                if deneme == 2:
                    raise RuntimeError(f"AI katmanları 3 denemede çalıştırılamadı: {e}")
                mevcut_onarim += 1
                duz_istek = (
                    f"Katmanlar çalıştırılırken şu hata oluştu:\n{e}\n\n"
                    f"PARÇA BAĞLAMI:\n{baglam_metni}\n\n"
                    f"PARAMETRELER: {json.dumps(p_soz, ensure_ascii=False)}\n"
                    f"KATMANLAR:\n{json.dumps(k_list, ensure_ascii=False, indent=2)}\n\n"
                    "Görseldeki parça geometrisini ve tüm katmanları koruyarak hatasız çalışacak şekilde düzelt."
                )
                kaynak_cikti, aktif_model = _gemini_cagir([duz_istek, tarama_im], TaslakCiktisi, SISTEM_YONERGESI, 0.1)
                p_soz, k_list = _katmanlari_hazirla(kaynak_cikti)
        assert son_cad is not None
        return kaynak_cikti, p_soz, k_list, son_cad, aktif_model, mevcut_onarim

    onarim_sayisi = 0
    cikti, param_sozluk, katmanlar, cad_sonuc, model_adi, onarim_sayisi = _calistir_ve_onar(cikti, onarim_sayisi)

    cad_4aci_yolu = cad_klasoru / "cad_4aci.png"
    stl_cok_acili_ozet_uret(cad_klasoru / cad_sonuc["stl_dosyasi"], cad_4aci_yolu)
    fark = cad_tarama_farki_hesapla(tarama_klasoru, cad_klasoru / cad_sonuc["stl_dosyasi"], katsayi)

    # Otomatik Kalite ve Eksik Özellik Denetimi:
    # Eğer AI sadece tek düz kutu ürettiyse (<= 1 katman veya <= 3 parametre) YA DA
    # taramayla ortalama fark > 3.5 mm çıktıysa, kendi ürettiği CAD'i (cad_4aci.png) ve
    # hedef taramayı yan yana gösterip 1 tur görsel iyileştirme yaptır!
    doluluk_yuzde = (eksen_ozeti.get("oyuk_analizi") or {}).get("ust_gorunum_doluluk_yuzde", 100.0)
    cok_basit_mi = (len(katmanlar) <= 1 or len(param_sozluk) <= 3) and (len(cikti.ozellikler) >= 2 or doluluk_yuzde < 86.0)
    sapma_yuksek_mi = bool(fark and fark.get("ortalama_mm", 0.0) > 3.5)

    if cok_basit_mi or sapma_yuksek_mi:
        try:
            iyilestirme_gorselleri = [tarama_im]
            if cad_4aci_yolu.is_file():
                iyilestirme_gorselleri.append(_gorsel_kucult(cad_4aci_yolu))
            iyilestirme_gorselleri.extend(fotolar[:2])
            sapma_aciklama = (
                f"Ortalama yüzey farkı {fark['ortalama_mm']} mm, en büyük (%98) {fark['en_buyuk_mm']} mm, "
                f"en çok sapan bölge: {fark['en_cok_sapan_bolge']}."
                if fark
                else "Model yalnızca basit dış kutu olarak üretilmiş."
            )
            iyilestirme_istegi = (
                "1. GÖRSEL: HEDEF TARAMA (gerçek fiziksel obje, 10 mm ızgaralı 4 açı).\n"
                "2. GÖRSEL: SENİN İLK ÜRETTİĞİN CAD TASLAĞI (10 mm ızgaralı 4 açı).\n"
                "SONRAKİ GÖRSELLER: Gerçek fotoğraflar.\n\n"
                f"KALİTE DENETİMİ BAŞARISIZ OLDU: {sapma_aciklama}\n"
                f"İlk taslağında yalnızca {len(katmanlar)} katman ve {len(param_sozluk)} parametre vardı, "
                f"oysa tespit edilen özellikler: {json.dumps(cikti.ozellikler, ensure_ascii=False)}.\n\n"
                f"{baglam_metni}\n\n"
                "GÖREVİN: 1. görseldeki gerçek geometri ile 2. görseldeki kendi taslağını karşılaştır!\n"
                "- Eksik olan tüm yarık/kanalları (Mode.SUBTRACT), dışa çıkan silindirik pim/kilit gövdelerini (`Cylinder(..., rotation=(90, 0, 0))`), "
                "eğimli/kavisli dış konturları (BuildSketch + Polygon / fillet) ve delikleri AYRI KATMANLAR olarak ekle.\n"
                "- Kullanıcının kumpasla tek tek ölçmesi gereken TÜM kritik ölçüleri (çaplar, çıkıntı uzunlukları, "
                "yarık/iki yüzey arası mesafe, et kalınlıkları, konumlar) bağımsız parametreler olarak oluştur."
            )
            yeni_cikti, yeni_model = _gemini_cagir(
                [iyilestirme_istegi, *iyilestirme_gorselleri], TaslakCiktisi, SISTEM_YONERGESI, 0.2
            )
            yeni_cikti, yeni_p, yeni_k, yeni_cad, yeni_model, onarim_sayisi = _calistir_ve_onar(
                yeni_cikti, onarim_sayisi
            )
            yeni_fark = cad_tarama_farki_hesapla(tarama_klasoru, cad_klasoru / yeni_cad["stl_dosyasi"], katsayi)
            # Yeni taslak daha zengin veya daha düşük sapmalıysa onu kabul et
            daha_iyi_mi = (
                (len(yeni_k) > len(katmanlar) or len(yeni_p) > len(param_sozluk))
                and (not fark or not yeni_fark or yeni_fark["ortalama_mm"] <= fark["ortalama_mm"] + 1.0)
            ) or (fark and yeni_fark and yeni_fark["ortalama_mm"] < fark["ortalama_mm"])
            if daha_iyi_mi:
                cikti, param_sozluk, katmanlar, cad_sonuc, model_adi, fark = (
                    yeni_cikti,
                    yeni_p,
                    yeni_k,
                    yeni_cad,
                    yeni_model,
                    yeni_fark,
                )
                stl_cok_acili_ozet_uret(cad_klasoru / cad_sonuc["stl_dosyasi"], cad_4aci_yolu)
            else:
                # Eski modeli geri yaz (cad_klasoru üzerine yazıldığı için)
                katmanli_cad_uret(katmanlar, param_sozluk, cad_klasoru)
                stl_cok_acili_ozet_uret(cad_klasoru / cad_sonuc["stl_dosyasi"], cad_4aci_yolu)
        except Exception:
            # İyileştirme başarısız olursa çalışan ilk modeli koru
            katmanli_cad_uret(katmanlar, param_sozluk, cad_klasoru)
            stl_cok_acili_ozet_uret(cad_klasoru / cad_sonuc["stl_dosyasi"], cad_4aci_yolu)

    return {
        "tarih": simdi_iso(),
        "saglayici": "gemini",
        "model": model_adi,
        "onarim_sayisi": onarim_sayisi,
        "denetim_turu": 0,
        "son_denetim": None,
        "eksen_ozeti": eksen_ozeti,
        "ai_baglam_ozeti": baglam_raporu,
        "parca_ozeti": cikti.parca_ozeti,
        "olcum_plani_ozeti": cikti.olcum_plani_ozeti,
        "olcum_bolgeleri": cikti.olcum_bolgeleri,
        "ozellikler": cikti.ozellikler,
        "parametreler": [
            {
                **p.model_dump(),
                "olcum_tipi": p.olcum_tipi if p.olcum_tipi in ("dis_cene", "ic_cene", "derinlik_cubugu") else "dis_cene",
                "tahmini_deger_mm": round(max(0.05, float(p.deger_mm)), 3),
                "deger_mm": round(max(0.05, float(p.deger_mm)), 3),
                "durum": "tahmin",
                "tur": 1,
            }
            for p in cikti.parametreler
        ],
        "varsayimlar": [{**v.model_dump(), "karar": "bekliyor"} for v in cikti.varsayimlar],
        "katmanlar": katmanlar,
        "cad_sonuc": cad_sonuc,
        "sapma": fark,
    }


def gemini_olculeri_denetle(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    taslak: dict,
    katsayi: Optional[float],
    ekipmanlar: Optional[list[str]] = None,
) -> dict:
    """
    Kullanıcı mevcut tüm kırmızı (tahmin) ölçüleri tamamladığında devreye girer:
    CAD modelini gerçek 3B taramayla bölgesel olarak karşılaştırır, hâlâ varsayım veya
    tahmin üzerine kurulu kalmış bir bölge (ör. ölçülmemiş kol Z kalınlığı, kavis, pim Z yüksekliği,
    et kalınlığı) olup olmadığını hesaplar ve gerekirse hedefli 2. tur ölçüleri ekler.
    """
    taslak = taslak_katmanlara_gecir(json.loads(json.dumps(taslak)))
    cad_klasoru = proje_klasoru / "cad"
    ozet_png = cad_klasoru / "tarama_4aci.png"
    cad_png = cad_klasoru / "cad_4aci.png"

    eksen_ozeti = cok_acili_ozet_uret(tarama_klasoru, katsayi, ozet_png)
    mevcut_stl = cad_klasoru / ((taslak.get("cad_sonuc") or {}).get("stl_dosyasi") or "taslak.stl")
    cad_gorsel_var = stl_cok_acili_ozet_uret(mevcut_stl, cad_png)
    guncel_sapma = cad_tarama_farki_hesapla(tarama_klasoru, mevcut_stl, katsayi)
    taslak["sapma"] = guncel_sapma

    tarama_im = _gorsel_kucult(ozet_png)
    goruntuler = [tarama_im]
    if cad_gorsel_var:
        goruntuler.append(_gorsel_kucult(cad_png))
    fotolar = _yuksek_cozunurluklu_fotolar_sec(proje_klasoru, en_cok=2)
    goruntuler.extend(fotolar)

    baglam_metni, baglam_raporu = proje_ai_baglami_hazirla(
        proje_klasoru,
        tarama_klasoru,
        eksen_ozeti,
        katsayi,
        ekipmanlar,
        mevcut_taslak=taslak,
        foto_adedi=len(fotolar),
        cad_gorsel_var=cad_gorsel_var,
    )

    denetim_turu = int(taslak.get("denetim_turu") or 0) + 1
    mevcut_paramlar = taslak.get("parametreler") or []
    mevcut_katmanlar = taslak.get("katmanlar") or []

    olculmus = [
        {"id": p["id"], "ad": p["ad"], "deger_mm": p["deger_mm"], "bolge": p.get("bolge", "")}
        for p in mevcut_paramlar
        if p.get("durum") == "olculdu"
    ]
    deneme_olanlar = [
        {"id": p["id"], "ad": p["ad"], "tahmini_mm": p["deger_mm"]}
        for p in mevcut_paramlar
        if p.get("durum") == "deneme"
    ]

    istek_metni = (
        "1. GÖRSEL: GERÇEK 3B TARAMA (10 mm ızgaralı 4 açı).\n"
        "2. GÖRSEL: KULLANICININ GİRDİĞİ ÖLÇÜLERLE ÜRETİLMİŞ MEVCUT CAD MODELİ (10 mm ızgaralı 4 açı).\n"
        "SONRAKİ GÖRSELLER: Parçanın gerçek fotoğrafları.\n\n"
        f"BU {denetim_turu}. BELİRSİZLİK VE TAHMİN DENETİMİ TURUDUR.\n"
        f"{baglam_metni}\n\n"
        f"KULLANICININ KESİN ÖLÇTÜĞÜ (YEŞİL — DEĞERLERİ KORUNACAK) PARAMETRELER:\n{json.dumps(olculmus, ensure_ascii=False, indent=2)}\n\n"
        f"KULLANICININ ÖLÇEMEDİĞİ (SARI — BASKIYLA DENENECEK) PARAMETRELER:\n{json.dumps(deneme_olanlar, ensure_ascii=False)}\n\n"
        f"BÖLGESEL CAD–TARAMA SAPMA DETAYI:\n{json.dumps(guncel_sapma, ensure_ascii=False, indent=2)}\n\n"
        f"MEVCUT KATMAN KODLARI:\n{json.dumps(mevcut_katmanlar, ensure_ascii=False, indent=2)}\n\n"
        "GÖREVİN (KENDİ KENDİNE SOR):\n"
        "1. Mevcut CAD modelinde hangi kısım hâlâ ölçülmemiş bir VARSAYIM veya TAHMİN üzerine kurulu? "
        "(Örn: üst kol Z kalınlığı, pim Z yüksekliği, arka et kalınlığı, pah/radyüs, yarık dip yuvarlatması veya bölgesel sapması > 2.2 mm olan bir bölge).\n"
        "2. Eğer taramayla CAD arasında belirgin bir geometrik fark veya henüz doğrulanmamış kritik bir ölçü varsa:\n"
        "   - `durum = 'ek_olcu_gerekli'` seç,\n"
        "   - Kullanıcının kumpasla gerçekten ölçebileceği en fazla 1 ila 3 adet YENİ hedefli parametre (`ek_parametreler`) tanımla ve bu parametreleri katman koduna bağla (`guncellenen_katmanlar` veya `eklenen_katmanlar`). Yeşil ölçülmüş parametre değerlerini ASLA bozma!\n"
        f"3. Eğer tüm kritik ölçüler zaten doğrulandıysa (veya denetim turu >= 2 olup ortalama sapma makulse ve yeni ölçülebilir fiziksel özellik kalmadıysa), gereksiz soru uydurma: `durum = 'tamamlandi'` ve `ek_parametreler = []` döndür."
    )

    denetim, _ = _gemini_cagir([istek_metni, *goruntuler], BelirsizlikDenetimCiktisi, SISTEM_YONERGESI, 0.2)

    guncel_paramlar = [dict(p) for p in mevcut_paramlar]
    mevcut_idler = {p["id"] for p in guncel_paramlar}
    eklenen_sayisi = 0

    if denetim.durum == "ek_olcu_gerekli" and denetim.ek_parametreler:
        for yp in denetim.ek_parametreler:
            if yp.id in mevcut_idler:
                continue
            guncel_paramlar.append(
                {
                    **yp.model_dump(),
                    "olcum_tipi": yp.olcum_tipi if yp.olcum_tipi in ("dis_cene", "ic_cene", "derinlik_cubugu") else "dis_cene",
                    "tahmini_deger_mm": round(max(0.05, float(yp.deger_mm)), 3),
                    "deger_mm": round(max(0.05, float(yp.deger_mm)), 3),
                    "durum": "tahmin",
                    "tur": denetim_turu + 1,
                }
            )
            mevcut_idler.add(yp.id)
            eklenen_sayisi += 1

    guncel_katmanlar = [dict(k) for k in mevcut_katmanlar]
    if eklenen_sayisi > 0 and (denetim.guncellenen_katmanlar or denetim.eklenen_katmanlar):
        g_harita = {k.id: k for k in denetim.guncellenen_katmanlar if not _bos_katman_mi(k.kod)}
        yeni_k_listesi = []
        for k in guncel_katmanlar:
            if k["id"] in g_harita:
                gk = g_harita[k["id"]]
                yeni_k_listesi.append({**k, "ad": gk.ad or k["ad"], "aciklama": gk.aciklama or k["aciklama"], "kod": gk.kod})
            else:
                yeni_k_listesi.append(k)
        for ek in denetim.eklenen_katmanlar:
            if not _bos_katman_mi(ek.kod):
                yeni_k_listesi.append({
                    "id": f"{ek.id}_{secrets.token_hex(2)}",
                    "ad": ek.ad,
                    "aciklama": ek.aciklama,
                    "aktif": True,
                    "kilitli": False,
                    "kod": ek.kod,
                })
        param_sozluk = {p["id"]: float(p["deger_mm"]) for p in guncel_paramlar}
        try:
            cad_sonuc = katmanli_cad_uret(yeni_k_listesi, param_sozluk, cad_klasoru)
            guncel_katmanlar = yeni_k_listesi
            taslak["cad_sonuc"] = cad_sonuc
            stl_cok_acili_ozet_uret(cad_klasoru / cad_sonuc["stl_dosyasi"], cad_png)
            taslak["sapma"] = cad_tarama_farki_hesapla(tarama_klasoru, cad_klasoru / cad_sonuc["stl_dosyasi"], katsayi)
        except RuntimeError:
            # Yeni katman kodu çalışmazsa çalışan önceki katmanları koru ama kullanıcıya özeti göster
            pass

    son_durum = "ek_olcu_gerekli" if eklenen_sayisi > 0 else "tamamlandi"
    taslak["denetim_turu"] = denetim_turu
    taslak["katmanlar"] = guncel_katmanlar
    taslak["parametreler"] = guncel_paramlar
    taslak["ai_baglam_ozeti"] = baglam_raporu
    taslak["son_denetim"] = {
        "tur": denetim_turu,
        "durum": son_durum,
        "ozet": denetim.denetim_ozeti,
        "supheli_bolgeler": denetim.supheli_bolgeler,
        "eklenen_olcu_sayisi": eklenen_sayisi,
        "tarih": simdi_iso(),
    }
    taslak["tarih"] = simdi_iso()
    return taslak


def gemini_katman_revize(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    taslak: dict,
    katsayi: Optional[float],
    duzeltme_istegi: str,
    hedef_katman_id: Optional[str] = None,
    ekipmanlar: Optional[list[str]] = None,
) -> dict:
    taslak = taslak_katmanlara_gecir(json.loads(json.dumps(taslak)))
    cad_klasoru = proje_klasoru / "cad"
    ozet_png = cad_klasoru / "tarama_4aci.png"
    cad_png = cad_klasoru / "cad_4aci.png"

    eksen_ozeti = cok_acili_ozet_uret(tarama_klasoru, katsayi, ozet_png)
    mevcut_stl = cad_klasoru / ((taslak.get("cad_sonuc") or {}).get("stl_dosyasi") or "taslak.stl")
    cad_gorsel_var = stl_cok_acili_ozet_uret(mevcut_stl, cad_png)

    tarama_im = _gorsel_kucult(ozet_png)
    goruntuler = [tarama_im]
    if cad_gorsel_var:
        goruntuler.append(_gorsel_kucult(cad_png))
    fotolar = _yuksek_cozunurluklu_fotolar_sec(proje_klasoru, en_cok=3)
    goruntuler.extend(fotolar)

    baglam_metni, baglam_raporu = proje_ai_baglami_hazirla(
        proje_klasoru,
        tarama_klasoru,
        eksen_ozeti,
        katsayi,
        ekipmanlar,
        mevcut_taslak=taslak,
        foto_adedi=len(fotolar),
        cad_gorsel_var=cad_gorsel_var,
    )

    mevcut_katmanlar = taslak["katmanlar"]
    mevcut_paramlar = taslak["parametreler"]

    olculmus_paramlar = {
        p["id"]: {"deger_mm": p["deger_mm"], "alet": p.get("kullanilan_alet", "kumpas")}
        for p in mevcut_paramlar
        if p.get("durum") == "olculdu"
    }
    deneme_paramlar = {
        p["id"]: p["deger_mm"]
        for p in mevcut_paramlar
        if p.get("durum") == "deneme"
    }
    tahmin_paramlar = {
        p["id"]: p["deger_mm"]
        for p in mevcut_paramlar
        if p.get("durum") not in ("olculdu", "deneme")
    }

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
        f"Kullanıcı özellikle '{hedef_katman_id}' katmanının düzeltilmesini istedi."
        if hedef_katman_id
        else "KILITLI_DOKUNMA katmanlarının kodunu DEĞİŞTİRME (`guncellenen_katmanlar` içine koyma). Ancak onların kullandığı KIRMIZI (tahmin) parametre değerleri yanlışsa `tahmin_duzeltmeleri` ile değerlerini düzeltebilirsin!"
    )

    gorsel_aciklama = [
        "1. GÖRSEL: HEDEF TARAMA (gerçek fiziksel parçanın 10 mm ızgaralı 4 açılı görüntüsü)."
    ]
    if cad_gorsel_var:
        gorsel_aciklama.append("2. GÖRSEL: MEVCUT CAD (şu anki üretilmiş CAD modelinin 10 mm ızgaralı 4 açılı görüntüsü).")
    if fotolar:
        gorsel_aciklama.append(f"SONRAKİ {len(fotolar)} GÖRSEL: Parçanın gerçek fotoğrafları.")

    istek_metni = (
        "\n".join(gorsel_aciklama)
        + f"\n\n{baglam_metni}\n\n"
        f"KULLANICININ DÜZELTME İSTEĞİ: {duzeltme_istegi.strip()}\n\n"
        f"KATMAN KURALI: {hedef_notu}\n"
        f"MEVCUT KATMANLAR:\n{json.dumps(katman_ozeti, ensure_ascii=False, indent=2)}\n\n"
        f"KESİN ÖLÇÜLMÜŞ (YEŞİL) PARAMETRELER — DEĞERLERİNE ASLA DOKUNMA:\n{json.dumps(olculmus_paramlar, ensure_ascii=False)}\n\n"
        f"ÖLÇÜLEMİYOR / BASKIYLA DENENECEK (SARI) PARAMETRELER (kullanıcı aletle ölçemedi, koru):\n{json.dumps(deneme_paramlar, ensure_ascii=False)}\n\n"
        f"HENÜZ TAHMİN (KIRMIZI) OLAN PARAMETRELER — GÖRSELDE VEYA OYUK TABLOSUNDA YANLIŞSA `tahmin_duzeltmeleri` İLE DÜZELT:\n"
        f"{json.dumps(tahmin_paramlar, ensure_ascii=False)}\n"
    )

    rev, model_adi = _gemini_cagir([istek_metni, *goruntuler], RevizyonCiktisi, SISTEM_YONERGESI, 0.2)

    # 1) YEŞİL ("olculdu") parametreleri Python düzeyinde KESİN KORU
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

    # 2) KİLİTLİ katmanların kodunu Python düzeyinde KESİN KORU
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
                    "kilitli": False,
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
            onceki_ozet = [{"id": k["id"], "ad": k["ad"], "kod": k["kod"]} for k in guncel_katmanlar[:-1]]
            duz_istek = (
                f"Son katman çalıştırılırken şu hatayı verdi:\n{e}\n\n"
                f"PARÇA BAĞLAMI:\n{baglam_metni}\n\n"
                f"ÖNCEKİ KATMANLAR (SALT OKUNUR):\n{json.dumps(onceki_ozet, ensure_ascii=False)}\n\n"
                f"PARAMETRELER: {json.dumps(param_sozluk, ensure_ascii=False)}\n"
                f"HATALI KATMAN KODU:\n```python\n{son_katman['kod']}\n```\n"
                "Görseldeki geometriye sadık kalarak bu katmanın `def adim(parca, p):` kodunu düzelt."
            )
            duz, model_adi = _gemini_cagir([duz_istek, tarama_im], KatmanDuzeltme, SISTEM_YONERGESI, 0.1)
            guncel_katmanlar[-1]["kod"] = duz.kod

    assert cad_sonuc is not None
    stl_cok_acili_ozet_uret(cad_klasoru / cad_sonuc["stl_dosyasi"], cad_png)
    fark = cad_tarama_farki_hesapla(tarama_klasoru, cad_klasoru / cad_sonuc["stl_dosyasi"], katsayi)

    ozet_not = rev.aciklama_notu
    if degisen_param_adlari:
        ozet_not += f" (Güncellenen tahminler: {', '.join(degisen_param_adlari)})"

    taslak["eksen_ozeti"] = eksen_ozeti
    taslak["ai_baglam_ozeti"] = baglam_raporu
    taslak["katmanlar"] = guncel_katmanlar
    taslak["parametreler"] = guncel_paramlar
    taslak["cad_sonuc"] = cad_sonuc
    taslak["sapma"] = fark
    taslak["tarih"] = simdi_iso()
    taslak["son_revizyon_notu"] = ozet_not
    return taslak
