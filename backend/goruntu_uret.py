"""
Parça Stüdyosu — Alan-Ağırlıklı 4 Açılı Görüntü Üretici ve 2.5B Oyuk/Kademe Analizcisi (goruntu_uret.py)

1. Üçgen alan-ağırlıklı yoğun yüzey örnekleme (~42.000 nokta):
   Hem `tarama_4aci.png` hem `cad_4aci.png` üzerinde dolu yüzeyler kesintisiz, delikler net boşluk görünür.
2. 2.5B Yükseklik Haritası (Heightmap) Oyuk ve Kademe Analizi (`oyuk_analizi`):
   Fotogrametri ağları içi boş kabuk (shell) olduğu için yatay kesit yerine üstten `Z_max(x, y)`
   yükseklik haritası kullanılır:
   - Hiç yüzey bulunmayan (`Z_max < 0`) kapalı iç bölgeler -> Boydan boya alt delikler (`boydan_boya_delikler`)
   - Üst yüzeyden aşağıda (`Z_max < Z_tepe - 1.2 mm`) kalan kapalı iç bölgeler -> Üst yüzey oyukları /
     kademeli yuvalar (`ust_yuzey_oyuklari`) + basamak derinliği (`basamak_derinlik_mm`).
"""

from __future__ import annotations

from collections import deque
import struct
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import ConvexHull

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


def _ucgenlerden_yogun_ornekle(ucgen_koseleri: np.ndarray, hedef_nokta: int = 42000) -> np.ndarray:
    if len(ucgen_koseleri) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    v0 = ucgen_koseleri[:, 0, :]
    v1 = ucgen_koseleri[:, 1, :]
    v2 = ucgen_koseleri[:, 2, :]
    alanlar = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
    toplam_alan = float(alanlar.sum())
    if toplam_alan <= 1e-12:
        return ucgen_koseleri.reshape(-1, 3)

    olasilik = alanlar / toplam_alan
    rng = np.random.default_rng(17)
    secilen_idx = rng.choice(len(ucgen_koseleri), size=hedef_nokta, replace=True, p=olasilik)
    r1 = np.sqrt(rng.random((hedef_nokta, 1)))
    r2 = rng.random((hedef_nokta, 1))
    return (
        (1.0 - r1) * v0[secilen_idx]
        + r1 * (1.0 - r2) * v1[secilen_idx]
        + r1 * r2 * v2[secilen_idx]
    )


def _rdp_sadelestir(P: np.ndarray, eps: float) -> np.ndarray:
    if len(P) < 3:
        return P
    a, b = P[0], P[-1]
    ab = b - a
    L2 = float(np.dot(ab, ab))
    if L2 < 1e-12:
        d = np.linalg.norm(P - a, axis=1)
    else:
        t = np.clip(((P - a) @ ab) / L2, 0.0, 1.0)
        proj = a + np.outer(t, ab)
        d = np.linalg.norm(P - proj, axis=1)
    i = int(np.argmax(d))
    if float(d[i]) > eps:
        sol = _rdp_sadelestir(P[: i + 1], eps)
        sag = _rdp_sadelestir(P[i:], eps)
        return np.vstack([sol[:-1], sag])
    return np.vstack([a, b])


