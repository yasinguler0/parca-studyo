"""
Parça Stüdyosu — 3D Geometri Analizi, Otomatik Kâğıt (Zemin) Temizleme
ve Kareli Altlıktan (örn. 5 mm) Ön Ölçek Tahmini (geometri.py)

Bu modül sahte değer üretmez; tüm hesapları doğrudan OBJ ağından ve doku
görüntüsünden matematiksel olarak yapar:
1. RANSAC düzlem oturtma ile en geniş düz zemini (masayı / altlık kâğıdını) bulur.
2. Zemin üzerindeki üçgenleri ayırıp yalnızca merkezdeki ana bağlı gövdeyi (parçayı)
   tutar; böylece kıvrık kâğıt köşeleri ve havadaki kopuk kırıntılar da temizlenir.
3. Yalıtılmış parçanın zemin düzlemindeki en küçük alanlı yönlü kutusunu (OBB) bulup
   en uzun dış kenarın iki ucuna otomatik A ve B referans noktaları yerleştirir.
4. Kullanıcı "Kareli Altlık" (örn. 1 kare = 5 mm) seçeneğini isterse, kâğıt
   üçgenlerinin dokusunu kuşbakışı düzleme izdüşürüp 2B Fourier Dönüşümü (2D FFT)
   ile tekrarlayan kare aralığını ölçer; sinyal/gürültü oranı yetersizse tahmin uydurmaz.
"""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

ANALIZ_DOSYA_ADI = "geometri_analiz.json"
TEMIZ_ONEK = "temiz_"
KALIBRE_ONEK = "kalibre_"
ONARILMIS_ONEK = "onarilmis_"


def kaynak_obj_bul(klasor: Path) -> Optional[Path]:
    """Temizlenmiş, onarılmış ve kalibre edilmiş türev dosyalar dışındaki asıl tarama .obj dosyasını döndürür."""
    adaylar = sorted(
        p
        for p in klasor.glob("*.obj")
        if not p.name.startswith(TEMIZ_ONEK)
        and not p.name.startswith(KALIBRE_ONEK)
        and not p.name.startswith(ONARILMIS_ONEK)
    )
    if adaylar:
        return adaylar[0]
    tum = sorted(klasor.glob("*.obj"))
    return tum[0] if tum else None


def _obj_ayristir(obj_yolu: Path) -> dict:
    v_satirlari: list[str] = []
    vt_satirlari: list[str] = []
    vn_satirlari: list[str] = []
    koordinatlar: list[list[float]] = []
    uvler: list[list[float]] = []
    mtllib_satiri: Optional[str] = None
    aktif_mtl: Optional[str] = None
    # Her yüz: (aktif_mtl, [(vi, vti, vni), ...]) — üçgenleştirilmiş
    ucgenler: list[tuple[Optional[str], list[tuple[int, Optional[int], Optional[int]]]]] = []

    with obj_yolu.open("r", encoding="utf-8", errors="ignore") as f:
        for ham in f:
            satir = ham.strip()
            if not satir or satir.startswith("#"):
                continue
            if satir.startswith("mtllib "):
                mtllib_satiri = satir
            elif satir.startswith("usemtl "):
                aktif_mtl = satir
            elif satir.startswith("v "):
                v_satirlari.append(satir)
                p = satir.split()
                koordinatlar.append([float(p[1]), float(p[2]), float(p[3])])
            elif satir.startswith("vt "):
                vt_satirlari.append(satir)
                p = satir.split()
                uvler.append([float(p[1]), float(p[2])])
            elif satir.startswith("vn "):
                vn_satirlari.append(satir)
            elif satir.startswith("f "):
                parcalar = satir.split()[1:]
                koseler: list[tuple[int, Optional[int], Optional[int]]] = []
                for k in parcalar:
                    sp = k.split("/")
                    vi = int(sp[0]) - 1
                    vti = int(sp[1]) - 1 if len(sp) > 1 and sp[1] else None
                    vni = int(sp[2]) - 1 if len(sp) > 2 and sp[2] else None
                    koseler.append((vi, vti, vni))
                for i in range(1, len(koseler) - 1):
                    ucgenler.append((aktif_mtl, [koseler[0], koseler[i], koseler[i + 1]]))

    return {
        "v_satirlari": v_satirlari,
        "vt_satirlari": vt_satirlari,
        "vn_satirlari": vn_satirlari,
        "V": np.array(koordinatlar, dtype=np.float64) if koordinatlar else np.zeros((0, 3)),
        "VT": np.array(uvler, dtype=np.float64) if uvler else np.zeros((0, 2)),
        "mtllib": mtllib_satiri,
        "ucgenler": ucgenler,
    }


