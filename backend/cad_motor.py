"""
Parça Stüdyosu — Katmanlı (Özellik Ağacı) build123d Motoru ve CAD–Tarama Fark Analizi (cad_motor.py)

1. Katmanlı CAD yürütme:
   Model tek bir monolitik dosya yerine sıralı özellik katmanlarından (`katmanlar`) oluşur.
   Her katman `def adim(parca, p):` fonksiyonunu tanımlar ve önceki aktif katmanların
   ürettiği `parca` katı modelini alıp YALNIZCA kendi özelliğini ekler veya çıkarır.
   Böylece yeni bir özellik eklerken veya bir katmanı düzeltirken kilitli katmanların
   tek bir satırına bile dokunulmaz.

2. CAD–Tarama sapma (fark) kontrolü:
   Üretilen `taslak.stl` noktaları ile temizlenmiş 3D tarama (`temiz_*.obj`) noktaları
   aynı eksen sistemine hizalanıp `scipy.spatial.cKDTree` ile en yakın yüzey mesafesi
   hesaplanır; ortalama ve en büyük sapma (mm) ile en çok sapan bölge raporlanır.
"""

from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path
from typing import Optional

import numpy as np
from scipy.spatial import cKDTree

from backend.ayarlar import python_alt_komut
from backend.geometri import _obj_ayristir, taramayi_analiz_et_ve_temizle

KATMANLI_CALISTIRICI = r'''
import json, sys, traceback
from pathlib import Path

katman_yolu = Path(sys.argv[1])
param_yolu = Path(sys.argv[2])
stl_yolu = Path(sys.argv[3])
step_yolu = Path(sys.argv[4])

try:
    from build123d import export_stl, export_step

    katmanlar = json.loads(katman_yolu.read_text(encoding="utf-8"))
    parametreler = json.loads(param_yolu.read_text(encoding="utf-8"))

    parca = None
    calisan_sayisi = 0
    for idx, k in enumerate(katmanlar):
        if not k.get("aktif", True):
            continue
        kod = k.get("kod", "")
        if "Mode.SUBTRACT" in kod and "BuildPart" not in kod:
            raise RuntimeError(
                f"Katman '{k.get('ad', idx+1)}': Mode.SUBTRACT için 'with BuildPart() as b:' bloğu zorunludur."
            )
        ortam = {"__builtins__": __builtins__}
        try:
            exec(compile(kod, f"<katman:{k.get('id', idx+1)}>", "exec"), ortam, ortam)
            if "adim" in ortam and callable(ortam["adim"]):
                sonuc = ortam["adim"](parca, parametreler)
            elif "model_uret" in ortam and callable(ortam["model_uret"]):
                sonuc = ortam["model_uret"](parametreler)
            else:
                raise RuntimeError("Katman kodunda 'adim(parca, p)' fonksiyonu bulunamadı.")
        except Exception as ke:
            raise RuntimeError(f"Katman '{k.get('ad', idx+1)}' hatası: {ke}") from ke

        if hasattr(sonuc, "part"):
            sonuc = sonuc.part
        if sonuc is None:
            raise RuntimeError(f"Katman '{k.get('ad', idx+1)}' boş (None) döndürdü.")
        parca = sonuc
        calisan_sayisi += 1

    if parca is None or calisan_sayisi == 0:
        raise RuntimeError("Çalıştırılacak aktif CAD katmanı bulunamadı.")

    export_stl(parca, str(stl_yolu), tolerance=0.02, angular_tolerance=0.1)
    try:
        export_step(parca, str(step_yolu))
    except Exception:
        pass

    bb = parca.bounding_box()
    boyut = [
        round(float(bb.max.X - bb.min.X), 3),
        round(float(bb.max.Y - bb.min.Y), 3),
        round(float(bb.max.Z - bb.min.Z), 3),
    ]
    hacim = round(float(getattr(parca, "volume", 0.0)), 2)
    print(json.dumps({"ok": True, "boyut_mm": boyut, "hacim_mm3": hacim, "aktif_katman": calisan_sayisi}))
except Exception as e:
    print(json.dumps({"ok": False, "hata": str(e), "iz": traceback.format_exc()}))
    sys.exit(1)
'''


def katmanlari_birlestir_kod(katmanlar: list[dict]) -> str:
    """Tüm aktif katmanları okunabilir tek bir Python dosyası görünümüne birleştirir."""
    bloklar = []
    for i, k in enumerate(katmanlar, 1):
        durum = "AKTİF" if k.get("aktif", True) else "PASİF"
        kilit = "KİLİTLİ" if k.get("kilitli") else "AÇIK"
        bloklar.append(f"# === Katman {i}: {k.get('ad', k.get('id'))} [{durum} | {kilit}] ===")
        bloklar.append(k.get("kod", "").strip())
        bloklar.append("")
    return "\n".join(bloklar).strip() + "\n"