def _kontur_ve_yan_cikinti_cikar(X_mm: np.ndarray, Y_mm: np.ndarray, Z_mm: np.ndarray) -> dict:
    """
    Taramadan:
    1) Gerçek 2B dış sınır poligonunu (`dis_kontur_xy` — kavisler ve açık yarıklar dahil),
    2) Tam kalınlıklı ana gövdenin pürüzsüz dış kabuk poligonunu (`ana_kabuk_xy` — yan orta-Z
       silindirleri hariç, açık yarık köprülenmiş kavisli sırt profili),
    3) Orta-Z yüksekliğinde yandan dışa taşan silindirik pim/kilit çıkıntılarını (`yan_cikintilar`)
    otomatik çıkarır.
    """
    x0 = X_mm - float(X_mm.min())
    y0 = Y_mm - float(Y_mm.min())
    z0 = Z_mm - float(Z_mm.min())
    boy = float(x0.max())
    en = float(y0.max())
    z_tepe = float(np.percentile(z0, 98))
    if boy < 3.0 or en < 3.0 or z_tepe < 1.0:
        return {"dis_kontur_xy": [], "ana_kabuk_xy": [], "yan_cikintilar": []}

    huc = max(min(boy, en) / 68.0, 0.8)
    pad = 3
    gw = int(np.ceil(boy / huc)) + 2 * pad + 1
    gh = int(np.ceil(en / huc)) + 2 * pad + 1
    mask = np.zeros((gh, gw), dtype=bool)
    z_min_g = np.full((gh, gw), 9999.0, dtype=np.float64)
    z_max_g = np.full((gh, gw), -9999.0, dtype=np.float64)

    ix = np.clip((x0 / huc).astype(np.int32) + pad, 0, gw - 1)
    iy = np.clip((y0 / huc).astype(np.int32) + pad, 0, gh - 1)
    mask[iy, ix] = True
    np.minimum.at(z_min_g, (iy, ix), z0)
    np.maximum.at(z_max_g, (iy, ix), z0)

    temiz = ndimage.binary_closing(mask, structure=np.ones((3, 3)))
    temiz = ndimage.binary_opening(temiz, structure=np.ones((2, 2)))
    lbl, n_lbl = ndimage.label(temiz)
    if n_lbl > 0:
        alanlar = ndimage.sum(temiz, lbl, range(1, n_lbl + 1))
        temiz = lbl == (int(np.argmax(alanlar)) + 1)

    # 1) Moore-Neighbor dış sınır takibi -> gerçek 2B kontur poligonu
    dis_kontur_xy: list[list[float]] = []
    ys, xs = np.where(temiz)
    if len(xs) >= 12:
        bas = (int(ys[0]), int(xs[0]))
        yonler = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]
        iz = [bas]
        cur = bas
        geri = 4
        for _ in range(gw * gh * 2):
            bulundu = False
            for k in range(1, 9):
                di = (geri + k) % 8
                ny, nx = cur[0] + yonler[di][0], cur[1] + yonler[di][1]
                if 0 <= ny < gh and 0 <= nx < gw and temiz[ny, nx]:
                    cur = (ny, nx)
                    geri = (di + 4) % 8
                    bulundu = True
                    break
            if not bulundu or cur == bas:
                break
            iz.append(cur)
        if len(iz) >= 8:
            pts_xy = np.array(
                [[np.clip((c[1] - pad) * huc, 0.0, boy), np.clip((c[0] - pad) * huc, 0.0, en)] for c in iz],
                dtype=np.float64,
            )
            eps = max(min(boy, en) * 0.024, 1.2)
            yari = len(pts_xy) // 2
            c1 = _rdp_sadelestir(pts_xy[: yari + 1], eps)
            c2 = _rdp_sadelestir(pts_xy[yari:], eps)
            birlesik = np.vstack([c1[:-1], c2[:-1]])
            if len(birlesik) >= 4:
                dis_kontur_xy = [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in birlesik]

    # 2) Dört dış kenardan içeri doğru dar kulak/pim çıkıntılarını ana gövdeden ayır
    # (Sadece dış kenarlardan içeri doğru ilerler; böylece gövde ortasındaki dar boğazları kesmez!)
    satir_gen = temiz.sum(axis=1) * huc
    sutun_gen = temiz.sum(axis=0) * huc
    ana_mask = temiz.copy()
    for r in range(gh):
        if satir_gen[r] == 0:
            continue
        if satir_gen[r] < boy * 0.32:
            ana_mask[r, :] = False
        else:
            break
    for r in range(gh - 1, -1, -1):
        if satir_gen[r] == 0:
            continue
        if satir_gen[r] < boy * 0.32:
            ana_mask[r, :] = False
        else:
            break
    for c in range(gw):
        if sutun_gen[c] == 0:
            continue
        if sutun_gen[c] < en * 0.24:
            ana_mask[:, c] = False
        else:
            break
    for c in range(gw - 1, -1, -1):
        if sutun_gen[c] == 0:
            continue
        if sutun_gen[c] < en * 0.24:
            ana_mask[:, c] = False
        else:
            break
    ana_mask_temiz = ndimage.binary_opening(ana_mask, structure=np.ones((2, 2)))
    if int(ana_mask_temiz.sum()) >= int(temiz.sum()) * 0.45:
        ana_mask = ana_mask_temiz
    else:
        ana_mask = temiz.copy()

    ana_kabuk_xy: list[list[float]] = []
    gy, gx = np.where(ana_mask)
    if len(gx) >= 15:
        govde_pts = np.column_stack([
            np.clip((gx - pad) * huc, 0.0, boy),
            np.clip((gy - pad) * huc, 0.0, en),
        ])
        try:
            hull = ConvexHull(govde_pts)
            h_pts = govde_pts[hull.vertices]
            min_adim = max(min(boy, en) * 0.045, 2.2)
            sec = [h_pts[0]]
            for pt in h_pts[1:]:
                if float(np.linalg.norm(pt - sec[-1])) >= min_adim:
                    sec.append(pt)
            if len(sec) >= 4:
                ana_kabuk_xy = [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in sec]
        except Exception:
            pass

    # 3) Ana gövde dışına taşan gerçek yan çıkıntıları tespit et (örn. alt/yan silindirik kilit pimi)
    yan_aday = temiz & (~ndimage.binary_dilation(ana_mask, iterations=1))
    yan_cikintilar: list[dict] = []
    ylbl, yn = ndimage.label(yan_aday)
    for li in range(1, yn + 1):
        bol = ylbl == li
        alan_mm2 = float(bol.sum()) * (huc ** 2)
        if alan_mm2 < 35.0:
            continue
        by, bx = np.where(bol)
        x_min_b = max(0.0, float((bx.min() - pad) * huc))
        x_max_b = min(boy, float((bx.max() - pad + 1) * huc))
        y_min_b = max(0.0, float((by.min() - pad) * huc))
        y_max_b = min(en, float((by.max() - pad + 1) * huc))
        gecerli_z = mask & bol
        if int(gecerli_z.sum()) < 3:
            continue
        z_alt = float(np.percentile(z_min_g[gecerli_z], 10))
        z_ust = float(np.percentile(z_max_g[gecerli_z], 90))
        dx_b = round(x_max_b - x_min_b, 1)
        dy_b = round(y_max_b - y_min_b, 1)
        dz_b = round(z_ust - z_alt, 1)
        yon = (
            "alt kenardan (-Y, Y=0 yönüne) dışa taşan çıkıntı"
            if y_min_b < 2.5
            else "üst kenardan (+Y) dışa taşan çıkıntı"
            if y_max_b > en - 2.5
            else "sol kenardan (-X) dışa taşan çıkıntı"
            if x_min_b < 2.5
            else "sağ kenardan (+X) dışa taşan çıkıntı"
        )
        yan_cikintilar.append({
            "yon": yon,
            "x_aralik_mm": [round(x_min_b, 1), round(x_max_b, 1)],
            "y_aralik_mm": [round(y_min_b, 1), round(y_max_b, 1)],
            "z_aralik_mm": [round(max(0.0, z_alt), 1), round(min(z_tepe, z_ust), 1)],
            "merkez_x_mm": round(0.5 * (x_min_b + x_max_b), 1),
            "merkez_y_mm": round(0.5 * (y_min_b + y_max_b), 1),
            "merkez_z_mm": round(0.5 * (z_alt + z_ust), 1),
            "yaklasik_cap_mm": round(max(dx_b if "Y" in yon else dy_b, dz_b), 1),
            "cikinti_uzunluk_mm": round(dy_b if "Y" in yon else dx_b, 1),
        })

    return {
        "dis_kontur_xy": dis_kontur_xy,
        "ana_kabuk_xy": ana_kabuk_xy,
        "yan_cikintilar": yan_cikintilar,
    }


