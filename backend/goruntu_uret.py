"""
Parça Stüdyosu — 3D Taramadan ve Mevcut CAD Modelinden 10 mm Izgaralı 4 Açılı Görüntü Üretici

1. `cok_acili_ozet_uret`: Temizlenmiş 3D taramayı (Üst, İzometrik, Ön, Yan) çizer.
2. `stl_cok_acili_ozet_uret`: Mevcut `taslak.stl` CAD modelini aynı 4 açıyla çizer.
   Böylece revizyon sırasında AI hem gerçek taramayı hem kendi ürettiği mevcut CAD'i
   yan yana görüp (ör. birbirine giren rulman yuvalarını) doğrudan tespit eder.
3. Eksenlerde yanıltıcı çeyrek bölmeler (18.2, 36.5...) yerine tam yuvarlak milimetre
   cetveli ve kılavuz ızgara çizgileri (5 / 10 / 20 mm) kullanılır.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw

from backend.cad_motor import _stl_noktalari_oku
from backend.geometri import _obj_ayristir, taramayi_analiz_et_ve_temizle


def _yukseklik_rengi(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    r = np.clip(np.where(t < 0.5, t * 0.4, 0.2 + (t - 0.5) * 1.6), 0, 1)
    g = np.clip(np.where(t < 0.5, 0.15 + t * 1.5, 0.9 - (t - 0.5) * 0.6), 0, 1)
    b = np.clip(np.where(t < 0.5, 0.45 + t * 0.7, 0.8 - (t - 0.5) * 1.4), 0, 1)
    return (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)


def _uygun_adim(uzunluk: float) -> float:
    if uzunluk <= 0:
        return 1.0
    for a in (1.0, 2.0, 5.0, 10.0, 20.0, 25.0, 50.0, 100.0):
        if uzunluk / a <= 9:
            return a
    return round(uzunluk / 6.0, 1)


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

    s = min((ic_w - 20) / du, (ic_h - 20) / dv)
    ofset_x = kenar_sol + (ic_w - du * s) * 0.5
    ofset_y = kenar_ust + (ic_h - dv * s) * 0.5
    alt_y_sifir = kenar_ust + ic_h - (ofset_y - kenar_ust)

    # Önce tam milimetre kılavuz ızgara çizgilerini arka plana çiz
    adim_x = _uygun_adim(du)
    val = 0.0
    while val <= du + 1e-6:
        x_pos = int(ofset_x + val * s)
        draw.line([(x_pos, kenar_ust), (x_pos, yukseklik - kenar_alt)], fill=(34, 40, 50))
        val += adim_x

    adim_y = _uygun_adim(dv)
    val = 0.0
    while val <= dv + 1e-6:
        y_pos = int(alt_y_sifir - val * s)
        draw.line([(kenar_sol, y_pos), (genislik - kenar_sag, y_pos)], fill=(34, 40, 50))
        val += adim_y

    px = np.clip((ofset_x + ux * s).astype(np.int32), kenar_sol, genislik - kenar_sag - 1)
    py = np.clip((alt_y_sifir - vy * s).astype(np.int32), kenar_ust, yukseklik - kenar_alt - 1)

    d_min, d_max = float(derinlik.min()), float(derinlik.max())
    d_norm = (derinlik - d_min) / max(d_max - d_min, 1e-6)
    renkler = _yukseklik_rengi(d_norm)

    sira = np.argsort(derinlik)
    tuval = np.asarray(img).copy()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            xx = np.clip(px[sira] + dx, kenar_sol, genislik - kenar_sag - 1)
            yy = np.clip(py[sira] + dy, kenar_ust, yukseklik - kenar_alt - 1)
            tuval[yy, xx] = renkler[sira]

    img = Image.fromarray(tuval)
    draw = ImageDraw.Draw(img)

    draw.rectangle(
        [kenar_sol, kenar_ust, genislik - kenar_sag, yukseklik - kenar_alt],
        outline=(55, 65, 81),
        width=1,
    )
    draw.text((kenar_sol, 10), f"{baslik}  ({du:.1f} x {dv:.1f} {birim})", fill=(241, 245, 249))

    # Yuvarlak milimetre eksen etiketleri (0, 10, 20, ...)
    val = 0.0
    while val <= du + 1e-6:
        x_pos = int(ofset_x + val * s)
        y_taban = yukseklik - kenar_alt
        draw.line([(x_pos, y_taban), (x_pos, y_taban + 5)], fill=(148, 163, 184))
        etiket = f"{int(val)}" if abs(val - round(val)) < 1e-4 else f"{val:.1f}"
        draw.text((x_pos - 8, y_taban + 8), etiket, fill=(148, 163, 184))
        val += adim_x

    val = 0.0
    while val <= dv + 1e-6:
        y_pos = int(alt_y_sifir - val * s)
        draw.line([(kenar_sol - 5, y_pos), (kenar_sol, y_pos)], fill=(148, 163, 184))
        etiket = f"{int(val)}" if abs(val - round(val)) < 1e-4 else f"{val:.1f}"
        draw.text((8, y_pos - 6), etiket, fill=(148, 163, 184))
        val += adim_y

    draw.text((genislik - kenar_sag - 44, yukseklik - 16), f"{eksen_x} ({birim})", fill=(249, 115, 22))
    draw.text((6, kenar_ust - 16), f"{eksen_y}", fill=(249, 115, 22))
    return img


def _dortlu_birlestir(X: np.ndarray, Y: np.ndarray, Z: np.ndarray, etiket_onek: str, katsayi: Optional[float], cikti_yolu: Path) -> None:
    p_ust = _panel_ciz(X, Y, Z, f"{etiket_onek} - UST (X-Y)", "X", "Y", katsayi)
    p_on = _panel_ciz(X, Z, -Y, f"{etiket_onek} - ON (X-Z)", "X", "Z", katsayi)
    p_yan = _panel_ciz(Y, Z, X, f"{etiket_onek} - YAN (Y-Z)", "Y", "Z", katsayi)

    iso_x = (X - Y) * 0.7071
    iso_y = (X + Y) * 0.4082 + Z * 0.8165
    iso_d = -(X + Y) * 0.5773 + Z * 0.5773
    p_iso = _panel_ciz(iso_x, iso_y, iso_d, f"{etiket_onek} - IZOMETRIK", "isoX", "isoY", katsayi)

    w, h = p_ust.size
    birlesik = Image.new("RGB", (w * 2, h * 2), (13, 15, 18))
    birlesik.paste(p_ust, (0, 0))
    birlesik.paste(p_iso, (w, 0))
    birlesik.paste(p_on, (0, h))
    birlesik.paste(p_yan, (w, h))
    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    birlesik.save(cikti_yolu, format="PNG")


def cok_acili_ozet_uret(tarama_klasoru: Path, katsayi: Optional[float], cikti_yolu: Path) -> dict:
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

    _dortlu_birlestir(X, Y, Z, "HEDEF TARAMA", katsayi, cikti_yolu)

    s = katsayi if katsayi else 1.0
    return {
        "boy_x": round(float(X.max() - X.min()) * s, 2),
        "en_y": round(float(Y.max() - Y.min()) * s, 2),
        "yukseklik_z": round(float(Z.max() - Z.min()) * s, 2),
        "birim": "mm" if katsayi else "ham_birim",
    }


def stl_cok_acili_ozet_uret(stl_yolu: Path, cikti_yolu: Path) -> bool:
    """Mevcut CAD STL yüzeyinden yoğun nokta örnekleyip aynı 10 mm cetvelle 4 açılı PNG çizer."""
    if not stl_yolu.is_file():
        return False
    ham = stl_yolu.read_bytes()
    if len(ham) <= 84:
        return False
    import struct
    n_ucgen = struct.unpack("<I", ham[80:84])[0]
    if 84 + n_ucgen * 50 == len(ham):
        dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
        ucgenler = np.frombuffer(ham[84:], dtype=dt)["v"].astype(np.float64)
        # Büyük düz üçgenlerin içi boş görünmesin diye her üçgenden barycentric nokta örnekle
        rng = np.random.default_rng(7)
        n_ornek = max(1, min(40, int(18000 / max(n_ucgen, 1))))
        r1 = np.sqrt(rng.random((len(ucgenler), n_ornek, 1)))
        r2 = rng.random((len(ucgenler), n_ornek, 1))
        pts = (1 - r1) * ucgenler[:, 0:1, :] + r1 * (1 - r2) * ucgenler[:, 1:2, :] + r1 * r2 * ucgenler[:, 2:3, :]
        pts = pts.reshape(-1, 3)
    else:
        pts = _stl_noktalari_oku(stl_yolu)
    if len(pts) < 10:
        return False

    _dortlu_birlestir(pts[:, 0], pts[:, 1], pts[:, 2], "MEVCUT CAD", 1.0, cikti_yolu)
    return True
