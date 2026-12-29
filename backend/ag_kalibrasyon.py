"""
Parça Stüdyosu — Gerçek 3B Tarama Ağını Koruyan Kumpas Kalibrasyonu ve Yüksek Detaylı Baskı Motoru
(ag_kalibrasyon.py)

Mimari İlke:
  Apple Object Capture tarafından üretilen 80.000+ üçgenlik gerçek dokulu/renkli 3B tarama ağı
  ASLA çöpe atılıp kaba gri kutularla değiştirilmez! Bunun yerine:
  1. AI + 3B Geometri motoru, gerçek tarama ağı üzerinde kumpasla ölçülecek kritik yerleri planlar ve
     her ölçü için ağın gerçek yüzeylerine oturan paralel kumpas çenesi noktalarını (`P1 ↔ P2`,
     `temas_1`, `temas_2`, `eksen`) yakalar.
  2. Kullanıcı her kumpas ölçüsünü girdikçe gerçek dokulu OBJ ağı (`kalibre_<ad>.obj`),
     3-eksenli anizotropik ölçek + yerel pürüzsüz deformasyonla tüm kavislerini ve renk dokusunu
     koruyarak milimetrik olarak kalibre edilir.
  3. Tüm ilk ölçüler tamamlandığında sistem kalibre ağı gözden geçirip hâlâ tahmine dayanan
     ölçülmemiş bölgeler varsa yeni `P1 ↔ P2` doğrulama ölçüleri ister.
  4. Baskı aşamasında gerçek yüksek detaylı ağın açık alt tabanı (`Z=0`) otomatik kapatılarak
     su geçirmez (watertight) katı STL üretilir; yazıcı çekme/geçme toleransı ve bölgesel deneme
     parçası kesimi doğrudan bu gerçek yüksek detaylı ağ üzerinde çalışır.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import json
import secrets
import struct
from pathlib import Path
from typing import Any, Optional

import numpy as np
from pydantic import BaseModel, Field

from backend.ai_servis import _gemini_cagir, _gorsel_kucult, _yuksek_cozunurluklu_fotolar_sec, proje_ai_baglami_hazirla
from backend.geometri import _obj_ayristir, kaynak_obj_bul, taramayi_analiz_et_ve_temizle
from backend.goruntu_uret import cok_acili_ozet_uret
from backend.projeler import json_oku, json_yaz, simdi_iso
from backend.yuzey_onarim import (
    _ucgen_ve_kose_renklerini_oku,
    geometrik_kumpas_adaylarini_cikar,
    yuzey_onar_ve_tirasla,
)

KALIBRE_ONEK = "kalibre_"


# ---------------------------------------------------------------- İki Rollü AI Şemaları
class ZorunluMuhendislikOlcusu(BaseModel):
    oncelik_no: int = Field(description="Ölçüm sırası (1, 2, 3...)")
    ad: str = Field(description="Parçanın gerçek işlevine uygun net Türkçe ölçü adı (örn: Kilit Silindiri Dış Çapı, Disk Yarığı İç Açıklığı)")
    bolge: str = Field(description="Parçadaki işlevsel bölge adı (örn: Ana Gövde, Disk Yarığı, Kilit Silindiri, U-Kolu)")
    neden_gerekli: str = Field(description="Bu ölçünün parça uyumu/işlevi için neden kritik olduğu ve kumpasın nereyi tutacağı (1 cümle)")
    beklenen_kip: str = Field(description="'dis_cene' | 'ic_cene' | 'derinlik_cubugu'")


class ParcaUzmaniCiktisi(BaseModel):
    parca_kimligi: str = Field(description="Fotoğraflardan tanınan parçanın tam kimliği, türü ve çalışma şekli (Türkçe, 1-2 cümle)")
    ust_yuzey_duzlem_mi: bool = Field(description="Gerçek fotoğraflarda parçanın ana üst yüzeyi düz bir düzlem mi (kubbeli/küresel değilse True)")
    yan_duz_duvarlar: list[str] = Field(
        description="Gerçek fotoğraflarda düz duvar olan yan yönler (yalnızca '+X', '-X', '+Y', '-Y' arasından gerçekten düz olanlar; kavisli kenarları koyma)"
    )
    kagit_etek_tirasla: bool = Field(description="Alt/kenar konturda masa veya kâğıt çapağı temizlensin mi (genelde True)")
    zorunlu_olculer: list[ZorunluMuhendislikOlcusu] = Field(
        description="Gereksiz/saçma noktalar OLMADAN, bu parçayı hatasız üretmek için fiziksel kumpasla gerçekten ölçülmesi gereken 5 ila 9 kritik mühendislik ölçüsü"
    )


class EslestirilenKumpasOlcusu(BaseModel):
    id: str = Field(description="snake_case benzersiz anahtar (örn: toplam_boy_x, disk_yarigi_acikligi, kilit_silindiri_capi)")
    ad: str = Field(description="Kullanıcıya gösterilecek net Türkçe ölçü adı")
    bolge: str = Field(description="Parça bölgesi adı")
    aciklama: str = Field(description="Kumpasın gerçek parça üzerinde tam hangi iki yüzeyi ölçeceğinin net açıklaması")
    aday_kodu: str = Field(
        description="3B Geometri Motorunun doğruladığı aday tablosundaki TAM KOD (örn: 'ZARF_X', 'ZARF_Y', 'ZARF_Z', 'CIKINTI_1_CAP', 'CIKINTI_1_BOY', 'YARIK_1_GENISLIK', 'YARIK_1_DERINLIK', 'YARIK_1_KOL_KALINLIK', 'DELIK_1_CAP'). Yalnızca tabloda hiç karşılığı yoksa 'OZEL' yaz."
    )
    olcum_tipi: str = Field(description="'dis_cene' | 'ic_cene' | 'derinlik_cubugu'")
    eksen: str = Field(description="'X' | 'Y' | 'Z'")
    kapsam: str = Field(description="'tam' | 'yerel'")
    merkez_mm: list[float] = Field(description="Adayın [X, Y, Z] mm merkezi (yalnızca aday_kodu='OZEL' ise kullanılır, 3 sayı)")
    pencere_mm: list[float] = Field(description="Arama kutusu [dX, dY, dZ] mm (3 sayı)")
    olcum_yontemi: str = Field(description="Kullanıcının elindeki alete uygun kısa ölçüm tarifi")


class KumpasEslestirmeCiktisi(BaseModel):
    plan_ozeti: str = Field(description="Kaç bölgeden toplam kaç kritik mühendislik ölçüsü alınacağının özeti (1-2 cümle)")
    olculer: list[EslestirilenKumpasOlcusu] = Field(description="Eşleştirilmiş sıralı kumpas ölçüleri")


class PlanlananKumpasOlcusu(BaseModel):
    id: str = Field(description="snake_case benzersiz anahtar")
    ad: str = Field(description="Kısa, net Türkçe ölçü adı")
    bolge: str = Field(description="Parça bölgesi")
    aciklama: str = Field(description="Kumpas çenelerinin gerçek parça üzerinde tam nereye değeceğini anlatan net açıklama")
    olcum_tipi: str = Field(description="'dis_cene' | 'ic_cene' | 'derinlik_cubugu'")
    eksen: str = Field(description="'X' | 'Y' | 'Z'")
    kapsam: str = Field(description="'tam' | 'yerel'")
    merkez_mm: list[float] = Field(description="Yaklaşık [X, Y, Z] mm merkez koordinatı")
    pencere_mm: list[float] = Field(description="Arama kutusu [dX, dY, dZ] mm")
    olcum_yontemi: str = Field(description="Ölçüm tarifi")


class KumpasDenetimCiktisi(BaseModel):
    durum: str = Field(description="'ek_olcu_gerekli' | 'tamamlandi'")
    denetim_ozeti: str = Field(description="Ölçülen değerlerin ve kalan tahmini bölgelerin değerlendirmesi (Türkçe, 2-3 cümle)")
    supheli_bolgeler: list[str] = Field(description="Hâlâ tahmine veya doğrulanmamış ölçeğe dayanan bölgeler")
    ek_olculer: list[PlanlananKumpasOlcusu] = Field(
        description="Tahmini kalan yerleri doğrulamak için 1 ila 3 YENİ hedefli kumpas ölçüsü (her şey doğrulandıysa boş liste [])"
    )


ROL1_PARCA_UZMANI_YONERGESI = """
Sen kıdemli bir tersine mühendislik ve endüstriyel parça analistisin.
TEK GÖREVİN:
1. Çok açılı gerçek fotoğraflara ve parça adına/açıklamasına bakarak bu objenin NE OLDUĞUNU ve nasıl çalıştığını tespit etmek,
2. Gerçek fotoğrafları 3B tarama görseliyle kıyaslayıp hangi yüzeylerin aslında pürüzsüz düzlem olduğunu (ütülenmesi gerektiğini) ve kâğıt çapağı tıraşlaması gerekip gerekmediğini belirlemek,
3. Kullanıcıya ASLA rastgele kavis ortalarından veya gereksiz/tutulamaz yerlerden ölçü aldırmamak!
   Yalnızca bu parçanın gerçek işlevi için ZORUNLU olan ve gerçek bir kumpasla net tutulabilen mühendislik ölçülerini belirlemek.
   (Örneğin bir disk kilidiyse: Toplam Uzunluk, Toplam Genişlik, Gövde Kalınlığı, Disk Yarığı İç Açıklığı, Disk Yarığı Derinliği, Yan Kol Et Kalınlığı, Kilit Silindiri Dış Çapı, Kilit Silindiri Çıkıntı Boyu. Bir rulman yatağıysa: Dış Boy, En, Kalınlık, Rulman Yuvası İç Çapı, Basamak Derinliği vb.)