def _temiz_obj_yaz(veri: dict, secili_ucgen_indeksleri: list[int], cikti_yolu: Path) -> None:
    v_esle: dict[int, int] = {}
    vt_esle: dict[int, int] = {}
    vn_esle: dict[int, int] = {}
    yeni_v: list[str] = []
    yeni_vt: list[str] = []
    yeni_vn: list[str] = []
    yuz_satirlari: list[str] = []

    son_mtl: Optional[str] = None
    for ui in secili_ucgen_indeksleri:
        mtl, koseler = veri["ucgenler"][ui]
        if mtl and mtl != son_mtl:
            yuz_satirlari.append(mtl)
            son_mtl = mtl
        kose_metinleri: list[str] = []
        for vi, vti, vni in koseler:
            if vi not in v_esle:
                yeni_v.append(veri["v_satirlari"][vi])
                v_esle[vi] = len(yeni_v)
            y_vi = v_esle[vi]

            y_vti_str = ""
            if vti is not None and vti < len(veri["vt_satirlari"]):
                if vti not in vt_esle:
                    yeni_vt.append(veri["vt_satirlari"][vti])
                    vt_esle[vti] = len(yeni_vt)
                y_vti_str = str(vt_esle[vti])

            y_vni_str = ""
            if vni is not None and vni < len(veri["vn_satirlari"]):
                if vni not in vn_esle:
                    yeni_vn.append(veri["vn_satirlari"][vni])
                    vn_esle[vni] = len(yeni_vn)
                y_vni_str = str(vn_esle[vni])

            if y_vni_str:
                kose_metinleri.append(f"{y_vi}/{y_vti_str}/{y_vni_str}")
            elif y_vti_str:
                kose_metinleri.append(f"{y_vi}/{y_vti_str}")
            else:
                kose_metinleri.append(f"{y_vi}")
        yuz_satirlari.append("f " + " ".join(kose_metinleri))

    satirlar: list[str] = ["# Otomatik zemin temizlenmis parca agi"]
    if veri["mtllib"]:
        satirlar.append(veri["mtllib"])
    satirlar.extend(yeni_v)
    satirlar.extend(yeni_vt)
    satirlar.extend(yeni_vn)
    satirlar.extend(yuz_satirlari)
    cikti_yolu.write_text("\n".join(satirlar) + "\n", encoding="utf-8")