def _yukseklik_haritasi_oyuk_analizi(X_mm: np.ndarray, Y_mm: np.ndarray, Z_mm: np.ndarray) -> dict:
    """Üstten Z_max(x, y) haritasıyla boydan boya delikleri ve kademeli üst yuvaları çıkarır."""
    x0 = X_mm - float(X_mm.min())
    y0 = Y_mm - 0.5 * float(Y_mm.max() + Y_mm.min())
    z0 = Z_mm - float(Z_mm.min())

    boy = float(x0.max())
    en = float(np.ptp(y0))
    z_tepe = float(np.percentile(z0, 97))
    if boy < 2.0 or en < 2.0 or z_tepe < 0.5:
        return {"ust_yuzey_oyuklari": [], "boydan_boya_delikler": []}

    huc = max(min(boy, en) / 48.0, 0.55)
    gw = int(np.ceil(boy / huc)) + 5
    gh = int(np.ceil(en / huc)) + 5
    z_grid = np.full((gh, gw), -1.0, dtype=np.float64)

    ix = np.clip((x0 / huc).astype(np.int32) + 2, 0, gw - 1)
    iy = np.clip(((y0 + en * 0.5) / huc).astype(np.int32) + 2, 0, gh - 1)
    np.maximum.at(z_grid, (iy, ix), z0)

    def kapali_ic_bolgeler(dolu_maske: np.ndarray, derinlik_hesapla: bool) -> list[dict]:
        dis = np.zeros_like(dolu_maske)
        kuyruk: deque[tuple[int, int]] = deque()
        for x in range(gw):
            for y in (0, gh - 1):
                if not dolu_maske[y, x] and not dis[y, x]:
                    dis[y, x] = True
                    kuyruk.append((y, x))
        for y in range(gh):
            for x in (0, gw - 1):
                if not dolu_maske[y, x] and not dis[y, x]:
                    dis[y, x] = True
                    kuyruk.append((y, x))
        while kuyruk:
            cy, cx = kuyruk.popleft()
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < gh and 0 <= nx < gw and not dolu_maske[ny, nx] and not dis[ny, nx]:
                    dis[ny, nx] = True
                    kuyruk.append((ny, nx))

        ic = (~dolu_maske) & (~dis)
        ziyaret = np.zeros_like(ic)
        sonuclar: list[dict] = []
        for y in range(gh):
            for x in range(gw):
                if not ic[y, x] or ziyaret[y, x]:
                    continue
                qq: deque[tuple[int, int]] = deque([(y, x)])
                ziyaret[y, x] = True
                hucreler: list[tuple[int, int]] = []
                while qq:
                    vy, vx = qq.popleft()
                    hucreler.append((vy, vx))
                    for ny, nx in ((vy - 1, vx), (vy + 1, vx), (vy, vx - 1), (vy, vx + 1)):
                        if 0 <= ny < gh and 0 <= nx < gw and ic[ny, nx] and not ziyaret[ny, nx]:
                            ziyaret[ny, nx] = True
                            qq.append((ny, nx))
                alan = len(hucreler) * (huc ** 2)
                if alan < 5.0:
                    continue
                hy = np.array([c[0] for c in hucreler], dtype=np.int32)
                hx = np.array([c[1] for c in hucreler], dtype=np.int32)
                kayit = {
                    "sol_kenardan_x_mm": round(float((hx.mean() - 2 + 0.5) * huc), 1),
                    "merkez_y_mm": round(float((hy.mean() - 2 + 0.5) * huc - en * 0.5), 1),
                    "yaklasik_cap_mm": round(float(2.0 * np.sqrt(alan / np.pi)), 1),
                }
                if derinlik_hesapla:
                    zs = z_grid[hy, hx]
                    raf = zs[(zs > 0.2) & (zs < z_tepe - 1.0)]
                    if len(raf) >= 12:
                        kayit["basamak_derinlik_mm"] = round(z_tepe - float(np.median(raf)), 1)
                sonuclar.append(kayit)
        sonuclar.sort(key=lambda r: r["sol_kenardan_x_mm"])
        return sonuclar

    ust_esik = max(z_tepe - max(1.2, z_tepe * 0.18), 0.5)
    # Üstten görünüm bounding-box doluluk oranı + 24x14 kaba 2B siluet haritası (X: 0..boy, Y: 0..en)
    ic_grid = z_grid[2:-2, 2:-2]
    ust_doluluk_yuzde = round(100.0 * float((ic_grid >= 0.0).mean()), 1) if ic_grid.size > 0 else 100.0
    siluet_satirlari: list[str] = []
    if ic_grid.size > 0:
        dolu_xy = ic_grid >= 0.0
        sh, sw = dolu_xy.shape
        n_satir, n_sutun = 12, 24
        for r in range(n_satir - 1, -1, -1):  # Üstten (Y=en) alta (Y=0)
            y1 = int(r * sh / n_satir)
            y2 = max(y1 + 1, int((r + 1) * sh / n_satir))
            y_mm = round((r + 0.5) * en / n_satir, 0)
            satir = []
            for c in range(n_sutun):
                x1 = int(c * sw / n_sutun)
                x2 = max(x1 + 1, int((c + 1) * sw / n_sutun))
                satir.append("#" if float(dolu_xy[y1:y2, x1:x2].mean()) >= 0.35 else ".")
            siluet_satirlari.append(f"Y={int(y_mm):3d}mm | {''.join(satir)}")
    return {
        "ust_yuzey_oyuklari": kapali_ic_bolgeler(z_grid >= ust_esik, derinlik_hesapla=True),
        "boydan_boya_delikler": kapali_ic_bolgeler(z_grid >= 0.0, derinlik_hesapla=False),
        "ust_gorunum_doluluk_yuzde": ust_doluluk_yuzde,
        "ust_siluet_haritasi": siluet_satirlari,
        **_kontur_ve_yan_cikinti_cikar(X_mm, Y_mm, Z_mm),
    }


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

    adim_x = _uygun_adim(du)
    val = 0.0
    while val <= du + 1e-6:
        x_pos = int(ofset_x + val * s)
        draw.line([(x_pos, kenar_ust), (x_pos, yukseklik - kenar_alt)], fill=(36, 42, 54))
        val += adim_x

    adim_y = _uygun_adim(dv)
    val = 0.0
    while val <= dv + 1e-6:
        y_pos = int(alt_y_sifir - val * s)
        draw.line([(kenar_sol, y_pos), (genislik - kenar_sag, y_pos)], fill=(36, 42, 54))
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