"""

ROL2_ESLESTIRICI_YONERGESI = """
Sen 3B metroloji ve geometrik özellik eşleştirme uzmanısın.
Sana:
1) Rol-1 Parça Uzmanının belirlediği parça kimliği ve ZORUNLU MÜHENDİSLİK ÖLÇÜLERİ listesi,
2) 3B Geometri Motorunun ağ üzerinden matematiksel olarak bulup doğruladığı `DOĞRULANMIŞ 3B GEOMETRİK ADAY TABLOSU` (`ZARF_X`, `ZARF_Y`, `ZARF_Z`, `CIKINTI_1_CAP`, `CIKINTI_1_BOY`, `YARIK_1_GENISLIK`, `YARIK_1_DERINLIK`, `YARIK_1_KOL_KALINLIK`, `DELIK_1_CAP` vb.)
verilir.

ALTIN KURAL:
- Hayali `(X, Y, Z)` koordinatı TAHMİN ETME! Tablodaki hazır doğrulanmış `aday_kodu` değerlerinden parçanın gerçek özelliğine karşılık geleni birebir seç!
  * Örneğin `CIKINTI_1_CAP` (~20 mm, X ekseni, parlak metalik çıkıntı) -> "Kilit Silindiri Dış Çapı" ile eşleştir!
  * `CIKINTI_1_BOY` (~10 mm, Y ekseni, omuzdan uca) -> "Kilit Silindiri Çıkıntı Uzunluğu" ile eşleştir!
  * `YARIK_1_GENISLIK` (`ic_cene`) -> "Disk Yarığı İç Açıklığı" ile eşleştir!
  * `YARIK_1_DERINLIK` (`derinlik_cubugu`) -> "Disk Yarığı Derinliği" ile eşleştir!
  * `YARIK_1_KOL_KALINLIK` (`dis_cene`) -> "U-Kolu Et Kalınlığı" ile eşleştir!
- Aynı `aday_kodu` değerini iki farklı ölçüde tekrarlama! Gereksiz veya tabloda olmayan rastgele kavis ölçüsü uydurma!
"""

KUMPAS_SISTEM_YONERGESI = ROL2_ESLESTIRICI_YONERGESI


# ---------------------------------------------------------------- OBB Çerçevesi ve Koordinat Dönüşümü
def _obb_cercevesi_hesapla(tarama_klasoru: Path) -> tuple[dict, dict, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Yüzeyi onarılmış ve kâğıt çapağı tıraşlanmış OBJ ağını (`onarilmis_<ad>.obj`) ve ortonormal OBB
    eksenlerini (`eksen_x`, `eksen_y`, `eksen_z`) döndürür.
    """
    analiz = taramayi_analiz_et_ve_temizle(tarama_klasoru)
    obb = analiz.get("obb_cerceve")
    if not obb:
        analiz = taramayi_analiz_et_ve_temizle(tarama_klasoru, zorla=True)
        obb = analiz["obb_cerceve"]

    onarim_meta = yuzey_onar_ve_tirasla(tarama_klasoru)
    onarilmis_yolu = tarama_klasoru / onarim_meta["onarilmis_obj"]
    aktif_yolu = onarilmis_yolu if onarilmis_yolu.is_file() else (tarama_klasoru / analiz["temiz_obj"])
    veri = _obj_ayristir(aktif_yolu)
    V = veri["V"]

    merkez = np.array(obb["merkez"], dtype=np.float64)
    ex = np.array(obb["eksen_x"], dtype=np.float64)
    ey = np.array(obb["eksen_y"], dtype=np.float64)
    ez = np.array(obb["eksen_z"], dtype=np.float64)
    R = np.vstack([ex, ey, ez])  # (3, 3)

    rel = (V - merkez) @ R.T  # (N, 3)
    min_uvw = rel.min(axis=0)
    uvw = rel - min_uvw  # (0..boy_br, 0..en_br, 0..yuk_br)
    return analiz, veri, merkez, R, min_uvw, uvw


def _uvw_den_dunyaya(uvw_nokta: np.ndarray, merkez: np.ndarray, R: np.ndarray, min_uvw: np.ndarray) -> list[float]:
    dunya = merkez + (uvw_nokta + min_uvw) @ R
    return [round(float(x), 6) for x in dunya]