def _ransac_zemin_bul(V: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    """En geniş düzlemi (altlık kâğıdı/masa) bulur ve yukarı bakan birim normal döndürür."""
    rng = np.random.default_rng(42)
    yayilim = float(np.linalg.norm(V.max(axis=0) - V.min(axis=0)))
    tol = max(yayilim * 0.004, 1e-5)

    en_iyi_maske: Optional[np.ndarray] = None
    en_iyi_sayi = -1
    n_kose = len(V)

    for _ in range(260):
        idx = rng.choice(n_kose, size=3, replace=False)
        p0, p1, p2 = V[idx]
        normal = np.cross(p1 - p0, p2 - p0)
        norm_boy = float(np.linalg.norm(normal))
        if norm_boy < 1e-10:
            continue
        normal /= norm_boy
        uzaklik = np.abs((V - p0) @ normal)
        maske = uzaklik < tol
        sayi = int(maske.sum())
        if sayi > en_iyi_sayi:
            en_iyi_sayi = sayi
            en_iyi_maske = maske

    assert en_iyi_maske is not None
    zemin_noktalari = V[en_iyi_maske]
    merkez = zemin_noktalari.mean(axis=0)
    _, _, vh = np.linalg.svd(zemin_noktalari - merkez, full_matrices=False)
    normal = vh[2]
    e1 = vh[0]

    yukseklik = (V - merkez) @ normal
    # Parça düzlemin hangi tarafında yükseliyorsa normali o yöne çevir
    if float(np.percentile(yukseklik, 98)) < abs(float(np.percentile(yukseklik, 2))):
        normal = -normal

    e2 = np.cross(normal, e1)
    e2 /= np.linalg.norm(e2)
    return merkez, normal, e1, e2, tol


def taramayi_analiz_et_ve_temizle(klasor: Path, zorla: bool = False) -> dict:
    """
    Kaynak OBJ dosyasından altlık kâğıdını ayıklar, `temiz_<dosya>.obj` üretir ve
    parçanın dış boyutlarını + otomatik A-B ölçek noktalarını `geometri_analiz.json`a yazar.
    """
    kaynak_obj = kaynak_obj_bul(klasor)
    if kaynak_obj is None:
        raise FileNotFoundError(f"Klasörde .obj dosyası yok: {klasor}")

    temiz_obj = klasor / f"{TEMIZ_ONEK}{kaynak_obj.name}"
    analiz_dosyasi = klasor / ANALIZ_DOSYA_ADI
    kaynak_mtime = round(kaynak_obj.stat().st_mtime, 3)

    if not zorla and analiz_dosyasi.exists() and temiz_obj.exists():
        try:
            mevcut = json.loads(analiz_dosyasi.read_text(encoding="utf-8"))
            if mevcut.get("kaynak_mtime") == kaynak_mtime:
                return mevcut
        except Exception:
            pass

    veri = _obj_ayristir(kaynak_obj)
    V = veri["V"]
    if len(V) < 20 or len(veri["ucgenler"]) < 10:
        raise ValueError("3D ağ analiz için çok küçük.")

    FV = np.array(
        [[k[0] for k in u[1]] for u in veri["ucgenler"]], dtype=np.int32
    )
    merkez, normal, e1, e2, tol = _ransac_zemin_bul(V)
    yukseklik = (V - merkez) @ normal

    zemin_sapmasi = float(np.std(yukseklik[np.abs(yukseklik) < tol * 1.5])) if np.any(np.abs(yukseklik) < tol * 1.5) else tol
    kesim_yuksekligi = max(tol * 1.4, zemin_sapmasi * 3.5)

    ucgen_min_y = yukseklik[FV].min(axis=1)
    aday_indeksler = np.where(ucgen_min_y > kesim_yuksekligi)[0]

    # Zemin kesimi sonrası çok az üçgen kalırsa (zaten kâğıtsız bir modelse) kesme yapma
    zemin_temizlendi = True
    if len(aday_indeksler) < max(50, int(len(FV) * 0.02)):
        secili_indeksler = list(range(len(FV)))
        zemin_temizlendi = False
    else:
        # Bağlı bileşenler: merkezdeki ana parçayı tut, kıvrık kâğıt kenarlarını at
        kose_ucgen: dict[int, list[int]] = {}
        for yerel_i, gercek_fi in enumerate(aday_indeksler):
            for vi in FV[gercek_fi]:
                kose_ucgen.setdefault(int(vi), []).append(yerel_i)

        ziyaret = np.zeros(len(aday_indeksler), dtype=bool)
        bilesenler: list[list[int]] = []
        for i in range(len(aday_indeksler)):
            if ziyaret[i]:
                continue
            kuyruk = deque([i])
            ziyaret[i] = True
            grup: list[int] = []
            while kuyruk:
                u = kuyruk.popleft()
                grup.append(int(aday_indeksler[u]))
                for vi in FV[aday_indeksler[u]]:
                    for komsu in kose_ucgen[int(vi)]:
                        if not ziyaret[komsu]:
                            ziyaret[komsu] = True
                            kuyruk.append(komsu)
            bilesenler.append(grup)

        # Yeterince büyük bileşenler arasından sahne merkezine en yakın ve yoğun olanı seç
        tum_merkez_2b = np.array([0.0, 0.0])
        en_iyi_grup: list[int] = []
        en_iyi_puan = -1e18
        for grup in bilesenler:
            if len(grup) < 40:
                continue
            g_koseler = np.unique(FV[grup])
            g_pts = V[g_koseler]
            g_u = (g_pts - merkez) @ e1
            g_w = (g_pts - merkez) @ e2
            uzaklik_merkez = float(np.hypot(g_u.mean() - tum_merkez_2b[0], g_w.mean() - tum_merkez_2b[1]))
            puan = len(grup) - uzaklik_merkez * len(FV) * 0.35
            if puan > en_iyi_puan:
                en_iyi_puan = puan
                en_iyi_grup = grup

        if not en_iyi_grup:
            en_iyi_grup = max(bilesenler, key=len)
        secili_indeksler = sorted(en_iyi_grup)

    _temiz_obj_yaz(veri, secili_indeksler, temiz_obj)

    parca_ucgenleri = FV[secili_indeksler]
    parca_kose_idx = np.unique(parca_ucgenleri)
    PV = V[parca_kose_idx]

    # Zemin düzlemi üzerinde en küçük alanlı yönlü kutu (OBB)
    U = (PV - merkez) @ e1
    W = (PV - merkez) @ e2
    H = (PV - merkez) @ normal

    en_iyi_kutu = None
    for derece in range(180):
        aci = np.radians(derece)
        ca, sa = float(np.cos(aci)), float(np.sin(aci))
        ru = U * ca + W * sa
        rw = -U * sa + W * ca
        du = float(ru.max() - ru.min())
        dw = float(rw.max() - rw.min())
        alan = du * dw
        if en_iyi_kutu is None or alan < en_iyi_kutu[0]:
            en_iyi_kutu = (alan, derece, du, dw, ru, rw)

    assert en_iyi_kutu is not None
    _, en_iyi_derece, boy_u, en_w, ru, rw = en_iyi_kutu
    aci_rad = np.radians(en_iyi_derece)
    ca_b, sa_b = float(np.cos(aci_rad)), float(np.sin(aci_rad))
    eksen_x = e1 * ca_b + e2 * sa_b
    eksen_y = -e1 * sa_b + e2 * ca_b
    eksen_z = normal / float(np.linalg.norm(normal))
    if en_w > boy_u:
        boy_u, en_w = en_w, boy_u
        ru, rw = rw, -ru
        eksen_x, eksen_y = eksen_y, -eksen_x

    eksen_x = eksen_x / float(np.linalg.norm(eksen_x))
    eksen_y = eksen_y / float(np.linalg.norm(eksen_y))
    h_min = 0.0 if zemin_temizlendi else float(H.min())
    parca_yukseklik = float(H.max() - h_min)

    # GERÇEK PARALEL KUMPAS ÇENESİ HESABI:
    # Eski yöntem iki uç köşeyi doğrudan birleştirdiği için kavisli parçalarda eğik (diyagonal) çizgi
    # çiziyordu. Gerçek bir kumpasta iki çene `eksen_x` yönüne DİK iki paralel düzlemdir:
    # temas_a (u = u_min) ve temas_b (u = u_max) gerçek temas köşeleridir;
    # nokta_a -> nokta_b ölçü çizgisi ise TAM `eksen_x` doğrultusundadır ve uzunluğu tam `boy_u` kadardır!
    idx_min = int(np.argmin(ru))
    idx_max = int(np.argmax(ru))
    temas_a = PV[idx_min]
    temas_b = PV[idx_max]
    u_min, u_max = float(ru[idx_min]), float(ru[idx_max])
    w_ort = 0.5 * float(rw[idx_min] + rw[idx_max])
    h_cizgi = float(H.min()) + parca_yukseklik * 0.55

    # Merkez tabanlı koordinat dönüşümü: P = merkez + u*eksen_x + w*eksen_y + h*eksen_z
    # (ru ve rw, U=(PV-merkez)@e1 üzerinden hesaplandığı için tam ortonormal baz oluşturur)
    nokta_a = merkez + u_min * eksen_x + w_ort * eksen_y + h_cizgi * eksen_z
    nokta_b = merkez + u_max * eksen_x + w_ort * eksen_y + h_cizgi * eksen_z
    ham_ab = float(np.linalg.norm(nokta_b - nokta_a))

    sonuc = {
        "kaynak_obj": kaynak_obj.name,
        "kaynak_mtime": kaynak_mtime,
        "temiz_obj": temiz_obj.name,
        "zemin_temizlendi": zemin_temizlendi,
        "ham_kose_sayisi": int(len(V)),
        "ham_ucgen_sayisi": int(len(FV)),
        "temiz_kose_sayisi": int(len(parca_kose_idx)),
        "temiz_ucgen_sayisi": int(len(secili_indeksler)),
        "parca_ham_boyut": [
            round(boy_u, 6),
            round(en_w, 6),
            round(parca_yukseklik, 6),
        ],
        "onerilen_ab": {
            "nokta_a": [round(float(x), 6) for x in nokta_a],
            "nokta_b": [round(float(x), 6) for x in nokta_b],
            "temas_a": [round(float(x), 6) for x in temas_a],
            "temas_b": [round(float(x), 6) for x in temas_b],
            "eksen": [round(float(x), 6) for x in eksen_x],
            "ham_mesafe": round(ham_ab, 6),
            "aciklama": "Parça toplam dış uzunluğu (Paralel kumpas çenesi)",
        },
        "obb_cerceve": {
            "merkez": [round(float(x), 6) for x in merkez],
            "eksen_x": [round(float(x), 6) for x in eksen_x],
            "eksen_y": [round(float(x), 6) for x in eksen_y],
            "eksen_z": [round(float(x), 6) for x in eksen_z],
            "min_xyz": [round(u_min, 6), round(float(rw.min()), 6), round(h_min, 6)],
            "max_xyz": [round(u_max, 6), round(float(rw.max()), 6), round(float(H.max()), 6)],
        },
        "zemin_duzlemi": {
            "merkez": [round(float(x), 6) for x in merkez],
            "normal": [round(float(x), 6) for x in normal],
            "e1": [round(float(x), 6) for x in e1],
            "e2": [round(float(x), 6) for x in e2],
            "tolerans": round(tol, 6),
        },
    }
    analiz_dosyasi.write_text(json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")
    return sonuc


def kareli_kagit_olcegi_bul(klasor: Path, kare_mm: float = 5.0) -> dict:
    """
    Altlık kâğıdının dokusunu 3B zemin düzlemine kuşbakışı izdüşürüp 2D FFT ile
    kare aralığını (ham tarama birimi cinsinden) ölçer. Düzenli kare deseni yoksa
    hata döndürür (uydurma değer üretmez).
    """
    kaynak_obj = kaynak_obj_bul(klasor)
    if kaynak_obj is None:
        raise ValueError("Tarama .obj dosyası bulunamadı.")

    dokular = sorted(klasor.glob("*_tex0.png")) + sorted(klasor.glob("*.png")) + sorted(klasor.glob("*.jpg"))
    if not dokular:
        raise ValueError("Tarama klasöründe doku (renk) görüntüsü bulunamadı.")

    analiz = taramayi_analiz_et_ve_temizle(klasor)
    veri = _obj_ayristir(kaynak_obj)
    V = veri["V"]
    VT = veri["VT"]
    if len(VT) == 0:
        raise ValueError("OBJ dosyasında doku koordinatı (UV) yok.")

    zd = analiz["zemin_duzlemi"]
    merkez = np.array(zd["merkez"], dtype=np.float64)
    normal = np.array(zd["normal"], dtype=np.float64)
    e1 = np.array(zd["e1"], dtype=np.float64)
    e2 = np.array(zd["e2"], dtype=np.float64)
    tol = float(zd["tolerans"])

    FV = np.array([[k[0] for k in u[1]] for u in veri["ucgenler"]], dtype=np.int32)
    FVT = np.array(
        [[k[1] if k[1] is not None else 0 for k in u[1]] for u in veri["ucgenler"]],
        dtype=np.int32,
    )

    yukseklik = (V - merkez) @ normal
    kagit_maskesi = np.abs(yukseklik[FV]).max(axis=1) < tol * 2.0
    if int(kagit_maskesi.sum()) < 200:
        raise ValueError("Taramada analiz edilecek yeterli altlık kâğıdı yüzeyi bulunamadı.")

    PFV = FV[kagit_maskesi]
    PFVT = FVT[kagit_maskesi]

    gri_goruntu = np.asarray(Image.open(dokular[0]).convert("L"), dtype=np.float32)
    th, tw = gri_goruntu.shape

    tum_u = (V - merkez) @ e1
    tum_w = (V - merkez) @ e2
    u_tri = tum_u[PFV]
    w_tri = tum_w[PFV]

    u0, u1 = float(u_tri.min()), float(u_tri.max())
    w0, w1 = float(w_tri.min()), float(w_tri.max())
    yayilim = max(u1 - u0, w1 - w0)
    adim = max(yayilim / 950.0, 0.00025)
    gw = int((u1 - u0) / adim) + 2
    gh = int((w1 - w0) / adim) + 2

    # Ters-barycentric (piksel bazlı) kuşbakışı örnekleme: büyük kâğıt üçgenlerinde bile
    # sıfır boşluk ve sıfır Nyquist örtüşme (aliasing) hatası sağlar.
    kusbakisi = np.zeros((gh, gw), dtype=np.float64)
    gecerli = np.zeros((gh, gw), dtype=bool)
    for ti in range(len(PFV)):
        ua, ub, uc = u_tri[ti]
        wa, wb, wc = w_tri[ti]
        det = (wb - wc) * (ua - uc) + (wc - wa) * (ub - uc)
        if abs(det) < 1e-14:
            continue
        x_min = max(0, int(np.floor((min(ua, ub, uc) - u0) / adim)))
        x_max = min(gw - 1, int(np.ceil((max(ua, ub, uc) - u0) / adim)))
        y_min = max(0, int(np.floor((min(wa, wb, wc) - w0) / adim)))
        y_max = min(gh - 1, int(np.ceil((max(wa, wb, wc) - w0) / adim)))
        if x_max < x_min or y_max < y_min:
            continue
        xs = u0 + np.arange(x_min, x_max + 1) * adim
        ys = w0 + np.arange(y_min, y_max + 1) * adim
        UU, WW = np.meshgrid(xs, ys)
        l1 = ((wb - wc) * (UU - uc) + (wc - wa) * (WW - wc)) / det
        l2 = ((wc - wa) * (UU - uc) + (ua - uc) * (WW - wc)) / det
        l3 = 1.0 - l1 - l2
        ic = (l1 >= -1e-4) & (l2 >= -1e-4) & (l3 >= -1e-4)
        if not np.any(ic):
            continue
        vt0, vt1, vt2 = VT[PFVT[ti, 0]], VT[PFVT[ti, 1]], VT[PFVT[ti, 2]]
        tu = l1[ic] * vt0[0] + l2[ic] * vt1[0] + l3[ic] * vt2[0]
        tv = l1[ic] * vt0[1] + l2[ic] * vt1[1] + l3[ic] * vt2[1]
        px = np.clip((tu * (tw - 1)).astype(np.int32), 0, tw - 1)
        py = np.clip(((1.0 - tv) * (th - 1)).astype(np.int32), 0, th - 1)
        kusbakisi[y_min : y_max + 1, x_min : x_max + 1][ic] = gri_goruntu[py, px]
        gecerli[y_min : y_max + 1, x_min : x_max + 1][ic] = True

    if int(gecerli.sum()) < 200:
        raise ValueError("Altlık kâğıdı yüzeyi kuşbakışı düzleme izdüşürülemedi.")

    ort = float(kusbakisi[gecerli].mean())
    dolu = np.where(gecerli, kusbakisi, ort)

    # Koyu ızgara çizgilerini öne çıkaran yerel yüksek-geçiren filtre + 3x3 maske sınır erozyonu
    cizgi_tepki = np.maximum(
        0.0,
        (dolu[:-2, 1:-1] + dolu[2:, 1:-1] + dolu[1:-1, :-2] + dolu[1:-1, 2:]) * 0.25
        - dolu[1:-1, 1:-1],
    )
    ic_gecerli = (
        gecerli[:-2, 1:-1]
        & gecerli[2:, 1:-1]
        & gecerli[1:-1, :-2]
        & gecerli[1:-1, 2:]
        & gecerli[1:-1, 1:-1]
        & gecerli[:-2, :-2]
        & gecerli[2:, 2:]
        & gecerli[:-2, 2:]
        & gecerli[2:, :-2]
    )
    cizgi_tepki = np.where(ic_gecerli, cizgi_tepki, 0.0)

    # Kare (1024x1024) 2B FFT + 90° dik simetri filtresi:
    # Gerçek kareli kâğıtta yatay ve dikey çizgiler birbirine dik eşit aralıklıdır;
    # tek yönlü maske kenarı yansımaları 90° çarpımında elenir.
    n_fft = 1024
    ham_spektrum = np.abs(np.fft.fftshift(np.fft.fft2(cizgi_tepki, s=(n_fft, n_fft))))
    spektrum = np.sqrt(ham_spektrum * np.rot90(ham_spektrum))
    sh, sw = n_fft, n_fft
    cy, cx = sh // 2, sw // 2
    yy, xx = np.ogrid[:sh, :sw]
    frekans_r = np.hypot((xx - cx) / float(sw), (yy - cy) / float(sh))

    # 1 kare en az 7 piksel, en çok görüntünün 1/8'i genişlikte olabilir
    bant = (frekans_r >= 1.0 / 90.0) & (frekans_r <= 1.0 / 7.0)
    bant_degerleri = spektrum[bant]
    if len(bant_degerleri) == 0:
        raise ValueError("Kâğıt dokusu frekans analizi yapılamadı.")

    bant_spektrum = np.where(bant, spektrum, 0.0)
    iy, ix = np.unravel_index(int(np.argmax(bant_spektrum)), bant_spektrum.shape)
    zirve = float(spektrum[iy, ix])
    medyan = float(np.median(bant_degerleri)) + 1e-9
    snr = zirve / medyan

    if snr < 5.5:
        raise ValueError(
            "Altlık yüzeyinde düzenli bir kareli kâğıt deseni tespit edilemedi "
            f"(sinyal oranı: {snr:.1f}). Lütfen kumpas ölçüsüyle ölçekleyin."
        )

    # 3x3 komşulukta alt-piksel (parabolik) tepe iyileştirmesi
    dy_sub = 0.0
    dx_sub = 0.0
    if 1 <= iy < sh - 1 and 1 <= ix < sw - 1:
        y_m, y_0, y_p = spektrum[iy - 1, ix], spektrum[iy, ix], spektrum[iy + 1, ix]
        payda_y = y_m - 2.0 * y_0 + y_p
        if abs(payda_y) > 1e-9:
            dy_sub = float(np.clip(0.5 * (y_m - y_p) / payda_y, -0.5, 0.5))
        x_m, x_0, x_p = spektrum[iy, ix - 1], spektrum[iy, ix], spektrum[iy, ix + 1]
        payda_x = x_m - 2.0 * x_0 + x_p
        if abs(payda_x) > 1e-9:
            dx_sub = float(np.clip(0.5 * (x_m - x_p) / payda_x, -0.5, 0.5))

    hassas_frekans = float(
        np.hypot(((ix + dx_sub) - cx) / float(sw), ((iy + dy_sub) - cy) / float(sh))
    )
    kare_birim = adim / hassas_frekans
    olcek_katsayisi = kare_mm / kare_birim

    return {
        "kare_mm": round(kare_mm, 3),
        "tespit_edilen_kare_birim": round(kare_birim, 6),
        "olcek_katsayisi": round(olcek_katsayisi, 6),
        "sinyal_orani": round(snr, 2),
    }