def _dortlu_birlestir(
    X: np.ndarray,
    Y: np.ndarray,
    Z: np.ndarray,
    etiket_onek: str,
    katsayi: Optional[float],
    cikti_yolu: Path,
) -> None:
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
    if len(veri["ucgenler"]) > 0:
        FV = np.array([[k[0] for k in u[1]] for u in veri["ucgenler"]], dtype=np.int32)
        pts = _ucgenlerden_yogun_ornekle(V[FV], hedef_nokta=42000)
    else:
        pts = V

    zd = analiz["zemin_duzlemi"]
    merkez = np.array(zd["merkez"], dtype=np.float64)
    normal = np.array(zd["normal"], dtype=np.float64)
    e1 = np.array(zd["e1"], dtype=np.float64)
    e2 = np.array(zd["e2"], dtype=np.float64)

    U = (pts - merkez) @ e1
    W = (pts - merkez) @ e2
    H = (pts - merkez) @ normal

    U_v = (V - merkez) @ e1
    W_v = (V - merkez) @ e2
    en_iyi_derece = 0
    en_iyi_alan = float("inf")
    for derece in range(180):
        aci = np.radians(derece)
        ca, sa = float(np.cos(aci)), float(np.sin(aci))
        ru = U_v * ca + W_v * sa
        rw = -U_v * sa + W_v * ca
        alan = float((ru.max() - ru.min()) * (rw.max() - rw.min()))
        if alan < en_iyi_alan:
            en_iyi_alan = alan
            en_iyi_derece = derece

    aci = np.radians(en_iyi_derece)
    ca, sa = float(np.cos(aci)), float(np.sin(aci))
    X = U * ca + W * sa
    Y = -U * sa + W * ca
    if float(Y.max() - Y.min()) > float(X.max() - X.min()):
        X, Y = Y, -X
    Z = H - (0.0 if analiz["zemin_temizlendi"] else float(H.min()))

    _dortlu_birlestir(X, Y, Z, "HEDEF TARAMA", katsayi, cikti_yolu)

    s = katsayi if katsayi else 1.0
    oyuk = _yukseklik_haritasi_oyuk_analizi(X * s, Y * s, Z * s) if katsayi else None
    return {
        "boy_x": round(float(X.max() - X.min()) * s, 2),
        "en_y": round(float(Y.max() - Y.min()) * s, 2),
        "yukseklik_z": round(float(Z.max() - Z.min()) * s, 2),
        "birim": "mm" if katsayi else "ham_birim",
        "oyuk_analizi": oyuk,
    }


def stl_cok_acili_ozet_uret(stl_yolu: Path, cikti_yolu: Path) -> bool:
    if not stl_yolu.is_file():
        return False
    ham = stl_yolu.read_bytes()
    if len(ham) <= 84:
        return False
    n_ucgen = struct.unpack("<I", ham[80:84])[0]
    if 84 + n_ucgen * 50 == len(ham):
        dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
        ucgenler = np.frombuffer(ham[84:], dtype=dt)["v"].astype(np.float64)
        pts = _ucgenlerden_yogun_ornekle(ucgenler, hedef_nokta=42000)
    else:
        pts = _stl_noktalari_oku(stl_yolu)
    if len(pts) < 10:
        return False

    _dortlu_birlestir(pts[:, 0], pts[:, 1], pts[:, 2], "MEVCUT CAD", 1.0, cikti_yolu)
    return True
