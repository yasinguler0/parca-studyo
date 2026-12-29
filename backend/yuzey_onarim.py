"""
Parça Stüdyosu — Çok Açılı Fotoğraf Rehberli Yüzey Restorasyonu, Kâğıt Çapağı Tıraşlama
ve Deterministik 3B Geometrik Özellik Yakalayıcı (yuzey_onarim.py)

Bu modül iki temel sorunu matematiksel olarak çözer:
1. Yüzey Restorasyonu (`yuzey_onar_ve_tirasla`):
   - Ham taramada silinen masa/kâğıt düzleminin gölgesiz (%85 parlaklık dilimi) RGB rengini öğrenir;
     parçanın alt/yan sınırında kalan beyaz kâğıt çapaklarını ve masa birleşim dudağını soyar.
   - 22 halkalı vektörel Çift Taraflı Normal Filtreleme (Bilateral Normal Filtering) + teğetsel düzenli
     köşe entegrasyonu ile parlak/siyah yüzeylerdeki portakal kabuğu dalgalanmasını kenarları eritmeden giderir.
   - Çok açılı fotoğraflardan AI tarafından doğrulanan düzlemsel yüzeyleri (üst düzlem ve düz yan duvarlar)
     aşındırılmış çekirdek + 22 halkalı smoothstep (3w²-2w³) difüzyon ağırlığıyla testere dişi oluşturmadan
     ayna gibi düzler; UV renk dokusunu (%100 renkli görünüm) koruyarak `onarilmis_<ad>.obj` üretir.
2. Deterministik Geometrik Özellik Çıkarıcı (`geometrik_kumpas_adaylarini_cikar`):
   - AI'ın uzayda hayali (X, Y, Z) koordinatı tahmin edip yanlış yeri (ör. kilit silindiri yerine ana gövdeyi,
     yarık derinliği yerine ön burun kavisini) ölçtürmesini önlemek için 3B ağ üzerindeki gerçek fiziksel
     özellikleri (Dış Zarf, Yandan Taşan Silindirik Çıkıntılar [Çap + Çıkıntı Boyu], Açık Yarıklar / Kanallar
     [İç Boşluk + Ağızdan Dibe Tam Derinlik + Kol Et Kalınlığı + varsa Yarık İçi Kilit Pimi Çapı] ve
     İç Delikler) tam köşe indeksleriyle (`kose_1_idx`, `kose_2_idx`) önceden çıkarır.
"""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image
from scipy import ndimage

from backend.geometri import _obj_ayristir, kaynak_obj_bul, taramayi_analiz_et_ve_temizle
from backend.projeler import json_oku, json_yaz, simdi_iso

ONARILMIS_ONEK = "onarilmis_"
ONARIM_META_DOSYASI = "yuzey_onarim_meta.json"


def _ucgen_ve_kose_renklerini_oku(veri: dict, tarama_klasoru: Path) -> tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """Doku dosyasından (`*_tex0.png`) her üçgenin ve her köşenin gerçek RGB (0..1) rengini örnekler."""
    tex_adaylar = sorted(tarama_klasoru.glob("*_tex0.png")) + sorted(tarama_klasoru.glob("*.png")) + sorted(
        tarama_klasoru.glob("*.jpg")
    )
    if not tex_adaylar or len(veri["VT"]) == 0:
        return None, None
    try:
        im = np.asarray(Image.open(tex_adaylar[0]).convert("RGB"), dtype=np.float32) / 255.0
    except Exception:
        return None, None

    H, W, _ = im.shape
    VT = veri["VT"]
    n_f = len(veri["ucgenler"])
    n_v = len(veri["V"])
    f_rgb = np.zeros((n_f, 3), dtype=np.float32)
    v_rgb = np.zeros((n_v, 3), dtype=np.float64)
    v_say = np.zeros(n_v, dtype=np.float64)

    # Vektörel UV örnekleme (üçgenlerin 3 köşesi)
    vi_0 = np.empty(n_f, dtype=np.int32)
    vi_1 = np.empty(n_f, dtype=np.int32)
    vi_2 = np.empty(n_f, dtype=np.int32)
    vt_0 = np.zeros(n_f, dtype=np.int32)
    vt_1 = np.zeros(n_f, dtype=np.int32)
    vt_2 = np.zeros(n_f, dtype=np.int32)
    vt_var = np.ones(n_f, dtype=bool)

    n_vt = len(VT)
    for fi, (_, ks) in enumerate(veri["ucgenler"]):
        vi_0[fi], vi_1[fi], vi_2[fi] = ks[0][0], ks[1][0], ks[2][0]
        t0, t1, t2 = ks[0][1], ks[1][1], ks[2][1]
        if t0 is not None and t1 is not None and t2 is not None and 0 <= t0 < n_vt and 0 <= t1 < n_vt and 0 <= t2 < n_vt:
            vt_0[fi], vt_1[fi], vt_2[fi] = t0, t1, t2
        else:
            vt_var[fi] = False

    if np.any(vt_var):
        uv_ort = (VT[vt_0[vt_var]] + VT[vt_1[vt_var]] + VT[vt_2[vt_var]]) / 3.0
        px = np.clip((uv_ort[:, 0] * (W - 1)).astype(np.int32), 0, W - 1)
        py = np.clip(((1.0 - uv_ort[:, 1]) * (H - 1)).astype(np.int32), 0, H - 1)
        f_rgb[vt_var] = im[py, px]

        for vi_dizi, vt_dizi in ((vi_0[vt_var], vt_0[vt_var]), (vi_1[vt_var], vt_1[vt_var]), (vi_2[vt_var], vt_2[vt_var])):
            uv_k = VT[vt_dizi]
            kx = np.clip((uv_k[:, 0] * (W - 1)).astype(np.int32), 0, W - 1)
            ky = np.clip(((1.0 - uv_k[:, 1]) * (H - 1)).astype(np.int32), 0, H - 1)
            np.add.at(v_rgb, vi_dizi, im[ky, kx])
            np.add.at(v_say, vi_dizi, 1.0)

    v_rgb /= np.maximum(v_say[:, None], 1.0)
    return f_rgb, v_rgb.astype(np.float32)


def _komsuluk_kur(FV: np.ndarray, n_v: int) -> tuple[list[list[int]], np.ndarray]:
    """Üçgen-üçgen komşuluğu ve açık sınır üçgeni maskesini döndürür."""
    kenar_ucgen: dict[tuple[int, int], list[int]] = {}
    for fi, (a, b, c) in enumerate(FV):
        ia, ib, ic = int(a), int(b), int(c)
        for u, v in ((ia, ib), (ib, ic), (ic, ia)):
            k = (u, v) if u < v else (v, u)
            kenar_ucgen.setdefault(k, []).append(fi)
    f_komsu: list[list[int]] = [[] for _ in range(len(FV))]
    sinir_ucgen = np.zeros(len(FV), dtype=bool)
    for flist in kenar_ucgen.values():
        if len(flist) == 1:
            sinir_ucgen[flist[0]] = True
        elif len(flist) == 2:
            f0, f1 = flist
            f_komsu[f0].append(f1)
            f_komsu[f1].append(f0)
    return f_komsu, sinir_ucgen