# ---------------------------------------------------------------- Gerçek Ağ Üzerinde P1-P2 Kumpas Yakalayıcı
def ag_uzerinde_kumpas_cifti_bul(
    uvw_mm: np.ndarray,
    katsayi: float,
    merkez: np.ndarray,
    R: np.ndarray,
    min_uvw: np.ndarray,
    plan: dict,
) -> dict:
    """
    AI veya geometri tarafından tarif edilen bir kumpas ölçüsünü gerçek 3B ağ köşeleri üzerine
    oturtur; paralel kumpas çenelerinin değdiği gerçek yüzey noktalarını (`temas_1`, `temas_2`)
    ve eksene tam paralel düz ölçü çizgisini (`nokta_1`, `nokta_2`) üretir.
    """
    eksen_harf = (plan.get("eksen") or "X").upper()
    ax_i = {"X": 0, "Y": 1, "Z": 2}.get(eksen_harf, 0)
    diger = [i for i in (0, 1, 2) if i != ax_i]

    zarf_mm = uvw_mm.max(axis=0)
    kip = plan.get("olcum_tipi") if plan.get("olcum_tipi") in ("dis_cene", "ic_cene", "derinlik_cubugu") else "dis_cene"
    kapsam = plan.get("kapsam") or "yerel"

    m_ham = plan.get("merkez_mm") or []
    cx = float(m_ham[0]) if len(m_ham) > 0 else float(zarf_mm[0] * 0.5)
    cy = float(m_ham[1]) if len(m_ham) > 1 else float(zarf_mm[1] * 0.5)
    cz = float(m_ham[2]) if len(m_ham) > 2 else float(zarf_mm[2] * 0.5)
    hedef_m = np.array([
        np.clip(cx, 0.0, float(zarf_mm[0])),
        np.clip(cy, 0.0, float(zarf_mm[1])),
        np.clip(cz, 0.0, float(zarf_mm[2])),
    ])

    p_ham = plan.get("pencere_mm") or []
    wx = max(6.0, float(p_ham[0])) if len(p_ham) > 0 else float(zarf_mm[0] * 0.35)
    wy = max(6.0, float(p_ham[1])) if len(p_ham) > 1 else float(zarf_mm[1] * 0.35)
    wz = max(6.0, float(p_ham[2])) if len(p_ham) > 2 else float(zarf_mm[2] * 0.60)
    yari_p = np.array([wx * 0.5, wy * 0.5, wz * 0.5])

    if kapsam == "tam":
        aday_idx = np.arange(len(uvw_mm))
    else:
        # Ölçüm eksenine dik 2 eksende pencere içindeki köşeleri filtrele
        i1, i2 = diger[0], diger[1]
        mask = (
            (np.abs(uvw_mm[:, i1] - hedef_m[i1]) <= yari_p[i1])
            & (np.abs(uvw_mm[:, i2] - hedef_m[i2]) <= yari_p[i2])
        )
        # Ölçüm ekseninde de makul komşuluk (çok uzaktaki başka kolu yakalamasın)
        mask_dar = mask & (np.abs(uvw_mm[:, ax_i] - hedef_m[ax_i]) <= max(yari_p[ax_i] * 1.45, 12.0))
        if int(mask_dar.sum()) >= 30:
            aday_idx = np.where(mask_dar)[0]
        elif int(mask.sum()) >= 30:
            aday_idx = np.where(mask)[0]
        else:
            aday_idx = np.arange(len(uvw_mm))

    pts = uvw_mm[aday_idx]
    coord = pts[:, ax_i]

    if kip == "ic_cene":
        # İÇ ÇENE: İki karşıt iç duvar arasındaki GERÇEK BOŞLUĞU bul!
        # ÖNEMLİ: Fotogrametri ağı içi boş bir kabuk (shell) olduğu için Z yönünde dar kesit alınırsa
        # dolu gövdenin kabuk içi de boş sanılır! Bu yüzden X veya Y eksenindeki yarık/delik ölçülürken
        # Z ekseninin TAMAMI dahil edilir. AI eksen harfini yanlış tahmin ettiyse (ör. Y yerine Z dediyse)
        # diğer eksenlerde gerçek boşluk olup olmadığı da otomatik kontrol edilir!
        def _eksende_bosluk_ara(deneme_ax: int):
            z_tepe = max(2.0, float(np.percentile(uvw_mm[:, 2], 97)))
            if deneme_ax in (0, 1):
                yatay_diger = 1 - deneme_ax
                koridor_r = max(3.5, min(yari_p[yatay_diger] * 0.55, 9.5))
                km = np.abs(uvw_mm[:, yatay_diger] - hedef_m[yatay_diger]) <= koridor_r
            else:
                km = (
                    (np.abs(uvw_mm[:, 0] - hedef_m[0]) <= max(3.5, min(yari_p[0] * 0.55, 9.5)))
                    & (np.abs(uvw_mm[:, 1] - hedef_m[1]) <= max(3.5, min(yari_p[1] * 0.55, 9.5)))
                )
            ki = np.where(km)[0]
            if len(ki) < 25:
                return None
            kp = uvw_mm[ki]
            k_eks = kp[:, deneme_ax]
            c_min, c_max = float(k_eks.min()), float(k_eks.max())
            if (c_max - c_min) < 3.0:
                return None
            c_mer = float(np.clip(hedef_m[deneme_ax], c_min + 0.5, c_max - 0.5))
            adim_mm = 0.85
            nb = max(6, int(np.ceil((c_max - c_min) / adim_mm)))
            ken = np.linspace(c_min, c_max, nb + 1)
            bin_idx = np.clip(np.digitize(k_eks, ken) - 1, 0, nb - 1)
            if deneme_ax in (0, 1):
                # Yatay yarık/delikte düz tavan yüzeylerini (iri üçgenli ama Z'si yüksek!) boşluk sanmamak için
                # her dilimin Z_max değerine bak: gerçek yarık/delikte üst yüzey yoktur (Z_max < %38 Z_tepe)!
                bin_zmax = np.full(nb, -1.0, dtype=np.float64)
                np.maximum.at(bin_zmax, bin_idx, kp[:, 2])
                bos_mask = bin_zmax < (z_tepe * 0.38)
            else:
                hist = np.bincount(bin_idx, minlength=nb)
                bos_mask = hist <= 1
            bos_b = np.where(bos_mask)[0]
            if len(bos_b) == 0:
                return None
            gruplar: list[tuple[int, int]] = []
            b0 = b_son = int(bos_b[0])
            for b in bos_b[1:]:
                bi = int(b)
                if bi == b_son + 1:
                    b_son = bi
                else:
                    gruplar.append((b0, b_son))
                    b0 = b_son = bi
            gruplar.append((b0, b_son))
            en_iyi = None
            for g0, g1 in gruplar:
                if g0 == 0 or g1 == nb - 1:
                    continue
                g_sol = float(ken[g0])
                g_sag = float(ken[g1 + 1])
                gen = g_sag - g_sol
                if gen < 1.5 or gen > float(zarf_mm[deneme_ax]) * 0.75:
                    continue
                g_orta = 0.5 * (g_sol + g_sag)
                puan = -abs(g_orta - c_mer) * 1.5 + min(gen, 22.0) * 0.25
                if en_iyi is None or puan > en_iyi[0]:
                    en_iyi = (puan, g_orta, g_sol, g_sag, kp, k_eks)
            return en_iyi

        bulunan = _eksende_bosluk_ara(ax_i)
        if bulunan is None:
            for yedek_ax in [a for a in (1, 0, 2) if a != ax_i]:
                aday_bul = _eksende_bosluk_ara(yedek_ax)
                if aday_bul is not None and (bulunan is None or aday_bul[0] > bulunan[0]):
                    bulunan = aday_bul
                    ax_i = yedek_ax
                    eksen_harf = ("X", "Y", "Z")[ax_i]

        if bulunan is not None:
            _, c_merkez, g_sol, g_sag, k_pts, kc = bulunan
            z_ust_esik = max(2.0, float(np.percentile(uvw_mm[:, 2], 97))) * 0.45
            ust_mask = (
                (k_pts[:, 2] >= z_ust_esik)
                if ax_i in (0, 1) and int((k_pts[:, 2] >= z_ust_esik).sum()) >= 12
                else np.ones(len(k_pts), dtype=bool)
            )
            duvar_1_aday = np.where(ust_mask & (kc <= g_sol + 0.6) & (kc >= g_sol - 5.5))[0]
            duvar_2_aday = np.where(ust_mask & (kc >= g_sag - 0.6) & (kc <= g_sag + 5.5))[0]
            if len(duvar_1_aday) >= 1 and len(duvar_2_aday) >= 1:
                t1_mm = k_pts[duvar_1_aday[int(np.argmax(kc[duvar_1_aday]))]].copy()
                t2_mm = k_pts[duvar_2_aday[int(np.argmin(kc[duvar_2_aday]))]].copy()
            else:
                sol_aday = np.where(kc < c_merkez)[0]
                sag_aday = np.where(kc > c_merkez)[0]
                t1_mm = k_pts[sol_aday[int(np.argmax(kc[sol_aday]))]].copy()
                t2_mm = k_pts[sag_aday[int(np.argmin(kc[sag_aday]))]].copy()
        else:
            kip = "dis_cene"
            coord = pts[:, ax_i]

    if kip == "derinlik_cubugu":
        # DERİNLİK / ÇIKINTI: Seçili bölgedeki eksen yayılımı (dar pencere sadece tek dudağı yakaladıysa eksen boyunca genişlet)
        coord = pts[:, ax_i]
        u1_hedef = float(np.percentile(coord, 1.5))
        u2_hedef = float(np.percentile(coord, 98.5))
        if abs(u2_hedef - u1_hedef) < 4.5:
            diger = [i for i in (0, 1, 2) if i != ax_i]
            genis_m = (
                (np.abs(uvw_mm[:, diger[0]] - hedef_m[diger[0]]) <= max(yari_p[diger[0]], 10.0))
                & (np.abs(uvw_mm[:, diger[1]] - hedef_m[diger[1]]) <= max(yari_p[diger[1]], 10.0))
                & (np.abs(uvw_mm[:, ax_i] - hedef_m[ax_i]) <= max(yari_p[ax_i] * 2.4, float(zarf_mm[ax_i]) * 0.42))
            )
            if int(genis_m.sum()) >= 25:
                pts = uvw_mm[np.where(genis_m)[0]]
                coord = pts[:, ax_i]
                u1_hedef = float(np.percentile(coord, 1.5))
                u2_hedef = float(np.percentile(coord, 98.5))
        t1_mm = pts[int(np.argmin(np.abs(coord - u1_hedef)))].copy()
        t2_mm = pts[int(np.argmin(np.abs(coord - u2_hedef)))].copy()

    if kip == "dis_cene":
        # DIŞ ÇENE: Seçili bölgedeki iki paralel dış duvar (%0.5 ve %99.5 ile tekil toz köşesi elenir)
        if kapsam == "tam":
            t1_mm = pts[int(np.argmin(coord))].copy()
            t2_mm = pts[int(np.argmax(coord))].copy()
        else:
            u1_hedef = float(np.percentile(coord, 1.0))
            u2_hedef = float(np.percentile(coord, 99.0))
            t1_mm = pts[int(np.argmin(np.abs(coord - u1_hedef)))].copy()
            t2_mm = pts[int(np.argmin(np.abs(coord - u2_hedef)))].copy()

    # Sırala: t1 her zaman küçük koordinat, t2 büyük koordinat olsun
    if t1_mm[ax_i] > t2_mm[ax_i]:
        t1_mm, t2_mm = t2_mm, t1_mm

    idx1 = int(np.argmin(np.sum((uvw_mm - t1_mm) ** 2, axis=1)))
    idx2 = int(np.argmin(np.sum((uvw_mm - t2_mm) ** 2, axis=1)))
    t1_mm = uvw_mm[idx1].copy()
    t2_mm = uvw_mm[idx2].copy()
    dik_mesafe_mm = max(0.2, float(t2_mm[ax_i] - t1_mm[ax_i]))

    # Ölçü çizgisi (nokta_1 <-> nokta_2) TAM eksen doğrultusunda düz olsun!
    orta_mm = 0.5 * (t1_mm + t2_mm)
    # Çizgi karanlık gövde içine gömülmesin diye Z'de hafif üst yüzeye yakın dursun (Z ölçüsü hariç)
    cizgi_konum = orta_mm.copy()
    if ax_i != 2:
        cizgi_konum[2] = max(orta_mm[2], min(float(zarf_mm[2]) * 0.78, float(pts[:, 2].max()) + 1.5))

    p1_mm = cizgi_konum.copy()
    p2_mm = cizgi_konum.copy()
    p1_mm[ax_i] = t1_mm[ax_i]
    p2_mm[ax_i] = t2_mm[ax_i]

    inv_s = 1.0 / max(katsayi, 1e-6)
    eksen_dunya = [round(float(x), 6) for x in R[ax_i]]
    cene_dik_dunya = [round(float(x), 6) for x in R[2 if ax_i != 2 else 1]]

    return {
        "id": plan["id"],
        "ad": plan["ad"],
        "bolge": plan.get("bolge") or "Genel",
        "aciklama": plan["aciklama"],
        "olcum_tipi": kip,
        "eksen": eksen_harf,
        "kapsam": kapsam,
        "olcum_yontemi": plan.get("olcum_yontemi") or "Dijital kumpas",
        "merkez_mm": [round(float(x), 2) for x in orta_mm],
        "pencere_mm": [round(float(wx), 1), round(float(wy), 1), round(float(wz), 1)],
        "eksen_aralik_mm": [round(float(t1_mm[ax_i]), 3), round(float(t2_mm[ax_i]), 3)],
        "kose_1_idx": idx1,
        "kose_2_idx": idx2,
        "nokta_1": _uvw_den_dunyaya(p1_mm * inv_s, merkez, R, min_uvw),
        "nokta_2": _uvw_den_dunyaya(p2_mm * inv_s, merkez, R, min_uvw),
        "temas_1": _uvw_den_dunyaya(t1_mm * inv_s, merkez, R, min_uvw),
        "temas_2": _uvw_den_dunyaya(t2_mm * inv_s, merkez, R, min_uvw),
        "eksen_vektor": eksen_dunya,
        "cene_dik_vektor": cene_dik_dunya,
        "ham_mesafe": round(dik_mesafe_mm * inv_s, 6),
        "tahmini_mm": round(dik_mesafe_mm, 2),
        "deger_mm": round(dik_mesafe_mm, 2),
        "durum": "tahmin",
        "tur": int(plan.get("tur") or 1),
    }