def katmanli_cad_uret(
    katmanlar: list[dict],
    parametreler: dict[str, float],
    cikti_klasoru: Path,
    zaman_asimi: int = 45,
) -> dict:
    """Sıralı aktif `build123d` katmanlarını ayrı süreçte çalıştırır; `taslak.stl` ve `taslak.step` üretir."""
    cikti_klasoru.mkdir(parents=True, exist_ok=True)
    katman_yolu = cikti_klasoru / "katmanlar_calistir.json"
    param_yolu = cikti_klasoru / "parametreler_calistir.json"
    kod_yolu = cikti_klasoru / "model_kodu.py"
    stl_yolu = cikti_klasoru / "taslak.stl"
    step_yolu = cikti_klasoru / "taslak.step"

    katman_yolu.write_text(json.dumps(katmanlar, ensure_ascii=False, indent=2), encoding="utf-8")
    param_yolu.write_text(json.dumps(parametreler, ensure_ascii=False, indent=2), encoding="utf-8")
    kod_yolu.write_text(katmanlari_birlestir_kod(katmanlar), encoding="utf-8")

    try:
        sonuc = subprocess.run(
            python_alt_komut(
                KATMANLI_CALISTIRICI,
                str(katman_yolu),
                str(param_yolu),
                str(stl_yolu),
                str(step_yolu),
            ),
            capture_output=True,
            text=True,
            timeout=zaman_asimi,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"build123d model üretimi {zaman_asimi} saniyeyi aştığı için durduruldu.")

    satirlar = [s.strip() for s in (sonuc.stdout or "").splitlines() if s.strip()]
    veri = None
    for s in reversed(satirlar):
        try:
            veri = json.loads(s)
            break
        except Exception:
            continue

    if sonuc.returncode != 0 or not veri or not veri.get("ok"):
        hata = (veri or {}).get("hata") or (sonuc.stderr or "").strip() or "build123d çalıştırma hatası."
        iz = (veri or {}).get("iz") or (sonuc.stderr or "")
        raise RuntimeError(f"{hata}\n{iz[-700:]}")

    if not stl_yolu.is_file() or stl_yolu.stat().st_size == 0:
        raise RuntimeError("STL dosyası oluşturulamadı.")

    return {
        "stl_dosyasi": stl_yolu.name,
        "step_dosyasi": step_yolu.name if step_yolu.is_file() else None,
        "boyut_mm": veri["boyut_mm"],
        "hacim_mm3": veri["hacim_mm3"],
        "aktif_katman": veri.get("aktif_katman", len(katmanlar)),
    }


def _ucgenlerden_yuzey_ornekle(ucgenler: np.ndarray, hedef_nokta: int = 42000) -> np.ndarray:
    """STL üçgen yüzeylerinden alan-ağırlıklı yoğun nokta bulutu örnekler (düz büyük yüzeylerde köşe yanılgısını önler)."""
    if len(ucgenler) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    v0 = ucgenler[:, 0, :]
    v1 = ucgenler[:, 1, :]
    v2 = ucgenler[:, 2, :]
    alanlar = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    toplam_alan = float(alanlar.sum())
    if toplam_alan <= 1e-12:
        return ucgenler.reshape(-1, 3)
    olasilik = alanlar / toplam_alan
    rng = np.random.default_rng(23)
    secilen = rng.choice(len(ucgenler), size=hedef_nokta, replace=True, p=olasilik)
    r1 = np.sqrt(rng.random((hedef_nokta, 1)))
    r2 = rng.random((hedef_nokta, 1))
    return (1.0 - r1) * v0[secilen] + r1 * (1.0 - r2) * v1[secilen] + r1 * r2 * v2[secilen]


def _stl_noktalari_oku(stl_yolu: Path, hedef_nokta: int = 42000) -> np.ndarray:
    """Binary veya ASCII STL dosyasının üçgen YÜZEYLERİNDEN alan-ağırlıklı yoğun nokta örnekler."""
    ham = stl_yolu.read_bytes()
    if len(ham) > 84:
        n_ucgen = struct.unpack("<I", ham[80:84])[0]
        if 84 + n_ucgen * 50 == len(ham):
            dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
            arr = np.frombuffer(ham[84:], dtype=dt)
            return _ucgenlerden_yuzey_ornekle(arr["v"].astype(np.float64), hedef_nokta=hedef_nokta)
    # ASCII STL yedek okuyucu
    pts = []
    for satir in ham.decode("utf-8", errors="ignore").splitlines():
        s = satir.strip()
        if s.startswith("vertex "):
            p = s.split()
            if len(p) >= 4:
                pts.append([float(p[1]), float(p[2]), float(p[3])])
    if not pts:
        return np.zeros((0, 3))
    arr_pts = np.array(pts, dtype=np.float64)
    if len(arr_pts) >= 3 and len(arr_pts) % 3 == 0:
        return _ucgenlerden_yuzey_ornekle(arr_pts.reshape(-1, 3, 3), hedef_nokta=hedef_nokta)
    return arr_pts