def _golgesiz_kagit_rengi_ogren(tarama_klasoru: Path, analiz: dict) -> np.ndarray:
    """Ham taramada RANSAC tarafından masa/altlık kâğıdı olarak ayrılan üçgenlerin gölgesiz RGB rengini bulur."""
    kaynak = kaynak_obj_bul(tarama_klasoru)
    if kaynak is None or not analiz.get("zemin_duzlemi"):
        return np.array([0.75, 0.75, 0.75], dtype=np.float32)
    ham_veri = _obj_ayristir(kaynak)
    ham_rgb, _ = _ucgen_ve_kose_renklerini_oku(ham_veri, tarama_klasoru)
    if ham_rgb is None or len(ham_veri["ucgenler"]) == 0:
        return np.array([0.75, 0.75, 0.75], dtype=np.float32)

    zd = analiz["zemin_duzlemi"]
    ham_FV = np.array([[k[0] for k in u[1]] for u in ham_veri["ucgenler"]], dtype=np.int32)
    ham_h = ((ham_veri["V"] - np.array(zd["merkez"])) @ np.array(zd["normal"]))[ham_FV].mean(axis=1)
    kagit_mask = np.abs(ham_h) < (float(zd["tolerans"]) * 1.6)
    if int(kagit_mask.sum()) < 30:
        return np.array([0.75, 0.75, 0.75], dtype=np.float32)
    aday = ham_rgb[kagit_mask]
    par = aday.mean(axis=1)
    p85 = float(np.percentile(par, 85))
    acik = aday[par >= p85 * 0.92]
    return np.median(acik if len(acik) > 0 else aday, axis=0).astype(np.float32)


def _onarilmis_obj_yaz(
    veri: dict,
    yeni_V_dunya: np.ndarray,
    secili_ucgen_indeksleri: np.ndarray,
    cikti_yolu: Path,
) -> None:
    """Seçilen (çapaktan arındırılmış) üçgenleri ve ütülenmiş köşeleri UV dokusunu %100 koruyarak OBJ yazar."""
    eski_yeni_v: dict[int, int] = {}
    eski_yeni_vt: dict[int, int] = {}
    yeni_v_satirlari: list[str] = []
    yeni_vt_satirlari: list[str] = []
    yuz_satirlari: list[str] = []
    son_mtl: Optional[str] = None

    vt_kaynak = veri["vt_satirlari"]
    ucgenler = veri["ucgenler"]

    for idx in secili_ucgen_indeksleri:
        mtl, koseler = ucgenler[int(idx)]
        if mtl and mtl != son_mtl:
            yuz_satirlari.append(mtl)
            son_mtl = mtl
        kose_metin: list[str] = []
        for vi, vti, _ in koseler:
            y_vi = eski_yeni_v.get(vi)
            if y_vi is None:
                y_vi = len(yeni_v_satirlari) + 1
                eski_yeni_v[vi] = y_vi
                vx, vy, vz = yeni_V_dunya[vi]
                yeni_v_satirlari.append(f"v {vx:.6f} {vy:.6f} {vz:.6f}")
            if vti is not None and 0 <= vti < len(vt_kaynak):
                y_vti = eski_yeni_vt.get(vti)
                if y_vti is None:
                    y_vti = len(yeni_vt_satirlari) + 1
                    eski_yeni_vt[vti] = y_vti
                    yeni_vt_satirlari.append(vt_kaynak[vti])
                kose_metin.append(f"{y_vi}/{y_vti}")
            else:
                kose_metin.append(f"{y_vi}")
        yuz_satirlari.append("f " + " ".join(kose_metin))

    satirlar: list[str] = ["# Yuzey onarimi ve kagit capagi tiraslamasi uygulanmis dokulu 3B parca agi"]
    if veri["mtllib"]:
        satirlar.append(veri["mtllib"])
    satirlar.extend(yeni_v_satirlari)
    satirlar.extend(yeni_vt_satirlari)
    satirlar.extend(yuz_satirlari)
    cikti_yolu.write_text("\n".join(satirlar) + "\n", encoding="utf-8")