def kullanici_iki_nokta_kumpas_eslestir(
    tarama_klasoru: Path, nokta_1: list[float], nokta_2: list[float]
) -> dict:
    """
    Kullanıcının 3B sahnede tıkladığı iki yüzey noktasını (aktif kalibre ağ veya temiz ağ üzerinde)
    temel ağ köşelerine (`kose_1_idx`, `kose_2_idx`) ve ortonormal kumpas eksenine kilitler.
    """
    analiz, veri, merkez, R, min_uvw, uvw_br = _obb_cercevesi_hesapla(tarama_klasoru)
    olcek = json_oku(tarama_klasoru / "olcek.json", None)
    s0 = float(olcek["olcek_katsayisi"]) if olcek and olcek.get("olcek_katsayisi") else 1.0

    # Ekranda kalibre_*.obj yüklüyse tıklanan dünya noktaları onun üzerindedir; aynı köşe dizisini oku
    mevcut_plan = json_oku(tarama_klasoru / "kumpas_plani.json", None) or {}
    kal_ad = mevcut_plan.get("kalibre_obj")
    aktif_V = veri["koseler"]
    if kal_ad and (tarama_klasoru / kal_ad).is_file():
        kal_veri = _obj_oku_tam(tarama_klasoru / kal_ad)
        if len(kal_veri["koseler"]) == len(aktif_V):
            aktif_V = kal_veri["koseler"]

    p1_d = np.array(nokta_1, dtype=np.float64)
    p2_d = np.array(nokta_2, dtype=np.float64)
    idx1 = int(np.argmin(np.sum((aktif_V - p1_d) ** 2, axis=1)))
    idx2 = int(np.argmin(np.sum((aktif_V - p2_d) ** 2, axis=1)))

    uvw_mm = uvw_br * s0
    u1_mm = uvw_mm[idx1].copy()
    u2_mm = uvw_mm[idx2].copy()
    fark_eks = np.abs(u2_mm - u1_mm)
    ax_i = int(np.argmax(fark_eks))
    if u1_mm[ax_i] > u2_mm[ax_i]:
        idx1, idx2 = idx2, idx1
        u1_mm, u2_mm = u2_mm, u1_mm

    eksen_harf = ("X", "Y", "Z")[ax_i]
    dik_mm = max(0.2, float(u2_mm[ax_i] - u1_mm[ax_i]))
    orta_mm = 0.5 * (u1_mm + u2_mm)
    c1_mm, c2_mm = orta_mm.copy(), orta_mm.copy()
    c1_mm[ax_i] = float(u1_mm[ax_i])
    c2_mm[ax_i] = float(u2_mm[ax_i])
    inv_s = 1.0 / max(s0, 1e-6)

    return {
        "eksen": eksen_harf,
        "kapsam": "yerel",
        "merkez_mm": [round(float(x), 2) for x in orta_mm],
        "pencere_mm": [
            round(max(16.0, float(fark_eks[0]) * 1.6), 1),
            round(max(16.0, float(fark_eks[1]) * 1.6), 1),
            round(max(16.0, float(fark_eks[2]) * 1.6), 1),
        ],
        "eksen_aralik_mm": [round(float(u1_mm[ax_i]), 3), round(float(u2_mm[ax_i]), 3)],
        "kose_1_idx": idx1,
        "kose_2_idx": idx2,
        "nokta_1": _uvw_den_dunyaya(c1_mm * inv_s, merkez, R, min_uvw),
        "nokta_2": _uvw_den_dunyaya(c2_mm * inv_s, merkez, R, min_uvw),
        "temas_1": _uvw_den_dunyaya(u1_mm * inv_s, merkez, R, min_uvw),
        "temas_2": _uvw_den_dunyaya(u2_mm * inv_s, merkez, R, min_uvw),
        "eksen_vektor": [round(float(x), 6) for x in R[ax_i]],
        "cene_dik_vektor": [round(float(x), 6) for x in R[2 if ax_i != 2 else 1]],
        "ham_mesafe": round(dik_mm * inv_s, 6),
        "tahmini_mm": round(dik_mm, 2),
    }


# ---------------------------------------------------------------- Dokulu 3B Ağı Kumpas Ölçülerine Göre Pürüzsüz Kalibre Etme
def _puruzsuz_pencere(degerler: np.ndarray, merkez_deger: float, yari_genislik: float) -> np.ndarray:
    """Merkezde 1.0, sınır dışında 0.0 olan türevlenebilir kosinüs çanı."""
    t = np.clip(np.abs(degerler - merkez_deger) / max(yari_genislik, 2.0), 0.0, 1.0)
    return 0.5 * (1.0 + np.cos(np.pi * t))


def kalibre_edilmis_ag_uret(tarama_klasoru: Path, kumpas_plani: dict) -> dict:
    """
    Onaylanmış (`olculdu`) kumpas ölçülerini kullanarak gerçek dokulu 3B tarama ağını
    (`temiz_<ad>.obj`) hiçbir üçgeni ve renk dokusunu kaybetmeden pürüzsüzce kalibre eder
    ve `kalibre_<ad>.obj` olarak yazar.
    """
    analiz, veri, merkez, R, min_uvw, uvw_br = _obb_cercevesi_hesapla(tarama_klasoru)
    olcek = json_oku(tarama_klasoru / "olcek.json", None)
    s0 = float(olcek["olcek_katsayisi"]) if olcek and olcek.get("olcek_katsayisi") else 1.0

    uvw_mm = uvw_br * s0
    ham_zarf_mm = np.maximum(uvw_mm.max(axis=0), 1e-3)

    olculer = kumpas_plani.get("olculer") or []

    # 1) 3 Ana eksende (X, Y, Z) tam dış zarf ölçüleriyle küresel anizotropik kalibrasyon
    eksen_olcekleri = np.array([1.0, 1.0, 1.0], dtype=np.float64)
    for o in olculer:
        if o.get("durum") != "olculdu" or o.get("kapsam") != "tam":
            continue
        ax_i = {"X": 0, "Y": 1, "Z": 2}.get((o.get("eksen") or "X").upper(), 0)
        hedef = float(o["deger_mm"])
        taban = float(o.get("tahmini_mm") or ham_zarf_mm[ax_i])
        if taban > 0.2 and hedef > 0.2:
            oran = np.clip(hedef / taban, 0.55, 1.80)
            eksen_olcekleri[ax_i] = oran

    kal_mm = uvw_mm * eksen_olcekleri

    # 2) Yerel özellik kalibrasyonu (yarık genişliği, pim çapı, kol kalınlığı vb.)
    # Üçgen katlanmasını önlemek için düzgün monoton `tanh` kaydırması + kosinüs bölge maskesi kullanılır
    for o in olculer:
        if o.get("durum") != "olculdu" or o.get("kapsam") == "tam":
            continue
        ax_i = {"X": 0, "Y": 1, "Z": 2}.get((o.get("eksen") or "X").upper(), 0)
        diger = [i for i in (0, 1, 2) if i != ax_i]
        aralik = o.get("eksen_aralik_mm") or [0.0, 0.0]
        u1 = float(aralik[0]) * eksen_olcekleri[ax_i]
        u2 = float(aralik[1]) * eksen_olcekleri[ax_i]
        mevcut_aciklik = max(0.3, abs(u2 - u1))
        hedef_aciklik = float(o["deger_mm"])
        fark = hedef_aciklik - mevcut_aciklik
        if abs(fark) < 0.03:
            continue

        # Güvenli deformasyon sınırı (Jakobiyen > 0.35 kalsın, hiçbir üçgen üst üste binmesin!)
        maks_fark = mevcut_aciklik * 0.55
        fark = float(np.clip(fark, -maks_fark, maks_fark))

        orta_u = 0.5 * (u1 + u2)
        yari_u = max(0.5 * mevcut_aciklik, 2.0)

        m_mm = np.array(o.get("merkez_mm") or [0.0, 0.0, 0.0], dtype=np.float64) * eksen_olcekleri
        p_mm = np.array(o.get("pencere_mm") or [25.0, 25.0, 25.0], dtype=np.float64) * eksen_olcekleri

        i1, i2 = diger[0], diger[1]
        agirlik_dik = _puruzsuz_pencere(kal_mm[:, i1], m_mm[i1], p_mm[i1] * 0.85) * _puruzsuz_pencere(
            kal_mm[:, i2], m_mm[i2], p_mm[i2] * 0.85
        )
        # Ölçülen bölgeden çok uzaktaki duvarlar etkilenmesin
        agirlik_eksen = _puruzsuz_pencere(kal_mm[:, ax_i], orta_u, yari_u * 3.2)
        ramp = np.tanh((kal_mm[:, ax_i] - orta_u) / yari_u) / max(float(np.tanh(1.0)), 1e-6)
        kal_mm[:, ax_i] = kal_mm[:, ax_i] + (0.5 * fark) * ramp * agirlik_dik * agirlik_eksen

    # 3) Güncel ağ üzerinde tüm ölçülerin yeni 3B kumpas noktalarını yeniden hesapla
    yeni_uvw_br = kal_mm / max(s0, 1e-6)
    yeni_V = merkez + (yeni_uvw_br + min_uvw) @ R

    kalibre_ad = f"{KALIBRE_ONEK}{kaynak_obj_bul(tarama_klasoru).name}"
    kalibre_yolu = tarama_klasoru / kalibre_ad
    _kalibre_obj_yaz(veri, yeni_V, kalibre_yolu)

    # Her ölçünün 3B sahnedeki kumpas çizgisini kalibre edilmiş yeni köşelere göre güncelle
    inv_s = 1.0 / max(s0, 1e-6)
    kal_zarf_vec = kal_mm.max(axis=0) - kal_mm.min(axis=0)
    for o in olculer:
        i1 = o.get("kose_1_idx")
        i2 = o.get("kose_2_idx")
        ax_i = {"X": 0, "Y": 1, "Z": 2}.get((o.get("eksen") or "X").upper(), 0)
        if isinstance(i1, int) and isinstance(i2, int) and 0 <= i1 < len(kal_mm) and 0 <= i2 < len(kal_mm):
            t1_mm = kal_mm[i1].copy()
            t2_mm = kal_mm[i2].copy()
            if t1_mm[ax_i] > t2_mm[ax_i]:
                t1_mm, t2_mm = t2_mm, t1_mm
            orta_mm = 0.5 * (t1_mm + t2_mm)
            cizgi_konum = orta_mm.copy()
            if ax_i != 2:
                cizgi_konum[2] = max(orta_mm[2], min(float(kal_zarf_vec[2]) * 0.78, max(t1_mm[2], t2_mm[2]) + 1.5))
            p1_mm = cizgi_konum.copy()
            p2_mm = cizgi_konum.copy()
            p1_mm[ax_i] = t1_mm[ax_i]
            p2_mm[ax_i] = t2_mm[ax_i]
            o["nokta_1"] = _uvw_den_dunyaya(p1_mm * inv_s, merkez, R, min_uvw)
            o["nokta_2"] = _uvw_den_dunyaya(p2_mm * inv_s, merkez, R, min_uvw)
            o["temas_1"] = _uvw_den_dunyaya(t1_mm * inv_s, merkez, R, min_uvw)
            o["temas_2"] = _uvw_den_dunyaya(t2_mm * inv_s, merkez, R, min_uvw)
            o["eksen_vektor"] = [round(float(x), 6) for x in R[ax_i]]
            o["cene_dik_vektor"] = [round(float(x), 6) for x in R[2 if ax_i != 2 else 1]]
            o["guncel_ag_mm"] = round(max(0.2, float(t2_mm[ax_i] - t1_mm[ax_i])), 2)
        else:
            guncel = ag_uzerinde_kumpas_cifti_bul(kal_mm, s0, merkez, R, min_uvw, o)
            o["nokta_1"] = guncel["nokta_1"]
            o["nokta_2"] = guncel["nokta_2"]
            o["temas_1"] = guncel["temas_1"]
            o["temas_2"] = guncel["temas_2"]
            o["kose_1_idx"] = guncel["kose_1_idx"]
            o["kose_2_idx"] = guncel["kose_2_idx"]
            o["guncel_ag_mm"] = round(float(o["deger_mm"]) if o.get("durum") == "olculdu" else guncel["tahmini_mm"], 2)

    kal_zarf = [round(float(x), 2) for x in (kal_mm.max(axis=0) - kal_mm.min(axis=0))]
    kumpas_plani["kalibre_obj"] = kalibre_ad
    kumpas_plani["kalibre_boyut_mm"] = kal_zarf
    kumpas_plani["eksen_olcek_oranlari"] = [round(float(x), 4) for x in eksen_olcekleri]
    kumpas_plani["guncelleme"] = simdi_iso()
    json_yaz(tarama_klasoru / "kumpas_plani.json", kumpas_plani)
    return kumpas_plani


