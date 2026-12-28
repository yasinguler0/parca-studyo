"""
Parça Stüdyosu — 3D Taramadan Milimetre Ölçekli Çok Açılı Görüntü Üretici (goruntu_uret.py)

Neden gerekli?
Bulut AI (Gemini) ham 5 MB .obj metin dosyasını doğrudan okuyamaz. Bu modül temizlenmiş
3D parça ağından (temiz_*.obj) saf Python + NumPy + Pillow ile 4 net ortografik/izometrik
görünüm üretir ve kenarlarına gerçek milimetre cetvel eksenleri çizer:
  - Üstten görünüm (renkli doku + yükseklik haritası)
  - Önden görünüm (uzunluk × yükseklik)
  - Yandan görünüm (genişlik × yükseklik)
  - Çapraz (izometrik) görünüm

Böylece AI yalnızca parçanın fotoğrafını değil, deliklerin/basamakların milimetre cinsinden
tam konumlarını da doğrudan görebilir (GPU gerektirmez, 0.5 saniyede biter).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.geometri import _obj_ayristir, taramayi_analiz_et_ve_temizle


def _yukseklik_rengi(t: np.ndarray) -> np.ndarray:
    """0..1 arası normalize yüksekliği koyu lacivert → camgöbeği → sarı-turuncu palete çevirir."""
    t = np.clip(t, 0.0, 1.0)
    r = np.clip(np.where(t < 0.5, t * 0.4, 0.2 + (t - 0.5) * 1.6), 0, 1)
    g = np.clip(np.where(t < 0.5, 0.15 + t * 1.5, 0.9 - (t - 0.5) * 0.6), 0, 1)
    b = np.clip(np.where(t < 0.5, 0.45 + t * 0.7, 0.8 - (t - 0.5) * 1.4), 0, 1)
    return (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)


def _panel_ciz(
    u: np.ndarray,
    v: np.ndarray,
    derinlik: np.ndarray,
    baslik: str,
    eksen_x: str,
    eksen_y: str,
    katsayi: Optional[float],
    genislik: int = 560,
    yukseklik: int = 420,
) -> Image.Image:
    kenar_sol, kenar_sag, kenar_ust, kenar_alt = 54, 18, 34, 38
    ic_w = genislik - kenar_sol - kenar_sag
    ic_h = yukseklik - kenar_ust - kenar_alt

    img = Image.new("RGB", (genislik, yukseklik), (20, 23, 28))
    draw = ImageDraw.Draw(img)

    if len(u) == 0:
        draw.text((20, 20), f"{baslik} (veri yok)", fill=(220, 220, 220))
        return img

    olcek = katsayi if katsayi else 1.0
    birim = "mm" if katsayi else "br"
    ux = (u - float(u.min())) * olcek
    vy = (v - float(v.min())) * olcek
    du = max(float(ux.max()), 1e-6)
    dv = max(float(vy.max()), 1e-6)

    # En-boy oranını koruyarak çizim alanına sığdır
    s = min((ic_w - 20) / du, (ic_h - 20) / dv)
    ofset_x = kenar_sol + (ic_w - du * s) * 0.5
    ofset_y = kenar_ust + (ic_h - dv * s) * 0.5

    px = np.clip((ofset_x + ux * s).astype(np.int32), kenar_sol, genislik - kenar_sag - 1)
    py = np.clip((kenar_ust + ic_h - (ofset_y - kenar_ust) - vy * s).astype(np.int32), kenar_ust, yukseklik - kenar_alt - 1)

    d_min, d_max = float(derinlik.min()), float(derinlik.max())
    d_norm = (derinlik - d_min) / max(d_max - d_min, 1e-6)
    renkler = _yukseklik_rengi(d_norm)

    # En öndeki (en yüksek derinlikli) nokta üstte kalsın diye sırala
    sira = np.argsort(derinlik)
    tuval = np.asarray(img).copy()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            xx = np.clip(px[sira] + dx, kenar_sol, genislik - kenar_sag - 1)
            yy = np.clip(py[sira] + dy, kenar_ust, yukseklik - kenar_alt - 1)
            tuval[yy, xx] = renkler[sira]

    img = Image.fromarray(tuval)
    draw = ImageDraw.Draw(img)

    # Çerçeve ve eksen çizgileri
    draw.rectangle(
        [kenar_sol, kenar_ust, genislik - kenar_sag, yukseklik - kenar_alt],
        outline=(55, 65, 81),
        width=1,
    )
    draw.text((kenar_sol, 10), f"{baslik}  ({du:.1f} x {dv:.1f} {birim})", fill=(241, 245, 249))

    # X ekseni ölçek işaretleri (5 bölüm)
    for i in range(5):
        oran = i / 4.0
        val = du * oran
        x_pos = int(ofset_x + val * s)
        y_taban = yukseklik - kenar_alt
        draw.line([(x_pos, y_taban), (x_pos, y_taban + 5)], fill=(148, 163, 184))
        draw.text((x_pos - 12, y_taban + 8), f"{val:.1f}", fill=(148, 163, 184))

    # Y ekseni ölçek işaretleri (5 bölüm)
    for i in range(5):
        oran = i / 4.0
        val = dv * oran
        y_pos = int(kenar_ust + ic_h - (ofset_y - kenar_ust) - val * s)
        draw.line([(kenar_sol - 5, y_pos), (kenar_sol, y_pos)], fill=(148, 163, 184))
        draw.text((6, y_pos - 6), f"{val:.1f}", fill=(148, 163, 184))

    draw.text((genislik - kenar_sag - 42, yukseklik - 16), f"{eksen_x} ({birim})", fill=(249, 115, 22))
    draw.text((6, kenar_ust - 16), f"{eksen_y}", fill=(249, 115, 22))
    return img


def cok_acili_ozet_uret(tarama_klasoru: Path, katsayi: Optional[float], cikti_yolu: Path) -> dict:
    """
    Temizlenmiş parçanın 4 açılı (Üst, Ön, Yan, İzometrik) milimetre ölçekli özet
    görüntüsünü `cikti_yolu` (PNG) dosyasına kaydeder ve parçanın eksen özetini döndürür.
    """
    analiz = taramayi_analiz_et_ve_temizle(tarama_klasoru)
    temiz_obj = tarama_klasoru / analiz["temiz_obj"]
    veri = _obj_ayristir(temiz_obj)
    V = veri["V"]

    zd = analiz["zemin_duzlemi"]
    merkez = np.array(zd["merkez"], dtype=np.float64)
    normal = np.array(zd["normal"], dtype=np.float64)
    e1 = np.array(zd["e1"], dtype=np.float64)
    e2 = np.array(zd["e2"], dtype=np.float64)

    U = (V - merkez) @ e1
    W = (V - merkez) @ e2
    H = (V - merkez) @ normal

    # Parçayı ana uzun eksenine (X) hizala
    en_iyi = None
    for derece in range(180):
        aci = np.radians(derece)
        ca, sa = float(np.cos(aci)), float(np.sin(aci))
        ru = U * ca + W * sa
        rw = -U * sa + W * ca
        alan = float((ru.max() - ru.min()) * (rw.max() - rw.min()))
        if en_iyi is None or alan < en_iyi[0]:
            en_iyi = (alan, ru, rw)
    assert en_iyi is not None
    _, X, Y = en_iyi
    if float(Y.max() - Y.min()) > float(X.max() - X.min()):
        X, Y = Y, -X
    Z = H - (0.0 if analiz["zemin_temizlendi"] else float(H.min()))

    # 4 görünüm paneli
    p_ust = _panel_ciz(X, Y, Z, "USTTEN GORUNUM (X-Y, renk=yukseklik Z)", "X", "Y", katsayi)
    p_on = _panel_ciz(X, Z, -Y, "ONDEN GORUNUM (X-Z)", "X", "Z", katsayi)
    p_yan = _panel_ciz(Y, Z, X, "YANDAN GORUNUM (Y-Z)", "Y", "Z", katsayi)

    # İzometrik izdüşüm
    iso_x = (X - Y) * 0.7071
    iso_y = (X + Y) * 0.4082 + Z * 0.8165
    iso_d = -(X + Y) * 0.5773 + Z * 0.5773
    p_iso = _panel_ciz(iso_x, iso_y, iso_d, "IZOMETRIK GORUNUM (3D)", "isoX", "isoY", katsayi)

    w, h = p_ust.size
    birlesik = Image.new("RGB", (w * 2, h * 2), (13, 15, 18))
    birlesik.paste(p_ust, (0, 0))
    birlesik.paste(p_iso, (w, 0))
    birlesik.paste(p_on, (0, h))
    birlesik.paste(p_yan, (w, h))
    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    birlesik.save(cikti_yolu, format="PNG")

    s = katsayi if katsayi else 1.0
    return {
        "boy_x": round(float(X.max() - X.min()) * s, 2),
        "en_y": round(float(Y.max() - Y.min()) * s, 2),
        "yukseklik_z": round(float(Z.max() - Z.min()) * s, 2),
        "birim": "mm" if katsayi else "ham_birim",
    }