def yuzey_onar_ve_tirasla(
    tarama_klasoru: Path,
    recete: Optional[dict] = None,
    zorla: bool = False,
) -> dict:
    """
    `temiz_<ad>.obj` ağını okuyup kâğıt çapağını soyar, çift taraflı normal filtreleme ve
    yumuşak difüzyonlu düzlem ütüleme uygulayarak `onarilmis_<ad>.obj` üretir.
    `recete` (isteğe bağlı AI yüzey reçetesi):
      - ust_yuzey_duzlem_mi (bool, varsayılan True: geniş düz üst yüzey varsa ütüle)
      - yan_duz_duvarlar (list[str], örn. ['+X', '-X', '+Y', '-Y'])
      - kagit_etek_tirasla (bool, varsayılan True)
      - puruz_giderme_turu (int, varsayılan 22)
    """
    analiz = taramayi_analiz_et_ve_temizle(tarama_klasoru)
    kaynak = kaynak_obj_bul(tarama_klasoru)
    assert kaynak is not None

    onarilmis_ad = f"{ONARILMIS_ONEK}{kaynak.name}"
    onarilmis_yolu = tarama_klasoru / onarilmis_ad
    meta_yolu = tarama_klasoru / ONARIM_META_DOSYASI

    olcek = json_oku(tarama_klasoru / "olcek.json", None)
    s0 = float(olcek["olcek_katsayisi"]) if olcek and olcek.get("olcek_katsayisi") else None
    if s0 is None or s0 <= 0:
        # Henüz ölçek girilmemişse parça boyunu geçici ~80 mm kabul ederek mm-ölçekli filtre yarıçapı kur
        ham_boy = max(float(analiz["parca_ham_boyut"][0]), 1e-4)
        s0 = 80.0 / ham_boy

    recete = recete or {}
    recete_imza = (
        f"{round(s0, 3)}|{recete.get('ust_yuzey_duzlem_mi', 'oto')}|"
        f"{','.join(sorted(recete.get('yan_duz_duvarlar') or ['oto']))}|"
        f"{recete.get('kagit_etek_tirasla', True)}|{recete.get('puruz_giderme_turu', 22)}"
    )

    if not zorla and onarilmis_yolu.is_file() and meta_yolu.is_file():
        mevcut = json_oku(meta_yolu, {})
        if mevcut.get("imza") == recete_imza and mevcut.get("kaynak_mtime") == analiz.get("kaynak_mtime"):
            return mevcut

    obb = analiz["obb_cerceve"]
    merkez = np.array(obb["merkez"], dtype=np.float64)
    R = np.vstack([obb["eksen_x"], obb["eksen_y"], obb["eksen_z"]]).astype(np.float64)
    min_uvw = np.array(obb["min_xyz"], dtype=np.float64)

    temiz_veri = _obj_ayristir(tarama_klasoru / analiz["temiz_obj"])
    V_dunya = temiz_veri["V"]
    V_mm = ((V_dunya - merkez) @ R.T - min_uvw) * s0
    FV0 = np.array([[k[0] for k in u[1]] for u in temiz_veri["ucgenler"]], dtype=np.int32)
    n_f0 = len(FV0)
    n_v = len(V_mm)

    f_rgb, _ = _ucgen_ve_kose_renklerini_oku(temiz_veri, tarama_klasoru)
    kagit_rgb = _golgesiz_kagit_rengi_ogren(tarama_klasoru, analiz)

    # 1) Kâğıt çapağı ve masa birleşim eteği soyma
    f_komsu0, sinir0 = _komsuluk_kur(FV0, n_v)
    tri0 = V_mm[FV0]
    mer0 = tri0.mean(axis=1)
    ham0 = np.cross(tri0[:, 1] - tri0[:, 0], tri0[:, 2] - tri0[:, 0])
    fn0 = ham0 / np.maximum(np.linalg.norm(ham0, axis=1, keepdims=True), 1e-9)
    z_max = max(2.0, float(V_mm[:, 2].max()))

    aktif = np.ones(n_f0, dtype=bool)
    if recete.get("kagit_etek_tirasla", True):
        parlaklik = f_rgb.mean(axis=1) if f_rgb is not None else np.zeros(n_f0, dtype=np.float32)
        doygunluk = (f_rgb.max(axis=1) - f_rgb.min(axis=1)) if f_rgb is not None else np.ones(n_f0, dtype=np.float32)
        kagit_fark = (
            np.linalg.norm(f_rgb - kagit_rgb[None, :], axis=1)
            if f_rgb is not None
            else np.ones(n_f0, dtype=np.float32)
        )
        ust_m = mer0[:, 2] > (z_max * 0.45)
        parca_parlaklik = float(np.median(parlaklik[ust_m])) if np.any(ust_m) else 0.25
        renk_kontrast = abs(float(kagit_rgb.mean()) - parca_parlaklik)

        mevcut_sinir = sinir0.copy()
        for _ in range(28):
            adaylar = np.where(aktif & mevcut_sinir)[0]
            if len(adaylar) == 0:
                break
            zf = mer0[adaylar, 2]
            nz = np.abs(fn0[adaylar, 2])
            yatay_etek = (zf < min(3.0, z_max * 0.11)) & (nz > 0.45)
            kagit_etek = np.zeros(len(adaylar), dtype=bool)
            if f_rgb is not None and renk_kontrast > 0.16:
                parlak_fark = np.abs(parlaklik[adaylar] - float(kagit_rgb.mean())) < 0.24
                govdeden_farkli = np.abs(parlaklik[adaylar] - parca_parlaklik) > 0.16
                kagit_etek = (
                    (kagit_fark[adaylar] < 0.30)
                    & parlak_fark
                    & govdeden_farkli
                    & (doygunluk[adaylar] < 0.15)
                    & ((zf < z_max * 0.36) | ((zf < z_max * 0.55) & (fn0[adaylar, 2] < -0.15)))
                )
            sil = adaylar[yatay_etek | kagit_etek]
            if len(sil) == 0:
                break
            aktif[sil] = False
            yeni_s = np.zeros(n_f0, dtype=bool)
            for fi in sil:
                for nb in f_komsu0[fi]:
                    if aktif[nb]:
                        yeni_s[nb] = True
            mevcut_sinir = (mevcut_sinir & aktif) | yeni_s

    # En büyük bağlı bileşeni tut (kopuk kırıntılar temizlensin)
    ziyaret = np.zeros(n_f0, dtype=bool)
    en_buyuk: list[int] = []
    for bas in np.where(aktif)[0]:
        if ziyaret[bas]:
            continue
        q = deque([int(bas)])
        ziyaret[bas] = True
        g = [int(bas)]
        while q:
            c = q.popleft()
            for nb in f_komsu0[c]:
                if aktif[nb] and not ziyaret[nb]:
                    ziyaret[nb] = True
                    q.append(nb)
                    g.append(nb)
        if len(g) > len(en_buyuk):
            en_buyuk = g

    secili_idx = np.asarray(sorted(en_buyuk), dtype=np.int32)
    FV_t = FV0[secili_idx]
    n_f = len(FV_t)
    f_komsu, sinir_f = _komsuluk_kur(FV_t, n_v)

    # 2) Vektörel Çift Taraflı Normal Filtreleme + Teğetsel Düzenli Köşe Entegrasyonu
    cift_a: list[int] = []
    cift_b: list[int] = []
    for fi, nbs in enumerate(f_komsu):
        for nb in nbs:
            cift_a.append(fi)
            cift_b.append(nb)
    fa_idx = np.asarray(cift_a, dtype=np.int32)
    fb_idx = np.asarray(cift_b, dtype=np.int32)

    Y = V_mm.copy()
    tri = Y[FV_t]
    ham = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    alan = np.maximum(0.5 * np.linalg.norm(ham, axis=1), 1e-8)
    filt_n = ham / (2.0 * alan[:, None])

    normal_turu = int(np.clip(recete.get("puruz_giderme_turu", 22), 6, 36))
    iki_sigma_r2 = 2.0 * (0.34 ** 2)
    if len(fa_idx) > 0:
        for _ in range(normal_turu):
            nd2 = np.sum((filt_n[fa_idx] - filt_n[fb_idx]) ** 2, axis=1)
            w_e = alan[fb_idx] * np.exp(-nd2 / iki_sigma_r2)
            top = filt_n * alan[:, None]
            np.add.at(top, fa_idx, w_e[:, None] * filt_n[fb_idx])
            filt_n = top / np.maximum(np.linalg.norm(top, axis=1, keepdims=True), 1e-9)

    v_a_list: list[int] = []
    v_b_list: list[int] = []
    for a, b, c in FV_t:
        ia, ib, ic = int(a), int(b), int(c)
        v_a_list.extend((ia, ib, ib, ic, ic, ia))
        v_b_list.extend((ib, ia, ic, ib, ia, ic))
    va_idx = np.asarray(v_a_list, dtype=np.int32)
    vb_idx = np.asarray(v_b_list, dtype=np.int32)
    v_derece = np.maximum(np.bincount(va_idx, minlength=n_v).astype(np.float64), 1.0)

    fv_duz = FV_t.reshape(-1)
    alan_3 = np.repeat(alan, 3)
    fn_3 = np.repeat(filt_n, 3, axis=0)
    v_alan_top = np.maximum(np.bincount(fv_duz, weights=alan_3, minlength=n_v), 1e-9)

    vn = np.zeros((n_v, 3), dtype=np.float64)
    np.add.at(vn, fv_duz, alan_3[:, None] * fn_3)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-9)
    aktif_kose = np.bincount(fv_duz, minlength=n_v) > 0

    for _ in range(26):
        c_f = Y[FV_t].mean(axis=1)
        c_3 = np.repeat(c_f, 3, axis=0)
        skaler = np.einsum("ij,ij->i", c_3 - Y[fv_duz], fn_3)
        kayma_n = np.zeros_like(Y)
        np.add.at(kayma_n, fv_duz, (alan_3 * skaler)[:, None] * fn_3)
        kayma_n /= v_alan_top[:, None]

        komsu_ort = np.zeros_like(Y)
        np.add.at(komsu_ort, va_idx, Y[vb_idx])
        komsu_ort /= v_derece[:, None]
        lap = komsu_ort - Y
        lap_teget = lap - (np.einsum("ij,ij->i", lap, vn)[:, None] * vn)
        Y[aktif_kose] += 0.52 * kayma_n[aktif_kose] + 0.15 * lap_teget[aktif_kose]

    # 3) Yumuşak Difüzyonlu (Smoothstep 3w²-2w³) Düzlem Ütüleme (testere dişi sıfır!)
    tri_s = Y[FV_t]
    mer_s = tri_s.mean(axis=1)
    ham_s = np.cross(tri_s[:, 1] - tri_s[:, 0], tri_s[:, 2] - tri_s[:, 0])
    alan_s = np.maximum(0.5 * np.linalg.norm(ham_s, axis=1), 1e-8)
    fn_s = ham_s / (2.0 * alan_s[:, None])
    toplam_alan = float(alan_s.sum())
    utulenen_duzlemler: list[str] = []

    def _smoothstep_duzlem_utule(aday_mask: np.ndarray, eksen_i: int, etiket: str) -> None:
        if float(alan_s[aday_mask].sum()) < toplam_alan * 0.045:
            return
        # En büyük bağlı düzlem yamasını bul (ayrı basamakları tek düzleme birleştirmesin!)
        f_z = np.zeros(n_f, dtype=bool)
        en_buyuk_yama: list[int] = []
        en_buyuk_alan = 0.0
        for bas in np.where(aday_mask)[0]:
            if f_z[bas]:
                continue
            q = deque([int(bas)])
            f_z[bas] = True
            ym = [int(bas)]
            ya = float(alan_s[bas])
            while q:
                c = q.popleft()
                for nb in f_komsu[c]:
                    if aday_mask[nb] and not f_z[nb] and abs(float(mer_s[nb, eksen_i] - mer_s[c, eksen_i])) < 0.65:
                        f_z[nb] = True
                        q.append(nb)
                        ym.append(nb)
                        ya += float(alan_s[nb])
            if ya > en_buyuk_alan:
                en_buyuk_alan = ya
                en_buyuk_yama = ym

        if en_buyuk_alan < toplam_alan * 0.045:
            return
        ic_f = np.zeros(n_f, dtype=bool)
        ic_f[en_buyuk_yama] = True
        # Kenar radyüs/pah bölgesinden 4 halka içeri çekil
        for _ in range(4):
            kf = [fi for fi in np.where(ic_f)[0] if any(not ic_f[nb] for nb in f_komsu[fi])]
            if kf:
                ic_f[kf] = False
        if int(ic_f.sum()) < 25:
            return
        # Gerçekten düzlem mi kontrol et (kubbeli yüzeyleri zorla düzlemesin; hafif eğimli düzlemleri kapsasın)
        hedef_konum = float(np.average(mer_s[ic_f, eksen_i], weights=alan_s[ic_f]))
        if float(np.std(mer_s[ic_f, eksen_i])) > 1.65:
            return

        cek_v = np.zeros(n_v, dtype=bool)
        cek_v[FV_t[np.where(ic_f)[0]].reshape(-1)] = True
        w = cek_v.astype(np.float64)
        for _ in range(24):
            kw = np.zeros(n_v, dtype=np.float64)
            np.add.at(kw, va_idx, w[vb_idx])
            kw /= v_derece
            w = 0.38 * w + 0.62 * kw
            w[cek_v] = np.maximum(w[cek_v], 0.96)
        w_s = w * w * (3.0 - 2.0 * w)
        uzak = Y[:, eksen_i] - hedef_konum
        etki = w_s * np.exp(-((uzak / 2.8) ** 4))
        Y[aktif_kose, eksen_i] -= etki[aktif_kose] * uzak[aktif_kose]
        utulenen_duzlemler.append(f"{etiket} ({hedef_konum:.1f} mm)")

    # Üst düzlem (+Z) — üçgen sarım yönünden bağımsız olması için abs(fn_z) kullanılır
    if recete.get("ust_yuzey_duzlem_mi", True) is not False:
        z_t = float(np.percentile(Y[aktif_kose, 2], 98.5))
        _smoothstep_duzlem_utule((np.abs(fn_s[:, 2]) > 0.87) & (mer_s[:, 2] > z_t * 0.86), 2, "+Z Üst Düzlem")

    # Yan düz duvarlar (±X, ±Y)
    izinli_yanlar = recete.get("yan_duz_duvarlar")
    for eks_i, poz_ad, neg_ad in ((0, "+X Yan Düzlem", "-X Yan Düzlem"), (1, "+Y Yan Düzlem", "-Y Yan Düzlem")):
        boy_eks = float(Y[aktif_kose, eks_i].max() - Y[aktif_kose, eks_i].min())
        min_eks = float(Y[aktif_kose, eks_i].min())
        if izinli_yanlar is None or poz_ad[:2] in izinli_yanlar:
            _smoothstep_duzlem_utule(
                (np.abs(fn_s[:, eks_i]) > 0.90) & (mer_s[:, eks_i] > min_eks + boy_eks * 0.80),
                eks_i,
                poz_ad,
            )
        if izinli_yanlar is None or neg_ad[:2] in izinli_yanlar:
            _smoothstep_duzlem_utule(
                (np.abs(fn_s[:, eks_i]) > 0.90) & (mer_s[:, eks_i] < min_eks + boy_eks * 0.20),
                eks_i,
                neg_ad,
            )

    # Geçiş kuşağını ipek gibi yapan 3 mikro Taubin cilası
    for _ in range(3):
        for kat in (0.20, -0.204):
            ko = np.zeros_like(Y)
            np.add.at(ko, va_idx, Y[vb_idx])
            ko /= v_derece[:, None]
            Y[aktif_kose] += kat * (ko[aktif_kose] - Y[aktif_kose])

    # Açık alt taban sınırını pürüzsüzce Z=0 düzlemine oturt
    alt_sinir_v = np.zeros(n_v, dtype=bool)
    for fi in np.where(sinir_f)[0]:
        if float(Y[FV_t[fi], 2].mean()) < z_max * 0.24:
            alt_sinir_v[FV_t[fi]] = True
    Y[alt_sinir_v & (Y[:, 2] < 3.2), 2] = 0.0
    Y[aktif_kose, 2] = np.maximum(0.0, Y[aktif_kose, 2] - float(Y[aktif_kose, 2].min()))

    # Dünya koordinatlarına geri dönüştürüp onarilmis_<ad>.obj yaz
    yeni_uvw_br = Y / max(s0, 1e-6)
    yeni_V_dunya = merkez + (yeni_uvw_br + min_uvw) @ R
    _onarilmis_obj_yaz(temiz_veri, yeni_V_dunya, secili_idx, onarilmis_yolu)

    meta = {
        "onarilmis_obj": onarilmis_ad,
        "kaynak_mtime": analiz.get("kaynak_mtime"),
        "imza": recete_imza,
        "onceki_ucgen_sayisi": int(n_f0),
        "onarilmis_ucgen_sayisi": int(n_f),
        "silinen_capak_ucgen": int(n_f0 - n_f),
        "utulenen_duzlemler": utulenen_duzlemler,
        "kagit_rgb": [round(float(x), 3) for x in kagit_rgb],
        "tarih": simdi_iso(),
    }
    json_yaz(meta_yolu, meta)
    return meta