def cad_tarama_farki_hesapla(
    tarama_klasoru: Path,
    stl_yolu: Path,
    katsayi: Optional[float],
) -> Optional[dict]:
    """
    Temizlenmiş tarama noktaları ile CAD STL noktalarını aynı merkez/eksenlere hizalayıp
    gerçek en yakın yüzey mesafesini (mm) hesaplar. Ölçek yoksa None döndürür.
    """
    if not katsayi or not stl_yolu.is_file():
        return None
    try:
        analiz = taramayi_analiz_et_ve_temizle(tarama_klasoru)
        temiz_obj = tarama_klasoru / analiz["temiz_obj"]
        veri = _obj_ayristir(temiz_obj)
        V = veri["V"]
        if len(V) < 30:
            return None

        zd = analiz["zemin_duzlemi"]
        merkez = np.array(zd["merkez"], dtype=np.float64)
        normal = np.array(zd["normal"], dtype=np.float64)
        e1 = np.array(zd["e1"], dtype=np.float64)
        e2 = np.array(zd["e2"], dtype=np.float64)

        U = (V - merkez) @ e1
        W = (V - merkez) @ e2
        H = (V - merkez) @ normal

        en_iyi = None
        en_iyi_derece = 0
        for derece in range(180):
            aci = np.radians(derece)
            ca, sa = float(np.cos(aci)), float(np.sin(aci))
            ru = U * ca + W * sa
            rw = -U * sa + W * ca
            alan = float((ru.max() - ru.min()) * (rw.max() - rw.min()))
            if en_iyi is None or alan < en_iyi[0]:
                en_iyi = (alan, ru, rw)
                en_iyi_derece = derece
        assert en_iyi is not None
        _, X, Y = en_iyi
        y_daha_uzun = float(Y.max() - Y.min()) > float(X.max() - X.min())
        if y_daha_uzun:
            X, Y = Y, -X
        Z = H - (0.0 if analiz["zemin_temizlendi"] else float(H.min()))

        # Tarama yüzeyinden de yoğun örnekleme al (büyük düz üçgenlerde doğru yüzey karşılaştırması için)
        if len(veri["ucgenler"]) > 0:
            FV = np.array([[k[0] for k in u[1]] for u in veri["ucgenler"]], dtype=np.int32)
            T_pts = _ucgenlerden_yuzey_ornekle(V[FV], hedef_nokta=36000)
        else:
            T_pts = V
        Ut = (T_pts - merkez) @ e1
        Wt = (T_pts - merkez) @ e2
        Ht = (T_pts - merkez) @ normal
        ca_b, sa_b = float(np.cos(np.radians(en_iyi_derece))), float(np.sin(np.radians(en_iyi_derece)))
        Xt = Ut * ca_b + Wt * sa_b
        Yt = -Ut * sa_b + Wt * ca_b
        if y_daha_uzun:
            Xt, Yt = Yt, -Xt
        Zt = Ht - (0.0 if analiz["zemin_temizlendi"] else float(H.min()))

        # Tarama noktalarını X=0, Y=0, Z_min=0 merkezli mm sistemine al
        tarama_mm = np.column_stack([
            (Xt - 0.5 * (Xt.max() + Xt.min())) * katsayi,
            (Yt - 0.5 * (Yt.max() + Yt.min())) * katsayi,
            Zt * katsayi,
        ])
        cad_mm = _stl_noktalari_oku(stl_yolu, hedef_nokta=36000)
        if len(cad_mm) < 10:
            return None
        # CAD'i de X=0, Y=0, Z_min=0 hizasına getir
        cad_mm = np.column_stack([
            cad_mm[:, 0] - 0.5 * (cad_mm[:, 0].max() + cad_mm[:, 0].min()),
            cad_mm[:, 1] - 0.5 * (cad_mm[:, 1].max() + cad_mm[:, 1].min()),
            cad_mm[:, 2] - cad_mm[:, 2].min(),
        ])

        agac_cad = cKDTree(cad_mm)
        # Parça X-Y düzleminde 180° dönük olabileceğinden iki yönü de deneyip daha iyi oturanı seç
        d0, _ = agac_cad.query(tarama_mm)
        tarama_180 = np.column_stack([-tarama_mm[:, 0], -tarama_mm[:, 1], tarama_mm[:, 2]])
        d180, _ = agac_cad.query(tarama_180)
        d_taramadan_cada, hizali_tarama = (d0, tarama_mm) if float(d0.mean()) <= float(d180.mean()) else (d180, tarama_180)

        # Ters yön (CAD -> Tarama): CAD içinde kesilmemiş fazladan dolu blok/köşe varsa bunu yakalar!
        agac_tarama = cKDTree(hizali_tarama)
        d_caddan_taramaya, _ = agac_tarama.query(cad_mm)

        tum_fark = np.concatenate([d_taramadan_cada, d_caddan_taramaya])
        ortalama = round(float(tum_fark.mean()), 2)
        yuzde90 = round(float(np.percentile(tum_fark, 90)), 2)
        en_buyuk = round(float(np.percentile(tum_fark, 98)), 2)

        # 6 Bölgesel Sapma Haritası (0..boy, 0..en mm cetvel koordinatlarında)
        x_min_t, x_max_t = float(hizali_tarama[:, 0].min()), float(hizali_tarama[:, 0].max())
        y_min_t, y_max_t = float(hizali_tarama[:, 1].min()), float(hizali_tarama[:, 1].max())
        boy_mm = max(x_max_t - x_min_t, 1.0)
        en_mm = max(y_max_t - y_min_t, 1.0)
        tx_0 = hizali_tarama[:, 0] - x_min_t
        ty_0 = hizali_tarama[:, 1] - y_min_t
        cx_0 = cad_mm[:, 0] - float(cad_mm[:, 0].min())
        cy_0 = cad_mm[:, 1] - float(cad_mm[:, 1].min())

        bolgeler_raporu = []
        x_dilimler = [("Sol", 0.0, boy_mm / 3.0), ("Orta", boy_mm / 3.0, 2.0 * boy_mm / 3.0), ("Sağ", 2.0 * boy_mm / 3.0, boy_mm + 1.0)]
        y_dilimler = [("Alt (Y küçük)", 0.0, en_mm / 2.0), ("Üst (Y büyük)", en_mm / 2.0, en_mm + 1.0)]
        for y_ad, y1, y2 in y_dilimler:
            for x_ad, x1, x2 in x_dilimler:
                mt = (tx_0 >= x1) & (tx_0 < x2) & (ty_0 >= y1) & (ty_0 < y2)
                mc = (cx_0 >= x1) & (cx_0 < x2) & (cy_0 >= y1) & (cy_0 < y2)
                eksik_ort = round(float(d_taramadan_cada[mt].mean()), 2) if int(mt.sum()) > 25 else 0.0
                fazla_ort = round(float(d_caddan_taramaya[mc].mean()), 2) if int(mc.sum()) > 25 else 0.0
                bolge_fark = round(max(eksik_ort, fazla_ort), 2)
                if bolge_fark >= 1.5:
                    tur = "CAD'de fazladan kesilmemiş kütle var" if fazla_ort > eksik_ort + 0.4 else "Taramadaki çıkıntı/detay CAD'de eksik veya kayık"
                    bolgeler_raporu.append({
                        "bolge": f"{x_ad} - {y_ad} (X:{int(x1)}..{int(min(x2, boy_mm))} mm, Y:{int(y1)}..{int(min(y2, en_mm))} mm)",
                        "sapma_mm": bolge_fark,
                        "eksik_mm": eksik_ort,
                        "fazla_mm": fazla_ort,
                        "teshis": tur,
                    })
        bolgeler_raporu.sort(key=lambda r: r["sapma_mm"], reverse=True)

        if bolgeler_raporu:
            ust = bolgeler_raporu[0]
            bolge = f"{ust['bolge']} — {ust['teshis']}"
        else:
            bolge = "Tüm bölgelerde yüksek uyum (belirgin fark yok)"

        return {
            "ortalama_mm": ortalama,
            "eksik_yuzey_mm": round(float(d_taramadan_cada.mean()), 2),
            "fazla_kutle_mm": round(float(d_caddan_taramaya.mean()), 2),
            "yuzde90_mm": yuzde90,
            "en_buyuk_mm": en_buyuk,
            "en_cok_sapan_bolge": bolge,
            "bolgesel_sapmalar": bolgeler_raporu[:4],
            "ornek_nokta": int(len(tum_fark)),
        }
    except Exception:
        return None