def _kalibre_obj_yaz(veri: dict, yeni_V: np.ndarray, cikti_yolu: Path) -> None:
    """Orijinal UV dokusunu (`vt`), normalleri ve malzeme (`mtllib`/`usemtl`) yapısını %100 koruyarak OBJ yazar."""
    satirlar: list[str] = ["# Kumpas olculeriyle kalibre edilmis dokulu 3B parca agi"]
    if veri["mtllib"]:
        satirlar.append(veri["mtllib"])
    for vx, vy, vz in yeni_V:
        satirlar.append(f"v {vx:.6f} {vy:.6f} {vz:.6f}")
    satirlar.extend(veri["vt_satirlari"])
    satirlar.extend(veri["vn_satirlari"])

    son_mtl: Optional[str] = None
    for mtl, koseler in veri["ucgenler"]:
        if mtl and mtl != son_mtl:
            satirlar.append(mtl)
            son_mtl = mtl
        parcalar = []
        for vi, vti, vni in koseler:
            s_vi = str(vi + 1)
            s_vti = str(vti + 1) if vti is not None else ""
            s_vni = str(vni + 1) if vni is not None else ""
            if s_vni:
                parcalar.append(f"{s_vi}/{s_vti}/{s_vni}")
            elif s_vti:
                parcalar.append(f"{s_vi}/{s_vti}")
            else:
                parcalar.append(s_vi)
        satirlar.append("f " + " ".join(parcalar))
    cikti_yolu.write_text("\n".join(satirlar) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- AI Planlama ve Belirsizlik Denetimi
def _adaydan_olcu_kaydi_uret(
    aday: dict,
    uvw_mm: np.ndarray,
    katsayi: float,
    merkez: np.ndarray,
    R: np.ndarray,
    min_uvw: np.ndarray,
    oid: str,
    ad: str,
    bolge: str,
    aciklama: str,
    olcum_yontemi: str,
) -> dict:
    """Doğrulanmış geometrik adayın tam köşe indekslerinden (`kose_1_idx`, `kose_2_idx`) 3B kumpas kaydı üretir."""
    idx1, idx2 = int(aday["kose_1_idx"]), int(aday["kose_2_idx"])
    eksen_harf = aday["eksen"]
    ax_i = {"X": 0, "Y": 1, "Z": 2}[eksen_harf]
    t1_mm = uvw_mm[idx1].copy()
    t2_mm = uvw_mm[idx2].copy()
    if t1_mm[ax_i] > t2_mm[ax_i]:
        idx1, idx2 = idx2, idx1
        t1_mm, t2_mm = t2_mm, t1_mm

    dik_mm = max(0.2, float(t2_mm[ax_i] - t1_mm[ax_i]))
    zarf_z = float(uvw_mm[:, 2].max() - uvw_mm[:, 2].min())
    orta_mm = 0.5 * (t1_mm + t2_mm)
    cizgi_konum = orta_mm.copy()
    if ax_i != 2:
        cizgi_konum[2] = max(orta_mm[2], min(zarf_z * 0.82, max(float(t1_mm[2]), float(t2_mm[2])) + 1.2))
    p1_mm, p2_mm = cizgi_konum.copy(), cizgi_konum.copy()
    p1_mm[ax_i], p2_mm[ax_i] = float(t1_mm[ax_i]), float(t2_mm[ax_i])
    inv_s = 1.0 / max(katsayi, 1e-6)

    return {
        "id": oid,
        "aday_kodu": aday["kod"],
        "ad": ad,
        "bolge": bolge,
        "aciklama": aciklama,
        "olcum_tipi": aday["olcum_tipi"],
        "eksen": eksen_harf,
        "kapsam": aday["kapsam"],
        "olcum_yontemi": olcum_yontemi or "Dijital kumpas",
        "merkez_mm": aday["merkez_mm"],
        "pencere_mm": aday["pencere_mm"],
        "eksen_aralik_mm": [round(float(t1_mm[ax_i]), 3), round(float(t2_mm[ax_i]), 3)],
        "kose_1_idx": idx1,
        "kose_2_idx": idx2,
        "nokta_1": _uvw_den_dunyaya(p1_mm * inv_s, merkez, R, min_uvw),
        "nokta_2": _uvw_den_dunyaya(p2_mm * inv_s, merkez, R, min_uvw),
        "temas_1": _uvw_den_dunyaya(t1_mm * inv_s, merkez, R, min_uvw),
        "temas_2": _uvw_den_dunyaya(t2_mm * inv_s, merkez, R, min_uvw),
        "eksen_vektor": [round(float(x), 6) for x in R[ax_i]],
        "cene_dik_vektor": [round(float(x), 6) for x in R[2 if ax_i != 2 else 1]],
        "ham_mesafe": round(dik_mm * inv_s, 6),
        "tahmini_mm": round(dik_mm, 2),
        "deger_mm": round(dik_mm, 2),
        "durum": "tahmin",
        "tur": 1,
    }


def ai_kumpas_plani_olustur(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    ek_not: str = "",
    ekipmanlar: Optional[list[str]] = None,
) -> dict:
    """
    İki Rollü AI + Çok Açılı Fotoğraf Yüzey Restorasyonu + Deterministik 3B Özellik Kilitleme:
      1) Rol 1 (Parça Uzmanı): 6 farklı açıdan gerçek fotoğrafları ve 3B taramayı inceleyerek parçanın ne
         olduğunu, hangi yüzeylerin düzlem olarak ütüleneceğini ve yalnızca gerçekten gerekli mühendislik
         ölçülerini belirler.
      2) Yüzey Restorasyon Motoru: Rol 1'in reçetesiyle kâğıt çapağını tıraşlar, yüzey dalgalarını giderir ve
         düz yüzeyleri ütüleyip renkli `onarilmis_<ad>.obj` üretir; üzerinde doğrulanmış 3B geometrik adayları çıkarır.
      3) Rol 2 (Geometrik Eşleştirici): Zorunlu mühendislik ölçülerini doğrulanmış 3B aday kodlarına
         (`ZARF_*`, `CIKINTI_*`, `YARIK_*`, `DELIK_*`) birebir kilitler (sıfır yanlış koordinat!).
    """
    olcek = json_oku(tarama_klasoru / "olcek.json", None)
    if not olcek or olcek.get("durum") != "olculdu" or not olcek.get("olcek_katsayisi"):
        raise RuntimeError("Kumpas ölçüm planı için önce ana referans ölçeğini (A ↔ B) kaydedip onaylayın.")
    katsayi = float(olcek["olcek_katsayisi"])

    cad_klasoru = proje_klasoru / "cad"
    cad_klasoru.mkdir(parents=True, exist_ok=True)
    ozet_png = cad_klasoru / "tarama_4aci.png"
    eksen_ozeti = cok_acili_ozet_uret(tarama_klasoru, katsayi, ozet_png)

    tarama_im = _gorsel_kucult(ozet_png)
    # Çok açılı gerçek fotoğraflar (6 farklı açıdan yüksek çözünürlüklü örnek)
    fotolar = _yuksek_cozunurluklu_fotolar_sec(proje_klasoru, en_cok=6)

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

    # ---------------- ROL 1: Parça Tanıma, Yüzey Reçetesi ve Zorunlu Ölçü Listesi ----------------
    rol1_istek = (
        "1. GÖRSEL: 3B taramanın 10 mm cetvelli 4 açılı (`X: 0..boy, Y: 0..en, Z: 0..kalinlik`) görünümü.\n"
        + (f"SONRAKİ {len(fotolar)} GÖRSEL: Parçanın farklı açılardan çekilmiş gerçek fotoğrafları.\n" if fotolar else "")
        + f"\n{baglam_metni}\n"
        + (f"\nKULLANICI İPUCU: {ek_not.strip()}\n" if ek_not.strip() else "")
        + "\nGerçek fotoğraflara bakarak:\n"
        "1) Bu parçanın tam olarak ne olduğunu ve işlevini yaz,\n"
        "2) Fotoğraflarda düz olan yüzeyleri (`ust_yuzey_duzlem_mi`, `yan_duz_duvarlar`) ve kâğıt çapağı temizliğini belirle,\n"
        "3) Gereksiz/saçma yerlerden ölçü istemeden YALNIZCA bu parçayı hatasız üretmek için zorunlu olan fiziksel kumpas ölçülerini çıkar."
    )
    uzman_cikti, model_adi = _gemini_cagir([rol1_istek, tarama_im, *fotolar], ParcaUzmaniCiktisi, ROL1_PARCA_UZMANI_YONERGESI, 0.15)

    # Rol 1'in yüzey reçetesini uygulayarak ağ yüzeyini onar ve çapakları tıraşla
    # Not: +Z üst düzlem ütüleyici zaten yalnızca matematiksel düzlem varsa devreye girdiği için açık tutulur
    gecerli_yanlar = [y for y in uzman_cikti.yan_duz_duvarlar if y in {"+X", "-X", "+Y", "-Y"}]
    recete = {
        "ust_yuzey_duzlem_mi": True,
        "yan_duz_duvarlar": gecerli_yanlar if gecerli_yanlar else None,
        "kagit_etek_tirasla": True,
        "puruz_giderme_turu": 22,
    }
    onarim_meta = yuzey_onar_ve_tirasla(tarama_klasoru, recete=recete, zorla=True)

    # Onarılmış ağ üzerinden doğrulanmış 3B geometrik adayları çıkar
    _, veri, merkez, R, min_uvw, uvw_br = _obb_cercevesi_hesapla(tarama_klasoru)
    uvw_mm = uvw_br * katsayi
    _, v_rgb = _ucgen_ve_kose_renklerini_oku(veri, tarama_klasoru)
    adaylar = geometrik_kumpas_adaylarini_cikar(uvw_mm, v_rgb)
    aday_harita = {a["kod"]: a for a in adaylar}

    aday_tablo_metni = json.dumps(
        [
            {
                "aday_kodu": a["kod"],
                "tur": a["tur"],
                "onerilen_kip": a["olcum_tipi"],
                "eksen": a["eksen"],
                "agdaki_olcu_mm": a["tahmini_mm"],
                "eksen_araligi_mm": a["eksen_aralik_mm"],
                "merkez_mm": a["merkez_mm"],
                "geometrik_aciklama": a["aciklama"],
            }
            for a in adaylar
        ],
        ensure_ascii=False,
        indent=2,
    )
    zorunlu_liste_metni = json.dumps([z.model_dump() for z in uzman_cikti.zorunlu_olculer], ensure_ascii=False, indent=2)

    # ---------------- ROL 2: Doğrulanmış 3B Geometrik Adaylara Kilitleme ----------------
    rol2_istek = (
        f"PARÇA KİMLİĞİ (Rol-1 Uzman Tespiti): {uzman_cikti.parca_kimligi}\n\n"
        f"ROL-1 TARAFINDAN BELİRLENEN ZORUNLU MÜHENDİSLİK ÖLÇÜLERİ:\n{zorunlu_liste_metni}\n\n"
        f"3B GEOMETRİ MOTORUNUN AĞ ÜZERİNDE DOĞRULADIĞI ADAY TABLOSU:\n{aday_tablo_metni}\n\n"
        f"KULLANICININ ELİNDEKİ ÖLÇÜM ALETLERİ: {', '.join(ekipmanlar or ['Dijital kumpas', 'Cetvel'])}\n\n"
        "Yukarıdaki zorunlu mühendislik ölçülerini `DOĞRULANMIŞ ADAY TABLOSU`ndaki `aday_kodu` değerleriyle birebir eşleştir. "
        "İlk 3 ölçü `ZARF_X`, `ZARF_Y`, `ZARF_Z` olsun; ardından tabloda bulunan silindir çıkıntısı çap/boy, yarık iç açıklığı, "
        "yarık derinliği, yan kol et kalınlığı ve delik adaylarını parçanın gerçek terminolojisiyle (ör. 'Kilit Silindiri Dış Çapı', "
        "'Disk Yarığı İç Açıklığı', 'Disk Yarığı Derinliği') adlandırarak eksiksiz eşleştir."
    )
    eslestirme_gorseller = [tarama_im, *fotolar[:2]]
    eslesme_cikti, _ = _gemini_cagir([rol2_istek, *eslestirme_gorseller], KumpasEslestirmeCiktisi, ROL2_ESLESTIRICI_YONERGESI, 0.1)

    yakalanan_olculer: list[dict] = []
    gorulen_idler: set[str] = set()
    kullanilan_adaylar: set[str] = set()

    for p in eslesme_cikti.olculer:
        oid = p.id.strip() or f"olcu_{len(yakalanan_olculer)+1}"
        if oid in gorulen_idler:
            oid = f"{oid}_{len(yakalanan_olculer)+1}"
        kod = (p.aday_kodu or "").strip().upper()
        if kod in aday_harita:
            if kod in kullanilan_adaylar:
                continue
            kullanilan_adaylar.add(kod)
            gorulen_idler.add(oid)
            yakalanan_olculer.append(
                _adaydan_olcu_kaydi_uret(
                    aday_harita[kod],
                    uvw_mm,
                    katsayi,
                    merkez,
                    R,
                    min_uvw,
                    oid=oid,
                    ad=p.ad.strip(),
                    bolge=p.bolge.strip(),
                    aciklama=p.aciklama.strip(),
                    olcum_yontemi=p.olcum_yontemi.strip(),
                )
            )
        else:
            gorulen_idler.add(oid)
            veri_p = p.model_dump()
            veri_p["id"] = oid
            veri_p["tur"] = 1
            yakalanan_olculer.append(ag_uzerinde_kumpas_cifti_bul(uvw_mm, katsayi, merkez, R, min_uvw, veri_p))

    # Doğrulanmış geometrik adaylardan yüksek önem taşıyıp AI'ın atladığı varsa otomatik ekle
    for a in adaylar:
        if a["kod"] not in kullanilan_adaylar and a["tur"] in {"dis_zarf", "silindir_cap", "silindir_boy", "yarik_genislik", "yarik_derinlik"}:
            oid = a["kod"].lower()
            if oid in gorulen_idler:
                oid = f"{oid}_{len(yakalanan_olculer)+1}"
            gorulen_idler.add(oid)
            varsayilan_ad = a["varsayilan_ad"]
            varsayilan_bolge = a["bolge"]
            # Eşleşen silindir çapı adlandırılmışsa (ör. "Kilit Silindiri Dış Çapı"), boyunu da aynı isimle adlandır
            if a["kod"].endswith("_BOY"):
                cap_kodu = a["kod"][:-4] + "_CAP"
                es_cap = next((x for x in yakalanan_olculer if x.get("aday_kodu") == cap_kodu), None)
                if es_cap:
                    kok_isim = es_cap["ad"].replace("Dış Çapı", "").replace("Çapı", "").strip()
                    if kok_isim:
                        varsayilan_ad = f"{kok_isim} Çıkıntı Uzunluğu"
                        varsayilan_bolge = es_cap["bolge"]
            yakalanan_olculer.append(
                _adaydan_olcu_kaydi_uret(
                    a,
                    uvw_mm,
                    katsayi,
                    merkez,
                    R,
                    min_uvw,
                    oid=oid,
                    ad=varsayilan_ad,
                    bolge=varsayilan_bolge,
                    aciklama=a["aciklama"],
                    olcum_yontemi="Dijital kumpas",
                )
            )

    plan_kaydi = {
        "tarih": simdi_iso(),
        "model": model_adi,
        "parca_ozeti": uzman_cikti.parca_kimligi,
        "plan_ozeti": eslesme_cikti.plan_ozeti,
        "yuzey_onarim": {
            "utulenen_duzlemler": onarim_meta.get("utulenen_duzlemler", []),
            "silinen_capak_ucgen": onarim_meta.get("silinen_capak_ucgen", 0),
        },
        "ai_baglam_ozeti": baglam_raporu,
        "denetim_turu": 0,
        "son_denetim": None,
        "olculer": yakalanan_olculer,
    }
    return kalibre_edilmis_ag_uret(tarama_klasoru, plan_kaydi)


def ai_kumpas_belirsizlik_denetle(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    ekipmanlar: Optional[list[str]] = None,
) -> dict:
    """
    Tüm ilk kumpas ölçüleri tamamlandıktan sonra sistemi tekrar gözden geçirir:
    - Eksenler arası perspektif esneme farkını (`eksen_olcek_oranlari`) ve henüz doğrudan
      kumpas değmemiş bölgeleri hesaplar,
    - Tahmini kalmış bölge varsa gerçek ağ üzerine yeni `P1 ↔ P2` kumpas noktaları yerleştirir.
    """
    plan = json_oku(tarama_klasoru / "kumpas_plani.json", None)
    if not plan:
        raise RuntimeError("Önce kumpas ölçüm planını oluşturun.")
    olcek = json_oku(tarama_klasoru / "olcek.json", None)
    katsayi = float(olcek["olcek_katsayisi"]) if olcek and olcek.get("olcek_katsayisi") else 1.0

    ozet_png = proje_klasoru / "cad" / "tarama_4aci.png"
    eksen_ozeti = cok_acili_ozet_uret(tarama_klasoru, katsayi, ozet_png)
    tarama_im = _gorsel_kucult(ozet_png)
    fotolar = _yuksek_cozunurluklu_fotolar_sec(proje_klasoru, en_cok=2)

    denetim_turu = int(plan.get("denetim_turu") or 0) + 1
    mevcut_olculer = plan.get("olculer") or []
    oranlar = plan.get("eksen_olcek_oranlari") or [1.0, 1.0, 1.0]
    anizotropi_yuzde = round((max(oranlar) - min(oranlar)) * 100.0, 1)

    olculen_ozet = [
        {
            "id": o["id"],
            "ad": o["ad"],
            "bolge": o.get("bolge"),
            "eksen": o.get("eksen"),
            "tarama_ilk_mm": o.get("tahmini_mm"),
            "kullanici_kesin_mm": o.get("deger_mm"),
            "durum": o.get("durum"),
        }
        for o in mevcut_olculer
    ]

    baglam_metni, _ = proje_ai_baglami_hazirla(
        proje_klasoru, tarama_klasoru, eksen_ozeti, katsayi, ekipmanlar, foto_adedi=len(fotolar)
    )

    istek = (
        f"BU {denetim_turu}. ÖLÇÜ VE BELİRSİZLİK GÖZDEN GEÇİRME TURUDUR.\n"
        f"{baglam_metni}\n\n"
        f"EKSEN KALİBRASYON ORANLARI (X, Y, Z): {oranlar} (eksenler arası perspektif sapması: %{anizotropi_yuzde}).\n"
        f"ŞU ANA KADAR TAMAMLANAN ÖLÇÜLER:\n{json.dumps(olculen_ozet, ensure_ascii=False, indent=2)}\n\n"
        "KENDİNE SOR:\n"
        "1. Parçanın görsellerine ve ölçü listesine baktığında hangi bölge, et kalınlığı, çıkıntı konumu, "
        "alt/üst kol farkı veya iç boşluk hâlâ kumpasla doğrulanmamış bir TAHMİN üzerine kurulu?\n"
        "2. Özellikle tarama_ilk_mm ile kullanici_kesin_mm arasında fark çıkan bölgenin komşuluğunda kontrol edilmesi gereken ek bir ölçü var mı?\n"
        "3. Eğer doğrulanması gereken tahmini bir bölge varsa `durum='ek_olcu_gerekli'` seç ve en fazla 1–3 adet YENİ hedefli kumpas ölçüsü (`ek_olculer`) ver.\n"
        f"4. Eğer tüm kritik fiziksel bölgeler doğrulandıysa (veya denetim_turu >= 2 olup ölçülebilir yeni detay kalmadıysa) `durum='tamamlandi'` ve `ek_olculer=[]` döndür."
    )

    denetim, _ = _gemini_cagir([istek, tarama_im, *fotolar], KumpasDenetimCiktisi, KUMPAS_SISTEM_YONERGESI, 0.2)

    _, _, merkez, R, min_uvw, uvw_br = _obb_cercevesi_hesapla(tarama_klasoru)
    uvw_mm = uvw_br * katsayi
    mevcut_idler = {o["id"] for o in mevcut_olculer}
    eklenen = 0

    if denetim.durum == "ek_olcu_gerekli" and denetim.ek_olculer:
        for yo in denetim.ek_olculer:
            oid = yo.id.strip() or f"denetim_olcu_{secrets.token_hex(2)}"
            if oid in mevcut_idler:
                continue
            veri_p = yo.model_dump()
            veri_p["id"] = oid
            veri_p["tur"] = denetim_turu + 1
            yakalanan = ag_uzerinde_kumpas_cifti_bul(uvw_mm, katsayi, merkez, R, min_uvw, veri_p)
            mevcut_olculer.append(yakalanan)
            mevcut_idler.add(oid)
            eklenen += 1

    plan["denetim_turu"] = denetim_turu
    plan["son_denetim"] = {
        "tur": denetim_turu,
        "durum": "ek_olcu_gerekli" if eklenen > 0 else "tamamlandi",
        "ozet": denetim.denetim_ozeti,
        "supheli_bolgeler": denetim.supheli_bolgeler,
        "eklenen_olcu_sayisi": eklenen,
        "tarih": simdi_iso(),
    }
    return kalibre_edilmis_ag_uret(tarama_klasoru, plan)


# ---------------------------------------------------------------- Su Geçirmez (Watertight) Yüksek Detaylı Baskı STL Motoru
def _kulak_kesme_ucgenle(noktalar_2b: np.ndarray, indisler: list[int]) -> list[tuple[int, int, int]]:
    """2B kapalı sınır poligonunu (konkav dahil) saf NumPy kulak-kesme (ear-clipping) ile üçgenler."""
    n = len(indisler)
    if n < 3:
        return []
    if n == 3:
        return [(indisler[0], indisler[1], indisler[2])]

    pts = noktalar_2b[indisler]
    # İmzalı alan -> saat yönünün tersi (CCW) sıraya getir
    alan2 = float(np.sum(pts[:, 0] * np.roll(pts[:, 1], -1) - np.roll(pts[:, 0], -1) * pts[:, 1]))
    kalan = list(indisler) if alan2 >= 0 else list(reversed(indisler))
    ters_cevrildi = alan2 < 0

    ucgenler: list[tuple[int, int, int]] = []
    emniyet = len(kalan) * len(kalan) + 20
    i = 0
    while len(kalan) > 3 and emniyet > 0:
        emniyet -= 1
        m = len(kalan)
        ia, ib, ic = kalan[(i - 1) % m], kalan[i % m], kalan[(i + 1) % m]
        pa, pb, pc = noktalar_2b[ia], noktalar_2b[ib], noktalar_2b[ic]
        capraz = float((pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]))
        if capraz > 1e-9:
            # Başka hiçbir köşe (pa, pb, pc) üçgeni içinde kalmamalı
            diger_idx = [k for k in kalan if k not in (ia, ib, ic)]
            if diger_idx:
                P = noktalar_2b[diger_idx]
                c1 = (pb[0] - pa[0]) * (P[:, 1] - pa[1]) - (pb[1] - pa[1]) * (P[:, 0] - pa[0])
                c2 = (pc[0] - pb[0]) * (P[:, 1] - pb[1]) - (pc[1] - pb[1]) * (P[:, 0] - pb[0])
                c3 = (pa[0] - pc[0]) * (P[:, 1] - pc[1]) - (pa[1] - pc[1]) * (P[:, 0] - pc[0])
                icerde = np.any((c1 >= -1e-9) & (c2 >= -1e-9) & (c3 >= -1e-9))
            else:
                icerde = False
            if not icerde:
                ucgenler.append((ia, ic, ib) if not ters_cevrildi else (ia, ib, ic))
                del kalan[i % m]
                i = i % len(kalan)
                continue
        i = (i + 1) % m

    if len(kalan) == 3:
        ia, ib, ic = kalan[0], kalan[1], kalan[2]
        ucgenler.append((ia, ic, ib) if not ters_cevrildi else (ia, ib, ic))
    return ucgenler