# ==============================================================================
# Deterministik 3B Geometrik Özellik ve Kumpas Adayı Çıkarıcı
# ==============================================================================
def geometrik_kumpas_adaylarini_cikar(
    uvw_mm: np.ndarray,
    v_rgb: Optional[np.ndarray] = None,
) -> list[dict]:
    """
    Onarılmış 3B ağın köşeleri (`uvw_mm`: N×3, `0..boy_x, 0..en_y, 0..yuk_z` mm) üzerinden
    gerçek kumpasla ölçülebilecek TÜM geometrik adayları kesin köşe indeksleriyle (`kose_1_idx`,
    `kose_2_idx`) çıkarır. AI koordinat uydurmaz; doğrudan bu doğrulanmış özellik kodlarını seçer!
    """
    if len(uvw_mm) < 30:
        return []

    zarf = uvw_mm.max(axis=0) - uvw_mm.min(axis=0)
    boy_x, en_y, yuk_z = float(zarf[0]), float(zarf[1]), float(zarf[2])
    adaylar: list[dict] = []

    def _aday_ekle(
        kod: str,
        tur: str,
        varsayilan_ad: str,
        bolge: str,
        aciklama: str,
        olcum_tipi: str,
        eksen: str,
        kapsam: str,
        idx1: int,
        idx2: int,
    ) -> None:
        ax_i = {"X": 0, "Y": 1, "Z": 2}[eksen]
        if uvw_mm[idx1, ax_i] > uvw_mm[idx2, ax_i]:
            idx1, idx2 = idx2, idx1
        p1 = uvw_mm[idx1]
        p2 = uvw_mm[idx2]
        span = round(max(0.2, float(p2[ax_i] - p1[ax_i])), 2)
        if span < 0.8:
            return
        orta = 0.5 * (p1 + p2)
        adaylar.append({
            "kod": kod,
            "tur": tur,
            "varsayilan_ad": varsayilan_ad,
            "bolge": bolge,
            "aciklama": aciklama,
            "olcum_tipi": olcum_tipi,
            "eksen": eksen,
            "kapsam": kapsam,
            "kose_1_idx": int(idx1),
            "kose_2_idx": int(idx2),
            "merkez_mm": [round(float(x), 2) for x in orta],
            "eksen_aralik_mm": [round(float(p1[ax_i]), 3), round(float(p2[ax_i]), 3)],
            "pencere_mm": [
                round(max(16.0, abs(float(p2[0] - p1[0])) * 1.35), 1),
                round(max(16.0, abs(float(p2[1] - p1[1])) * 1.35), 1),
                round(max(16.0, abs(float(p2[2] - p1[2])) * 1.35), 1),
            ],
            "tahmini_mm": span,
        })

    # 1) 3 ANA DIŞ ZARF ÖLÇÜSÜ (X, Y, Z)
    _aday_ekle(
        "ZARF_X", "dis_zarf", "Toplam Dış Uzunluk", "Ana Gövde",
        "Parçanın X eksenindeki en uzak iki paralel dış yüzeyi arasındaki toplam uzunluk (Dış çene).",
        "dis_cene", "X", "tam", int(np.argmin(uvw_mm[:, 0])), int(np.argmax(uvw_mm[:, 0])),
    )
    _aday_ekle(
        "ZARF_Y", "dis_zarf", "Toplam Dış Genişlik", "Ana Gövde",
        "Parçanın Y eksenindeki en uzak iki paralel dış yüzeyi arasındaki toplam genişlik (Dış çene).",
        "dis_cene", "Y", "tam", int(np.argmin(uvw_mm[:, 1])), int(np.argmax(uvw_mm[:, 1])),
    )
    _aday_ekle(
        "ZARF_Z", "dis_zarf", "Ana Gövde Kalınlığı", "Ana Gövde",
        "Parçanın alt tabanı ile üst düz yüzeyi arasındaki Z kalınlığı / yüksekliği (Dış çene).",
        "dis_cene", "Z", "tam", int(np.argmin(uvw_mm[:, 2])), int(np.argmax(uvw_mm[:, 2])),
    )

    # 2) KUŞBAKIŞI 2.5B DOLULUK HARİTASIYLA SİLİNDİRİK/YANDAN ÇIKINTILARI VE AÇIK YARIKLARI BUL
    huc = max(min(boy_x, en_y) / 72.0, 0.9)
    gw = int(np.ceil(boy_x / huc)) + 3
    gh = int(np.ceil(en_y / huc)) + 3
    z_ust_izgara = np.full((gh, gw), -1.0, dtype=np.float64)

    gx = np.clip((uvw_mm[:, 0] / huc).astype(np.int32) + 1, 0, gw - 1)
    gy = np.clip((uvw_mm[:, 1] / huc).astype(np.int32) + 1, 0, gh - 1)
    np.maximum.at(z_ust_izgara, (gy, gx), uvw_mm[:, 2])

    dolu = z_ust_izgara >= (yuk_z * 0.34)
    dolu = ndimage.binary_closing(dolu, structure=np.ones((2, 2)))

    # 2A) YANDAN TAŞAN SİLİNDİRİK PİM / KİLİT GÖVDESİ / KULAK ÇIKINTILARI
    # Ana gövdenin gerçek iç teğet yarıçapını (Euclidean Distance Transform max) bulup %72'si ile morfolojik açma yap:
    # Ana gövde %100 korunurken daha dar olan tüm silindirik çıkıntılar / pimler / kulaklar kesin olarak ayrılır!
    edt_maks = float(ndimage.distance_transform_edt(dolu).max()) if np.any(dolu) else 0.0
    r_acma = max(3, int(round(edt_maks * 0.72)))
    yy, xx = np.ogrid[-r_acma : r_acma + 1, -r_acma : r_acma + 1]
    disk = (xx * xx + yy * yy) <= r_acma * r_acma
    ana_govde_mask = ndimage.binary_opening(dolu, structure=disk)
    # İnce 1-2 hücrelik köşe şeritlerini kopar ki gerçek silindirik çıkıntılar tek başına ayrılsın!
    ham_fark = dolu & (~ana_govde_mask)
    cikinti_mask = ndimage.binary_opening(ham_fark, structure=np.ones((3, 3)))
    etiketler, adet = ndimage.label(cikinti_mask)

    cikinti_sayac = 0
    for lb in range(1, adet + 1):
        cy_i, cx_i = np.where(etiketler == lb)
        alan_mm2 = len(cx_i) * (huc * huc)
        if alan_mm2 < 45.0:
            continue
        x0, x1 = (float(cx_i.min()) - 1) * huc, (float(cx_i.max())) * huc
        y0, y1 = (float(cy_i.min()) - 1) * huc, (float(cy_i.max())) * huc
        dx_span = x1 - x0
        dy_span = y1 - y0

        # Bu çıkıntının hemen komşuluğundaki ana gövde sınırına göre gerçek taşma miktarını ölç!
        yakin_x = (np.arange(gw) >= max(0, int(cx_i.min()) - 4)) & (np.arange(gw) <= min(gw - 1, int(cx_i.max()) + 4))
        yakin_y = (np.arange(gh) >= max(0, int(cy_i.min()) - 4)) & (np.arange(gh) <= min(gh - 1, int(cy_i.max()) + 4))
        gy_dilim = np.where(ana_govde_mask[:, yakin_x])[0]
        gx_dilim = np.where(ana_govde_mask[yakin_y, :])[1]
        yerel_g_ymax = (float(gy_dilim.max()) * huc) if len(gy_dilim) > 0 else en_y
        yerel_g_ymin = ((float(gy_dilim.min()) - 1) * huc) if len(gy_dilim) > 0 else 0.0
        yerel_g_xmax = (float(gx_dilim.max()) * huc) if len(gx_dilim) > 0 else boy_x
        yerel_g_xmin = ((float(gx_dilim.min()) - 1) * huc) if len(gx_dilim) > 0 else 0.0

        tasma_arti_y = y1 - yerel_g_ymax
        tasma_eksi_y = yerel_g_ymin - y0
        tasma_arti_x = x1 - yerel_g_xmax
        tasma_eksi_x = yerel_g_xmin - x0
        en_cok = max(tasma_arti_y, tasma_eksi_y, tasma_arti_x, tasma_eksi_x)
        if en_cok < 3.5:
            continue

        # Bu çıkıntı kutusundaki orta-üst Z köşelerini al
        bolge_m = (
            (uvw_mm[:, 0] >= x0 - 1.2)
            & (uvw_mm[:, 0] <= x1 + 1.2)
            & (uvw_mm[:, 1] >= y0 - 1.2)
            & (uvw_mm[:, 1] <= y1 + 1.2)
            & (uvw_mm[:, 2] >= yuk_z * 0.25)
        )
        b_idx = np.where(bolge_m)[0]
        if len(b_idx) < 25:
            continue

        # U-kolu gibi çok uzun (> %68 parça boyu) ana kolları silindir çıkıntısı sanma
        if max(dx_span, dy_span) > max(boy_x, en_y) * 0.68:
            continue

        cikinti_sayac += 1
        renk_ipucu = ""
        if v_rgb is not None:
            ort_br = float(v_rgb[b_idx].mean())
            tum_br = float(v_rgb.mean())
            if ort_br > tum_br + 0.08:
                renk_ipucu = "parlak metalik/açık renkli "

        if en_cok in (tasma_arti_y, tasma_eksi_y):
            boy_eks, cap_eks = "Y", "X"
            yon_ad = "+Y" if en_cok == tasma_arti_y else "-Y"
            # Çapı çıkıntının dış yarısında (gövde sırt kavisine ve kök radyüsüne hiç değmeden!) ölç!
            omuz_y = yerel_g_ymax if en_cok == tasma_arti_y else yerel_g_ymin
            uc_m = bolge_m & (
                uvw_mm[:, 1] >= (y1 - 0.48 * en_cok)
                if en_cok == tasma_arti_y
                else uvw_mm[:, 1] <= (y0 + 0.48 * en_cok)
            )
            uc_idx = np.where(uc_m)[0] if int(uc_m.sum()) >= 12 else b_idx
            c_k1 = uc_idx[int(np.argmin(uvw_mm[uc_idx, 0]))]
            c_k2 = uc_idx[int(np.argmax(uvw_mm[uc_idx, 0]))]
            # Çıkıntı boyu: çıkıntının kendi X aralığındaki gövde omuz hizasından en uç noktasına
            c_xmin, c_xmax = float(uvw_mm[c_k1, 0]), float(uvw_mm[c_k2, 0])
            # Çıkıntının hemen yanındaki gövde duvarı Y hizasını bul
            yan_govde_m = (
                (uvw_mm[:, 0] >= c_xmax + 1.5)
                & (uvw_mm[:, 0] <= c_xmax + 12.0)
                & (uvw_mm[:, 2] >= yuk_z * 0.35)
            )
            if int(yan_govde_m.sum()) >= 10:
                gercek_omuz_y = (
                    float(np.percentile(uvw_mm[yan_govde_m, 1], 98))
                    if en_cok == tasma_arti_y
                    else float(np.percentile(uvw_mm[yan_govde_m, 1], 2))
                )
            else:
                gercek_omuz_y = omuz_y
            omuz_m = (
                (uvw_mm[:, 0] >= max(0.0, c_xmin - 4.0))
                & (uvw_mm[:, 0] <= min(boy_x, c_xmax + 8.0))
                & (uvw_mm[:, 2] >= yuk_z * 0.30)
            )
            om_idx = np.where(omuz_m)[0] if int(omuz_m.sum()) >= 10 else b_idx
            if en_cok == tasma_arti_y:
                b_k1 = om_idx[int(np.argmin(np.abs(uvw_mm[om_idx, 1] - gercek_omuz_y)))]
                b_k2 = uc_idx[int(np.argmax(uvw_mm[uc_idx, 1]))]
            else:
                b_k1 = uc_idx[int(np.argmin(uvw_mm[uc_idx, 1]))]
                b_k2 = om_idx[int(np.argmin(np.abs(uvw_mm[om_idx, 1] - gercek_omuz_y)))]
        else:
            boy_eks, cap_eks = "X", "Y"
            yon_ad = "+X" if en_cok == tasma_arti_x else "-X"
            omuz_x = yerel_g_xmax if en_cok == tasma_arti_x else yerel_g_xmin
            uc_m = bolge_m & (
                uvw_mm[:, 0] >= (x1 - 0.48 * en_cok)
                if en_cok == tasma_arti_x
                else uvw_mm[:, 0] <= (x0 + 0.48 * en_cok)
            )
            uc_idx = np.where(uc_m)[0] if int(uc_m.sum()) >= 12 else b_idx
            c_k1 = uc_idx[int(np.argmin(uvw_mm[uc_idx, 1]))]
            c_k2 = uc_idx[int(np.argmax(uvw_mm[uc_idx, 1]))]
            c_ymin, c_ymax = float(uvw_mm[c_k1, 1]), float(uvw_mm[c_k2, 1])
            yan_govde_m = (
                (uvw_mm[:, 1] >= c_ymax + 1.5)
                & (uvw_mm[:, 1] <= c_ymax + 12.0)
                & (uvw_mm[:, 2] >= yuk_z * 0.35)
            )
            if int(yan_govde_m.sum()) >= 10:
                gercek_omuz_x = (
                    float(np.percentile(uvw_mm[yan_govde_m, 0], 98))
                    if en_cok == tasma_arti_x
                    else float(np.percentile(uvw_mm[yan_govde_m, 0], 2))
                )
            else:
                gercek_omuz_x = omuz_x
            omuz_m = (
                (uvw_mm[:, 1] >= max(0.0, c_ymin - 4.0))
                & (uvw_mm[:, 1] <= min(en_y, c_ymax + 8.0))
                & (uvw_mm[:, 2] >= yuk_z * 0.30)
            )
            om_idx = np.where(omuz_m)[0] if int(omuz_m.sum()) >= 10 else b_idx
            if en_cok == tasma_arti_x:
                b_k1 = om_idx[int(np.argmin(np.abs(uvw_mm[om_idx, 0] - gercek_omuz_x)))]
                b_k2 = uc_idx[int(np.argmax(uvw_mm[uc_idx, 0]))]
            else:
                b_k1 = uc_idx[int(np.argmin(uvw_mm[uc_idx, 0]))]
                b_k2 = om_idx[int(np.argmin(np.abs(uvw_mm[om_idx, 0] - gercek_omuz_x)))]

        _aday_ekle(
            f"CIKINTI_{cikinti_sayac}_CAP", "silindir_cap",
            f"Silindirik Çıkıntı #{cikinti_sayac} Dış Çapı", f"Çıkıntı #{cikinti_sayac} ({yon_ad})",
            f"Gövdeden {yon_ad} yönüne taşan {renk_ipucu}çıkıntının dış çapı / genişliği ({cap_eks} ekseni, dış çene).",
            "dis_cene", cap_eks, "yerel", int(c_k1), int(c_k2),
        )
        _aday_ekle(
            f"CIKINTI_{cikinti_sayac}_BOY", "silindir_boy",
            f"Silindirik Çıkıntı #{cikinti_sayac} Uzunluğu", f"Çıkıntı #{cikinti_sayac} ({yon_ad})",
            f"Gövde omuz yüzeyinden {renk_ipucu}çıkıntının en uç tepesine kadar olan çıkıntı yüksekliği ({boy_eks} ekseni).",
            "derinlik_cubugu", boy_eks, "yerel", int(b_k1), int(b_k2),
        )

    # 2B) AÇIK U-YARIKLARI / KANALLAR VE BOYUTLARI (Konveks Zarf Farkı — Concavity Pocket Analysis)
    # Dolu maskenin 2B dışbükey zarfı (convex hull) içinde kalıp boş olan uzun cepler = YARIK / KANAL!
    ys_d, xs_d = np.where(dolu)
    if len(xs_d) >= 20:
        # Her satır ve sütunda dolu pikseller arasındaki iç boşlukları tara:
        # (İki yanında da dolu malzeme bulunan iç boşluk hücreleri!)
        sol_dolu = np.maximum.accumulate(dolu.astype(np.int8), axis=1) > 0
        sag_dolu = np.maximum.accumulate(dolu[:, ::-1].astype(np.int8), axis=1)[:, ::-1] > 0
        ust_dolu = np.maximum.accumulate(dolu.astype(np.int8), axis=0) > 0
        alt_dolu = np.maximum.accumulate(dolu[::-1, :].astype(np.int8), axis=0)[::-1, :] > 0

        # En az bir eksende iki duvar arasında sıkışmış boşluk hücreleri (yarık veya iç delik!)
        cep_mask = (~dolu) & ((sol_dolu & sag_dolu) | (ust_dolu & alt_dolu))
        cep_etiket, cep_adet = ndimage.label(cep_mask)

        yarik_sayac = 0
        for clb in range(1, cep_adet + 1):
            cy_i, cx_i = np.where(cep_etiket == clb)
            cep_alan = len(cx_i) * (huc * huc)
            if cep_alan < 22.0:
                continue
            cx0, cx1 = (float(cx_i.min()) - 1) * huc, float(cx_i.max()) * huc
            cy0, cy1 = (float(cy_i.min()) - 1) * huc, float(cy_i.max()) * huc
            c_dx = cx1 - cx0
            c_dy = cy1 - cy0

            # En-boy oranı > 1.8 ise YARIK/KANAL, değilse DELİK/YUVA!
            if max(c_dx, c_dy) / max(min(c_dx, c_dy), 0.5) >= 1.8:
                yarik_sayac += 1
                if c_dx >= c_dy:
                    # Yarık X boyunca uzanıyor, genişliği Y ekseninde ölçülür!
                    gen_eks, der_eks = "Y", "X"
                    gen_ax, der_ax = 1, 0
                    orta_x = 0.5 * (cx0 + cx1)
                    orta_y = 0.5 * (cy0 + cy1)
                else:
                    gen_eks, der_eks = "X", "Y"
                    gen_ax, der_ax = 0, 1
                    orta_x = 0.5 * (cx0 + cx1)
                    orta_y = 0.5 * (cy0 + cy1)

                # 1) YARIK İÇ AÇIKLIĞI (`ic_cene`): Yarığın orta bölgesindeki iki karşıt üst iç duvar!
                ust_z_m = uvw_mm[:, 2] >= yuk_z * 0.45
                koridor_m = ust_z_m & (
                    np.abs(uvw_mm[:, der_ax] - (orta_x if der_ax == 0 else orta_y)) <= max(4.0, 0.22 * max(c_dx, c_dy))
                )
                c_mer = orta_y if gen_ax == 1 else orta_x
                c_alt = cy0 if gen_ax == 1 else cx0
                c_ust = cy1 if gen_ax == 1 else cx1
                c_yari = 0.5 * (c_ust - c_alt)
                duvar1_m = koridor_m & (uvw_mm[:, gen_ax] <= c_alt + 0.6) & (uvw_mm[:, gen_ax] >= c_alt - 6.0)
                duvar2_m = koridor_m & (uvw_mm[:, gen_ax] >= c_ust - 0.6) & (uvw_mm[:, gen_ax] <= c_ust + 6.0)
                d1_idx = np.where(duvar1_m)[0]
                d2_idx = np.where(duvar2_m)[0]
                if len(d1_idx) >= 3 and len(d2_idx) >= 3:
                    w_k1 = d1_idx[int(np.argmax(uvw_mm[d1_idx, gen_ax]))]
                    w_k2 = d2_idx[int(np.argmin(uvw_mm[d2_idx, gen_ax]))]
                    _aday_ekle(
                        f"YARIK_{yarik_sayac}_GENISLIK", "yarik_genislik",
                        f"Yarık #{yarik_sayac} İç Açıklığı", f"Yarık #{yarik_sayac}",
                        f"Yarığın iki karşıt iç duvarı arasındaki temiz açıklık ({gen_eks} ekseni, kumpas iç çenesi).",
                        "ic_cene", gen_eks, "yerel", int(w_k1), int(w_k2),
                    )

                    # 2) İNCE YAN KOL ET KALINLIĞI (`dis_cene`): Yarığın dışa yakın duvarı ile parçanın dış yüzeyi arası!
                    duvar1_konum = float(uvw_mm[w_k1, gen_ax])
                    duvar2_konum = float(uvw_mm[w_k2, gen_ax])
                    zarf_gen = boy_x if gen_ax == 0 else en_y
                    if duvar1_konum <= (zarf_gen - duvar2_konum):
                        dis_m = koridor_m & (uvw_mm[:, gen_ax] <= duvar1_konum)
                        dis_idx = np.where(dis_m)[0]
                        if len(dis_idx) >= 3:
                            dis_k = dis_idx[int(np.argmin(uvw_mm[dis_idx, gen_ax]))]
                            _aday_ekle(
                                f"YARIK_{yarik_sayac}_KOL_KALINLIK", "kol_kalinligi",
                                f"Yarık Yan Kolu Et Kalınlığı", f"Yarık #{yarik_sayac}",
                                f"Yarığın dış yan kolunun dış yüzeyi ile iç yarık duvarı arasındaki et kalınlığı ({gen_eks} ekseni, dış çene).",
                                "dis_cene", gen_eks, "yerel", int(dis_k), int(w_k1),
                            )
                    else:
                        dis_m = koridor_m & (uvw_mm[:, gen_ax] >= duvar2_konum)
                        dis_idx = np.where(dis_m)[0]
                        if len(dis_idx) >= 3:
                            dis_k = dis_idx[int(np.argmax(uvw_mm[dis_idx, gen_ax]))]
                            _aday_ekle(
                                f"YARIK_{yarik_sayac}_KOL_KALINLIK", "kol_kalinligi",
                                f"Yarık Yan Kolu Et Kalınlığı", f"Yarık #{yarik_sayac}",
                                f"Yarığın dış yan kolunun dış yüzeyi ile iç yarık duvarı arasındaki et kalınlığı ({gen_eks} ekseni, dış çene).",
                                "dis_cene", gen_eks, "yerel", int(w_k2), int(dis_k),
                            )

                # 3) YARIK TAM DERİNLİĞİ (`derinlik_cubugu`): Yarığın açık kol ucundan iç dip duvarına kadar TAM mesafe!
                # Yarığın hangi yöne açıldığını yan kolun uç kenarından bul:
                zarf_der = boy_x if der_ax == 0 else en_y
                c_d0 = cx0 if der_ax == 0 else cy0
                c_d1 = cx1 if der_ax == 0 else cy1
                # Yan kol üzerindeki noktalarla açık ağız ucunu ve iç dip duvarını yakala
                yarik_hatti_m = ust_z_m & (np.abs(uvw_mm[:, gen_ax] - c_mer) <= c_yari + 4.5)
                yh_idx = np.where(yarik_hatti_m)[0]
                if len(yh_idx) >= 10:
                    if c_d0 < (zarf_der - c_d1):
                        # Yarık küçük koordinat (0) tarafına açılıyor, iç dibi c_d1 tarafında!
                        agiz_aday = yh_idx[uvw_mm[yh_idx, der_ax] <= c_d0 + 18.0]
                        dip_aday = yh_idx[(uvw_mm[yh_idx, der_ax] >= c_d1 - 3.0) & (uvw_mm[yh_idx, der_ax] <= c_d1 + 8.0)]
                        if len(agiz_aday) >= 1 and len(dip_aday) >= 1:
                            dk1 = agiz_aday[int(np.argmin(uvw_mm[agiz_aday, der_ax]))]
                            dk2 = dip_aday[int(np.argmin(np.abs(uvw_mm[dip_aday, der_ax] - c_d1)))]
                            _aday_ekle(
                                f"YARIK_{yarik_sayac}_DERINLIK", "yarik_derinlik",
                                f"Yarık #{yarik_sayac} Derinliği", f"Yarık #{yarik_sayac}",
                                f"Yarığın açık ağız ucundan iç dip duvarına kadar olan toplam yarık derinliği ({der_eks} ekseni, derinlik çubuğu).",
                                "derinlik_cubugu", der_eks, "yerel", int(dk1), int(dk2),
                            )
                    else:
                        # Yarık büyük koordinat (zarf_der) tarafına açılıyor, iç dibi c_d0 tarafında!
                        agiz_aday = yh_idx[uvw_mm[yh_idx, der_ax] >= c_d1 - 18.0]
                        dip_aday = yh_idx[(uvw_mm[yh_idx, der_ax] >= c_d0 - 8.0) & (uvw_mm[yh_idx, der_ax] <= c_d0 + 3.0)]
                        if len(agiz_aday) >= 1 and len(dip_aday) >= 1:
                            dk1 = dip_aday[int(np.argmin(np.abs(uvw_mm[dip_aday, der_ax] - c_d0)))]
                            dk2 = agiz_aday[int(np.argmax(uvw_mm[agiz_aday, der_ax]))]
                            _aday_ekle(
                                f"YARIK_{yarik_sayac}_DERINLIK", "yarik_derinlik",
                                f"Yarık #{yarik_sayac} Derinliği", f"Yarık #{yarik_sayac}",
                                f"Yarığın açık ağız ucundan iç dip duvarına kadar olan toplam yarık derinliği ({der_eks} ekseni, derinlik çubuğu).",
                                "derinlik_cubugu", der_eks, "yerel", int(dk1), int(dk2),
                            )

                    # 4) YARIK AĞZINDA KİLİT PİMİ / KÖPRÜ VAR MI? (ör. kilitli haldeki disk kilidi pimi!)
                    if c_d0 < (zarf_der - c_d1) and c_d0 > 6.0:
                        kopru_m = (
                            (uvw_mm[:, 2] >= yuk_z * 0.25)
                            & (np.abs(uvw_mm[:, gen_ax] - c_mer) <= max(1.8, c_yari * 0.8))
                            & (uvw_mm[:, der_ax] <= c_d0 + 1.5)
                        )
                        kp_idx = np.where(kopru_m)[0]
                        if len(kp_idx) >= 8:
                            pk1 = kp_idx[int(np.argmin(uvw_mm[kp_idx, der_ax]))]
                            pk2 = kp_idx[int(np.argmax(uvw_mm[kp_idx, der_ax]))]
                            p_span = abs(float(uvw_mm[pk2, der_ax] - uvw_mm[pk1, der_ax]))
                            if 3.0 <= p_span <= 22.0:
                                _aday_ekle(
                                    f"YARIK_{yarik_sayac}_IC_PIM_CAP", "ic_pim_cap",
                                    f"Yarık İçi Pim Çapı", f"Yarık #{yarik_sayac}",
                                    f"Yarık ağzından karşı kola geçen kilit piminin çapı / kalınlığı ({der_eks} ekseni, dış çene).",
                                    "dis_cene", der_eks, "yerel", int(pk1), int(pk2),
                                )
            else:
                # YUVARLAK / KARE İÇ DELİK ADAYI (`ic_cene`)
                yarik_sayac += 1
                orta_x, orta_y = 0.5 * (cx0 + cx1), 0.5 * (cy0 + cy1)
                ust_z_m = uvw_mm[:, 2] >= yuk_z * 0.40
                kor_m = ust_z_m & (np.abs(uvw_mm[:, 1] - orta_y) <= max(3.0, c_dy * 0.35))
                d1 = np.where(kor_m & (uvw_mm[:, 0] <= orta_x) & (uvw_mm[:, 0] >= cx0 - 5.0))[0]
                d2 = np.where(kor_m & (uvw_mm[:, 0] >= orta_x) & (uvw_mm[:, 0] <= cx1 + 5.0))[0]
                if len(d1) >= 3 and len(d2) >= 3:
                    hk1 = d1[int(np.argmax(uvw_mm[d1, 0]))]
                    hk2 = d2[int(np.argmin(uvw_mm[d2, 0]))]
                    _aday_ekle(
                        f"DELIK_{yarik_sayac}_CAP", "delik_cap",
                        f"İç Delik / Yuva #{yarik_sayac} Çapı", f"Delik #{yarik_sayac}",
                        f"İç delik veya yuvanın karşılıklı duvarları arasındaki iç çap (X ekseni, kumpas iç çenesi).",
                        "ic_cene", "X", "yerel", int(hk1), int(hk2),
                    )

    return adaylar