def _acik_halkalari_kapat(V_mm: np.ndarray, FV: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """
    Zemin temizleme sonrası açık kalan alt taban sınır halkalarını (`Z ≈ 0`) tespit eder,
    taban köşelerini tam düz `Z = 0` düzlemine oturtur ve kapak üçgenleriyle kapatarak
    dilimleyici uyumlu su geçirmez (watertight) katı ağ üretir.
    """
    V_yeni = V_mm.copy()
    yonlu = Counter()
    ters = Counter()
    for a, b, c in FV:
        ia, ib, ic = int(a), int(b), int(c)
        yonlu[(ia, ib)] += 1
        ters[(ib, ia)] += 1
        yonlu[(ib, ic)] += 1
        ters[(ic, ib)] += 1
        yonlu[(ic, ia)] += 1
        ters[(ia, ic)] += 1

    acik_ileri: dict[int, list[int]] = defaultdict(list)
    for (u, v) in yonlu:
        if ters[(u, v)] == 0:
            acik_ileri[u].append(v)

    ziyaret: set[int] = set()
    ek_ucgenler: list[tuple[int, int, int]] = []
    z_tepe = float(V_yeni[:, 2].max())

    for bas in list(acik_ileri.keys()):
        if bas in ziyaret:
            continue
        halka = [bas]
        ziyaret.add(bas)
        cur = bas
        while True:
            aday = [n for n in acik_ileri.get(cur, []) if n not in ziyaret]
            if not aday:
                break
            cur = aday[0]
            halka.append(cur)
            ziyaret.add(cur)
        if len(halka) < 3:
            continue
        # Alt tabana yakın bir sınır halkasıysa köşelerini tam düz Z=0 tabanına hizala (baskı tablasına tam yapışsın!)
        if float(np.median(V_yeni[halka, 2])) <= z_tepe * 0.18:
            V_yeni[halka, 2] = 0.0
        kapak = _kulak_kesme_ucgenle(V_yeni[:, :2], halka)
        ek_ucgenler.extend(kapak)

    if ek_ucgenler:
        FV_yeni = np.vstack([FV, np.array(ek_ucgenler, dtype=np.int32)])
    else:
        FV_yeni = FV
    return V_yeni, FV_yeni, len(ek_ucgenler)


def _duzlemle_ucgenleri_kes(ucgenler: np.ndarray, eksen: int, esik: float, buyuk_taraf: bool) -> np.ndarray:
    """Üçgen dizisini (M, 3, 3) tek bir eksen düzlemine (`coord >= esik` veya `coord <= esik`) göre kırpar."""
    if len(ucgenler) == 0:
        return ucgenler
    c = ucgenler[:, :, eksen]
    icerde = (c >= esik) if buyuk_taraf else (c <= esik)
    say = icerde.sum(axis=1)

    tam_icerde = ucgenler[say == 3]
    kismen = np.where((say == 1) | (say == 2))[0]
    if len(kismen) == 0:
        return tam_icerde

    yeni_liste: list[np.ndarray] = [tam_icerde] if len(tam_icerde) else []
    kesilen: list[list[np.ndarray]] = []
    for idx in kismen:
        tri = ucgenler[idx]
        ic = icerde[idx]
        poligon: list[np.ndarray] = []
        for k in range(3):
            p1, p2 = tri[k], tri[(k + 1) % 3]
            in1, in2 = bool(ic[k]), bool(ic[(k + 1) % 3])
            if in1:
                poligon.append(p1)
            if in1 != in2:
                denom = float(p2[eksen] - p1[eksen])
                t = float(np.clip((esik - p1[eksen]) / denom, 0.0, 1.0)) if abs(denom) > 1e-12 else 0.5
                poligon.append(p1 + t * (p2 - p1))
        if len(poligon) == 3:
            kesilen.append([poligon[0], poligon[1], poligon[2]])
        elif len(poligon) == 4:
            kesilen.append([poligon[0], poligon[1], poligon[2]])
            kesilen.append([poligon[0], poligon[2], poligon[3]])
    if kesilen:
        yeni_liste.append(np.array(kesilen, dtype=np.float64))
    return np.vstack(yeni_liste) if yeni_liste else np.zeros((0, 3, 3), dtype=np.float64)


def _binary_stl_yaz(ucgenler_mm: np.ndarray, stl_yolu: Path) -> None:
    v0 = ucgenler_mm[:, 0, :]
    v1 = ucgenler_mm[:, 1, :]
    v2 = ucgenler_mm[:, 2, :]
    nrm = np.cross(v1 - v0, v2 - v0)
    norm_boy = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = np.divide(nrm, np.maximum(norm_boy, 1e-12))

    n_tri = len(ucgenler_mm)
    dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
    veri = np.zeros(n_tri, dtype=dt)
    veri["n"] = nrm.astype(np.float32)
    veri["v"] = ucgenler_mm.astype(np.float32)

    baslik = b"Parca Studyosu Yuksek Detayli Kalibre Baski Modeli".ljust(80, b"\x00")
    stl_yolu.parent.mkdir(parents=True, exist_ok=True)
    with stl_yolu.open("wb") as f:
        f.write(baslik)
        f.write(struct.pack("<I", n_tri))
        f.write(veri.tobytes())


def yuksek_detay_baski_stl_uret(
    proje_klasoru: Path,
    tarama_klasoru: Path,
    tolerans: dict,
    kesim: Optional[dict] = None,
) -> dict:
    """
    Gerçek 80.000+ üçgenlik kalibre edilmiş tarama ağından:
    1) Açık taban halkasını kapatarak su geçirmez (watertight) katı model oluşturur,
    2) Yazıcı çekme payı (`XY %`, `Z %`) ve iç yarık/delik/pim geçme boşluğunu (`mm`) uygular,
    3) İstenirse 3B kesim kutusuna göre yalnızca seçili bölgeyi **Deneme Parçası** olarak keser,
    4) Yüksek detaylı binary STL (`baski_hazir.stl` veya `deneme_parcasi.stl`) ve tam ölçü
       `taslak.stl` üretir.
    """
    analiz, baz_veri, _, _, _, uvw_br = _obb_cercevesi_hesapla(tarama_klasoru)
    olcek = json_oku(tarama_klasoru / "olcek.json", None)
    if not olcek or not olcek.get("olcek_katsayisi"):
        raise RuntimeError("Baskı modeli üretmek için önce 3. Ölçek ve Kumpas adımında ölçeği kaydedin.")
    s0 = float(olcek["olcek_katsayisi"])

    # Kalibre edilmiş OBJ varsa onu, yoksa yüzeyi onarılmış OBJ'yi milimetre eksenine al
    plan = json_oku(tarama_klasoru / "kumpas_plani.json", None)
    if plan and plan.get("kalibre_obj") and (tarama_klasoru / plan["kalibre_obj"]).is_file():
        kal_veri = _obj_ayristir(tarama_klasoru / plan["kalibre_obj"])
        obb = analiz["obb_cerceve"]
        merkez = np.array(obb["merkez"], dtype=np.float64)
        R = np.vstack([obb["eksen_x"], obb["eksen_y"], obb["eksen_z"]])
        rel = (kal_veri["V"] - merkez) @ R.T
        V_mm = (rel - rel.min(axis=0)) * s0
        FV = np.array([[k[0] for k in u[1]] for u in kal_veri["ucgenler"]], dtype=np.int32)
    else:
        V_mm = uvw_br * s0
        FV = np.array([[k[0] for k in u[1]] for u in baz_veri["ucgenler"]], dtype=np.int32)

    # X ve Y merkezini 0'a, Z tabanını 0'a hizala (dilimleyici tablasının tam ortasına otursun!)
    V_mm[:, 0] -= 0.5 * float(V_mm[:, 0].max() + V_mm[:, 0].min())
    V_mm[:, 1] -= 0.5 * float(V_mm[:, 1].max() + V_mm[:, 1].min())
    V_mm[:, 2] -= float(V_mm[:, 2].min())

    # Açık taban halkasını kapat -> su geçirmez katı ağ
    V_kati, FV_kati, kapak_sayisi = _acik_halkalari_kapat(V_mm, FV)

    cad_dir = proje_klasoru / "cad"
    cad_dir.mkdir(parents=True, exist_ok=True)
    # Tam ölçü (telafisiz) referans STL'i de her zaman güncel tut
    if not kesim:
        _binary_stl_yaz(V_kati[FV_kati], cad_dir / "taslak.stl")

    # 1) İç yarık / delik (`ic_cene`) ve dış pim geçme paylarını yerel pürüzsüz kaydırmayla uygula
    delik_payi = float(tolerans.get("delik_payi_mm", 0.0))
    pim_payi = float(tolerans.get("pim_payi_mm", 0.0))
    uygulanan_farklar: list[dict] = []
    V_baski = V_kati.copy()

    # 0..boy, 0..en sisteminden merkezli sisteme ofset
    x_kayma = float(V_kati[:, 0].min())
    y_kayma = float(V_kati[:, 1].min())
    ofsetler = [x_kayma, y_kayma, 0.0]

    if plan and (abs(delik_payi) > 1e-5 or abs(pim_payi) > 1e-5):
        oranlar = np.array(plan.get("eksen_olcek_oranlari") or [1.0, 1.0, 1.0], dtype=np.float64)
        for o in plan.get("olculer") or []:
            if o.get("kapsam") == "tam":
                continue
            kip = o.get("olcum_tipi")
            ad_kucuk = (o.get("ad") or "").lower()
            pay = 0.0
            neden = None
            if kip == "ic_cene" and abs(delik_payi) > 1e-5:
                pay = delik_payi
                neden = f"İç yarık/delik geçme payı ({delik_payi:+.2f} mm)"
            elif kip == "dis_cene" and any(k in ad_kucuk for k in ("pim", "silindir", "mil", "burç", "burc")) and abs(pim_payi) > 1e-5:
                pay = pim_payi
                neden = f"Dış pim/silindir geçme payı ({pim_payi:+.2f} mm)"
            if abs(pay) < 1e-5 or not neden:
                continue

            ax_i = {"X": 0, "Y": 1, "Z": 2}.get((o.get("eksen") or "X").upper(), 0)
            diger = [i for i in (0, 1, 2) if i != ax_i]
            aralik = o.get("eksen_aralik_mm") or [0.0, 0.0]
            u1 = float(aralik[0]) * oranlar[ax_i] + ofsetler[ax_i]
            u2 = float(aralik[1]) * oranlar[ax_i] + ofsetler[ax_i]
            orta_u = 0.5 * (u1 + u2)
            yari_u = max(0.5 * abs(u2 - u1), 2.0)

            m_mm = np.array(o.get("merkez_mm") or [0.0, 0.0, 0.0]) * oranlar + np.array(ofsetler)
            p_mm = np.array(o.get("pencere_mm") or [25.0, 25.0, 25.0]) * oranlar

            i1, i2 = diger[0], diger[1]
            ag_dik = _puruzsuz_pencere(V_baski[:, i1], m_mm[i1], p_mm[i1] * 0.85) * _puruzsuz_pencere(
                V_baski[:, i2], m_mm[i2], p_mm[i2] * 0.85
            )
            ag_eks = _puruzsuz_pencere(V_baski[:, ax_i], orta_u, yari_u * 3.0)
            ramp = np.tanh((V_baski[:, ax_i] - orta_u) / yari_u) / max(float(np.tanh(1.0)), 1e-6)
            V_baski[:, ax_i] += (0.5 * pay) * ramp * ag_dik * ag_eks

            nom = float(o.get("guncel_ag_mm") or o.get("deger_mm") or o.get("tahmini_mm") or 0.0)
            uygulanan_farklar.append({
                "id": o["id"],
                "ad": o["ad"],
                "nominal_mm": round(nom, 3),
                "baski_mm": round(nom + pay, 3),
                "neden": neden,
            })

    # 2) Malzeme çekme telafisi (XY % ve Z %)
    xy_oran = 1.0 + float(tolerans.get("cekme_xy_yuzde", 0.0)) / 100.0
    z_oran = 1.0 + float(tolerans.get("cekme_z_yuzde", 0.0)) / 100.0
    V_baski[:, 0] *= xy_oran
    V_baski[:, 1] *= xy_oran
    V_baski[:, 2] *= z_oran

    tam_sinirlar = {
        "min_x": round(float(V_baski[:, 0].min()), 3),
        "max_x": round(float(V_baski[:, 0].max()), 3),
        "min_y": round(float(V_baski[:, 1].min()), 3),
        "max_y": round(float(V_baski[:, 1].max()), 3),
        "min_z": round(float(V_baski[:, 2].min()), 3),
        "max_z": round(float(V_baski[:, 2].max()), 3),
    }

    ucgenler = V_baski[FV_kati]
    onek = "deneme_parcasi" if kesim else "baski_hazir"
    if kesim:
        x1, x2 = sorted([float(kesim["min_x"]), float(kesim["max_x"])])
        y1, y2 = sorted([float(kesim["min_y"]), float(kesim["max_y"])])
        z1, z2 = sorted([float(kesim["min_z"]), float(kesim["max_z"])])
        if (x2 - x1) < 1.0 or (y2 - y1) < 1.0 or (z2 - z1) < 0.5:
            raise RuntimeError("Deneme parçası kesim kutusu çok küçük (en az 1 × 1 × 0.5 mm olmalıdır).")
        for eks, alt, ust in ((0, x1, x2), (1, y1, y2), (2, z1, z2)):
            ucgenler = _duzlemle_ucgenleri_kes(ucgenler, eks, alt, True)
            ucgenler = _duzlemle_ucgenleri_kes(ucgenler, eks, ust, False)
        if len(ucgenler) == 0:
            raise RuntimeError("Seçilen kesim kutusu parçayla kesişmiyor. Kutuyu parçanın üzerine getirin.")

    stl_yolu = cad_dir / f"{onek}.stl"
    _binary_stl_yaz(ucgenler, stl_yolu)

    tum_k = ucgenler.reshape(-1, 3)
    boyut = [
        round(float(tum_k[:, 0].max() - tum_k[:, 0].min()), 3),
        round(float(tum_k[:, 1].max() - tum_k[:, 1].min()), 3),
        round(float(tum_k[:, 2].max() - tum_k[:, 2].min()), 3),
    ]
    # İmzalı dörtyüzlü (signed tetrahedron) hacim hesabı
    v0, v1, v2 = ucgenler[:, 0, :], ucgenler[:, 1, :], ucgenler[:, 2, :]
    hacim = round(abs(float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)), 2)

    return {
        "stl_dosyasi": stl_yolu.name,
        "step_dosyasi": None,
        "kaynak_tipi": "yuksek_detay_tarama_agi",
        "ucgen_sayisi": int(len(ucgenler)),
        "kapatilan_taban_ucgeni": int(kapak_sayisi),
        "su_gecirmez": True,
        "boyut_mm": boyut,
        "hacim_mm3": hacim,
        "tam_sinirlar": tam_sinirlar,
        "uygulanan_farklar": uygulanan_farklar,
        "tarih": simdi_iso(),
    }
