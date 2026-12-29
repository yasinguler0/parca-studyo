"""
Parça Stüdyosu — Aşama 6: Baskıya Hazırlama, Tolerans Telafisi, Deneme Parçası,
Sürüm Geçmişi, Baskı Günlüğü ve ZIP Dışa Aktarma (disa_aktar.py)

Temel ilke:
  4. Adımda kumpasla ölçülen gerçek (nominal) parametreler `taslak.json` içinde
  ASLA değiştirilmez. Malzeme çekme payı (ör. Qidi Q2 + ASA için XY +%0.5, Z +%0.2)
  ve delik/pim geçme boşluğu yalnızca baskı modeli (`baski_hazir.stl` / `.step` ve
  isteğe bağlı bölgesel `deneme_parcasi.stl` / `.step`) üretilirken uygulanır.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Optional

from backend.ayarlar import python_alt_komut
from backend.projeler import json_oku, json_yaz, simdi_iso

VARSAYILAN_TOLERANS = {
    "profil": "qidi_q2_asa",
    "yazici_malzeme": "Mühendislik Filamenti (ASA)",
    "cekme_xy_yuzde": 0.50,
    "cekme_z_yuzde": 0.20,
    "delik_payi_mm": 0.20,
    "pim_payi_mm": -0.10,
}

TOLERANS_PROFILLERI = [
    {
        "id": "qidi_q2_asa",
        "ad": "ASA — Mühendislik Filamenti (Varsayılan)",
        "cekme_xy_yuzde": 0.50,
        "cekme_z_yuzde": 0.20,
        "delik_payi_mm": 0.20,
        "pim_payi_mm": -0.10,
    },
    {
        "id": "qidi_q2_abs",
        "ad": "ABS — Mühendislik Filamenti",
        "cekme_xy_yuzde": 0.60,
        "cekme_z_yuzde": 0.25,
        "delik_payi_mm": 0.20,
        "pim_payi_mm": -0.10,
    },
    {
        "id": "petg_pla",
        "ad": "PETG / PLA (Düşük Çekme)",
        "cekme_xy_yuzde": 0.00,
        "cekme_z_yuzde": 0.00,
        "delik_payi_mm": 0.15,
        "pim_payi_mm": -0.05,
    },
    {
        "id": "ham_olcu",
        "ad": "Telafisiz (Tam Kumpas Ölçüsü)",
        "cekme_xy_yuzde": 0.00,
        "cekme_z_yuzde": 0.00,
        "delik_payi_mm": 0.00,
        "pim_payi_mm": 0.00,
    },
]

_KONUM_DERINLIK_KELIMELERI = (
    "mesafe",
    "konum",
    "merkez",
    "aralik",
    "derinlik",
    "yukseklik",
    "kalinlik",
    "boy",
    "uzunluk",
    "_x",
    "_y",
    "_z",
)
_CAP_GENISLIK_KELIMELERI = ("cap", "yaricap", "genislik", "yuva", "delik", "pim", "mil")


def _parametre_telafi_turu(p: dict) -> Optional[tuple[str, float]]:
    """
    Parametrenin iç delik/yuva mı yoksa dış pim mi olduğunu ve çarpanını (çap=1.0, yarıçap=0.5)
    belirler. Konum, merkez mesafesi ve derinlik parametrelerine ASLA dokunmaz.
    """
    pid = (p.get("id") or "").lower()
    ad = (p.get("ad") or "").lower()
    kat = (p.get("kategori") or "").lower()

    # Konum / mesafe / derinlik parametrelerini koru (delikler kaymasın!)
    if kat == "konum":
        return None
    for k in _KONUM_DERINLIK_KELIMELERI:
        if pid.endswith(k) or f"{k}_" in pid:
            # Ancak "delik_cap" gibi doğrudan çap belirtenleri hariç tut
            if "cap" not in pid and "yaricap" not in pid:
                return None

    carpan = 0.5 if ("yaricap" in pid or "yarıçap" in ad) else 1.0

    if kat == "delik":
        return ("delik", carpan)
    if kat == "pim":
        return ("pim", carpan)

    # Kategorisi diger/dis_boyut olarak yazılmış ama adı açıkça delik/yuva çapıysa
    if ("cap" in pid or "yaricap" in pid) and any(x in pid or x in ad for x in ("delik", "yuva", "rulman", "vida")):
        return ("delik", carpan)
    if ("cap" in pid or "yaricap" in pid) and any(x in pid or x in ad for x in ("pim", "mil", "burc")):
        return ("pim", carpan)
    return None


def toleransli_parametreleri_hesapla(
    parametreler: list[dict],
    tolerans: dict,
) -> tuple[dict[str, float], list[dict]]:
    """
    Nominal parametre listesini bozmadan baskı için telafi edilmiş `{id: deger_mm}` sözlüğü
    ve kullanıcıya gösterilecek şeffaf fark tablosunu döndürür.
    """
    delik_payi = float(tolerans.get("delik_payi_mm", 0.0))
    pim_payi = float(tolerans.get("pim_payi_mm", 0.0))

    sozluk: dict[str, float] = {}
    uygulanan: list[dict] = []

    for p in parametreler:
        pid = p["id"]
        nominal = float(p["deger_mm"])
        tur_bilgi = _parametre_telafi_turu(p)
        yeni = nominal
        neden = None
        if tur_bilgi:
            tur, carpan = tur_bilgi
            if tur == "delik" and abs(delik_payi) > 1e-6:
                fark = round(delik_payi * carpan, 4)
                yeni = max(0.1, round(nominal + fark, 4))
                neden = f"İç delik/yuva payı ({fark:+.2f} mm)"
            elif tur == "pim" and abs(pim_payi) > 1e-6:
                fark = round(pim_payi * carpan, 4)
                yeni = max(0.1, round(nominal + fark, 4))
                neden = f"Dış pim/geçme payı ({fark:+.2f} mm)"
        sozluk[pid] = yeni
        if neden and abs(yeni - nominal) > 1e-6:
            uygulanan.append(
                {
                    "id": pid,
                    "ad": p.get("ad", pid),
                    "nominal_mm": round(nominal, 3),
                    "baski_mm": round(yeni, 3),
                    "neden": neden,
                }
            )
    return sozluk, uygulanan


BASKI_CALISTIRICI = r'''
import json, sys, traceback
from pathlib import Path

katman_yolu = Path(sys.argv[1])
param_yolu = Path(sys.argv[2])
ayar_yolu = Path(sys.argv[3])
stl_yolu = Path(sys.argv[4])
step_yolu = Path(sys.argv[5])

try:
    from build123d import Align, Box, Pos, export_step, export_stl, scale

    katmanlar = json.loads(katman_yolu.read_text(encoding="utf-8"))
    parametreler = json.loads(param_yolu.read_text(encoding="utf-8"))
    ayar = json.loads(ayar_yolu.read_text(encoding="utf-8"))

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
        exec(compile(kod, f"<katman:{k.get('id', idx+1)}>", "exec"), ortam, ortam)
        if "adim" in ortam and callable(ortam["adim"]):
            sonuc = ortam["adim"](parca, parametreler)
        elif "model_uret" in ortam and callable(ortam["model_uret"]):
            sonuc = ortam["model_uret"](parametreler)
        else:
            raise RuntimeError("Katman kodunda 'adim(parca, p)' fonksiyonu bulunamadı.")
        if hasattr(sonuc, "part"):
            sonuc = sonuc.part
        if sonuc is None:
            raise RuntimeError(f"Katman '{k.get('ad', idx+1)}' boş döndürdü.")
        parca = sonuc
        calisan_sayisi += 1

    if parca is None or calisan_sayisi == 0:
        raise RuntimeError("Aktif CAD katmanı bulunamadı.")

    # 1) Malzeme çekme telafisi (XY ve Z ayrı ölçeklenir)
    xy_oran = 1.0 + float(ayar.get("cekme_xy_yuzde", 0.0)) / 100.0
    z_oran = 1.0 + float(ayar.get("cekme_z_yuzde", 0.0)) / 100.0
    if abs(xy_oran - 1.0) > 1e-6 or abs(z_oran - 1.0) > 1e-6:
        parca = scale(parca, by=(xy_oran, xy_oran, z_oran))

    tam_bb = parca.bounding_box()
    tam_sinirlar = {
        "min_x": round(float(tam_bb.min.X), 3),
        "max_x": round(float(tam_bb.max.X), 3),
        "min_y": round(float(tam_bb.min.Y), 3),
        "max_y": round(float(tam_bb.max.Y), 3),
        "min_z": round(float(tam_bb.min.Z), 3),
        "max_z": round(float(tam_bb.max.Z), 3),
    }

    # 2) İsteğe bağlı bölgesel deneme parçası kesimi
    kesim = ayar.get("kesim")
    if kesim:
        x1, x2 = sorted([float(kesim["min_x"]), float(kesim["max_x"])])
        y1, y2 = sorted([float(kesim["min_y"]), float(kesim["max_y"])])
        z1, z2 = sorted([float(kesim["min_z"]), float(kesim["max_z"])])
        dx, dy, dz = x2 - x1, y2 - y1, z2 - z1
        if dx < 1.0 or dy < 1.0 or dz < 0.5:
            raise RuntimeError("Deneme parçası kesim kutusu çok küçük (en az 1 × 1 × 0.5 mm olmalıdır).")
        kutu = Pos(0.5 * (x1 + x2), 0.5 * (y1 + y2), 0.5 * (z1 + z2)) * Box(
            dx, dy, dz, align=(Align.CENTER, Align.CENTER, Align.CENTER)
        )
        parca = parca & kutu
        katilar = parca.solids() if hasattr(parca, "solids") else []
        if not katilar:
            raise RuntimeError("Seçilen kesim kutusu parçayla kesişmiyor. Kutuyu parçanın üzerine getirin.")
        hacim = round(float(sum(s.volume for s in katilar)), 2)
    else:
        katilar = parca.solids() if hasattr(parca, "solids") else []
        hacim = round(float(sum(s.volume for s in katilar)) if katilar else float(getattr(parca, "volume", 0.0)), 2)

    bb = parca.bounding_box()
    boyut = [
        round(float(bb.max.X - bb.min.X), 3),
        round(float(bb.max.Y - bb.min.Y), 3),
        round(float(bb.max.Z - bb.min.Z), 3),
    ]

    export_stl(parca, str(stl_yolu), tolerance=0.015, angular_tolerance=0.08)
    try:
        export_step(parca, str(step_yolu))
    except Exception:
        pass

    print(
        json.dumps(
            {
                "ok": True,
                "boyut_mm": boyut,
                "hacim_mm3": hacim,
                "tam_sinirlar": tam_sinirlar,
            }
        )
    )
except Exception as e:
    print(json.dumps({"ok": False, "hata": str(e), "iz": traceback.format_exc()}))
    sys.exit(1)
'''


def baski_modeli_uret(
    katmanlar: list[dict],
    nominal_parametreler: list[dict],
    tolerans: dict,
    cad_klasoru: Path,
    kesim: Optional[dict] = None,
    zaman_asimi: int = 45,
) -> dict:
    """
    Tolerans ve çekme payı uygulanmış baskıya hazır modeli (`baski_hazir.stl` / `.step`)
    veya `kesim` verildiyse bölgesel deneme parçasını (`deneme_parcasi.stl` / `.step`) üretir.
    """
    cad_klasoru.mkdir(parents=True, exist_ok=True)
    param_sozluk, uygulanan_farklar = toleransli_parametreleri_hesapla(nominal_parametreler, tolerans)

    onek = "deneme_parcasi" if kesim else "baski_hazir"
    katman_yolu = cad_klasoru / f"_{onek}_katmanlar.json"
    param_yolu = cad_klasoru / f"_{onek}_paramlar.json"
    ayar_yolu = cad_klasoru / f"_{onek}_ayar.json"
    stl_yolu = cad_klasoru / f"{onek}.stl"
    step_yolu = cad_klasoru / f"{onek}.step"

    ayar = {
        "cekme_xy_yuzde": float(tolerans.get("cekme_xy_yuzde", 0.0)),
        "cekme_z_yuzde": float(tolerans.get("cekme_z_yuzde", 0.0)),
        "kesim": kesim,
    }

    katman_yolu.write_text(json.dumps(katmanlar, ensure_ascii=False, indent=2), encoding="utf-8")
    param_yolu.write_text(json.dumps(param_sozluk, ensure_ascii=False, indent=2), encoding="utf-8")
    ayar_yolu.write_text(json.dumps(ayar, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        sonuc = subprocess.run(
            python_alt_komut(
                BASKI_CALISTIRICI,
                str(katman_yolu),
                str(param_yolu),
                str(ayar_yolu),
                str(stl_yolu),
                str(step_yolu),
            ),
            capture_output=True,
            text=True,
            timeout=zaman_asimi,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Baskı modeli üretimi {zaman_asimi} saniyeyi aştı.")
    finally:
        for gecici in (katman_yolu, param_yolu, ayar_yolu):
            gecici.unlink(missing_ok=True)

    satirlar = [s.strip() for s in (sonuc.stdout or "").splitlines() if s.strip()]
    veri = None
    for s in reversed(satirlar):
        try:
            veri = json.loads(s)
            break
        except Exception:
            continue

    if sonuc.returncode != 0 or not veri or not veri.get("ok"):
        hata = (veri or {}).get("hata") or (sonuc.stderr or "").strip() or "Baskı modeli üretilemedi."
        raise RuntimeError(hata)

    if not stl_yolu.is_file() or stl_yolu.stat().st_size == 0:
        raise RuntimeError("Baskı STL dosyası oluşturulamadı.")

    return {
        "stl_dosyasi": stl_yolu.name,
        "step_dosyasi": step_yolu.name if step_yolu.is_file() else None,
        "boyut_mm": veri["boyut_mm"],
        "hacim_mm3": veri["hacim_mm3"],
        "tam_sinirlar": veri["tam_sinirlar"],
        "uygulanan_farklar": uygulanan_farklar,
        "tarih": simdi_iso(),
    }


def dosya_adi_temizle(metin: str) -> str:
    """Türkçe karakterleri koruyarak güvenli indirme dosya adı kökü üretir."""
    harita = str.maketrans("çğıöşüÇĞİÖŞÜ ", "cgiosuCGIOSU_")
    temiz = (metin or "parca").translate(harita)
    temiz = re.sub(r"[^A-Za-z0-9_-]+", "_", temiz).strip("_")
    return (temiz[:48] or "parca").lower()


def proje_zip_olustur(proje_klasoru: Path) -> tuple[bytes, str]:
    """
    Projenin tüm CAD çıktılarını, Python katman kodunu, proje/ölçek/cetvel/baskı günlüğü
    kayıtlarını ve temizlenmiş tarama ağını tek bir taşınabilir ZIP arşivinde toplar.
    Gizli anahtar veya ortam dosyası (.env) ASLA dahil edilmez.
    """
    meta = json_oku(proje_klasoru / "proje.json", {})
    kok_ad = dosya_adi_temizle(meta.get("ad") or proje_klasoru.name)
    zip_adi = f"{kok_ad}_proje_paketi.zip"

    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 1) Temel proje ve günlük JSON kayıtları
        for j_ad in ("proje.json", "baski_gunlugu.json"):
            j_yol = proje_klasoru / j_ad
            if j_yol.is_file():
                zf.write(j_yol, f"{kok_ad}/{j_ad}")

        # 2) CAD modelleri, Python kodu ve görseller
        cad_dir = proje_klasoru / "cad"
        if cad_dir.is_dir():
            for ad in (
                "baski_hazir.stl",
                "baski_hazir.step",
                "deneme_parcasi.stl",
                "deneme_parcasi.step",
                "taslak.stl",
                "taslak.step",
                "model_kodu.py",
                "taslak.json",
                "tolerans.json",
                "surumler.json",
                "tarama_4aci.png",
                "cad_4aci.png",
            ):
                f = cad_dir / ad
                if f.is_file():
                    zf.write(f, f"{kok_ad}/cad/{ad}")

        # 3) Ölçek, kumpas planı, cetvel ve dokulu/kalibre 3B tarama dosyaları
        tarama_dir = proje_klasoru / "tarama"
        if tarama_dir.is_dir():
            for ad in ("olcek.json", "kumpas_plani.json", "cetvel.json", "geometri_analiz.json"):
                f = tarama_dir / ad
                if f.is_file():
                    zf.write(f, f"{kok_ad}/tarama/{ad}")
            for desen in ("kalibre_*.obj", "temiz_*.obj", "*.mtl", "*_tex0.png"):
                for f in sorted(tarama_dir.glob(desen)):
                    zf.write(f, f"{kok_ad}/tarama/{f.name}")

        # 4) Baskı günlüğü fotoğrafları (varsa)
        bf_dir = proje_klasoru / "baski_fotolar"
        if bf_dir.is_dir():
            for f in sorted(bf_dir.iterdir()):
                if f.is_file() and not f.name.startswith("."):
                    zf.write(f, f"{kok_ad}/baski_fotolar/{f.name}")

        # 5) Kısa Türkçe OKUBENI.txt özeti
        okubeni = [
            f"Parça Adı: {meta.get('ad', '-')}",
            f"Açıklama : {meta.get('aciklama') or '-'}",
            f"Paket Tarihi: {simdi_iso()}",
            "",
            "Klasör İçeriği:",
            "- cad/baski_hazir.stl & .step : Malzeme çekme ve geçme toleransı uygulanmış 3D baskı dosyaları",
            "- cad/deneme_parcasi.stl      : (Kesildiyse) hızlı uyum testi için bölgesel deneme parçası",
            "- cad/taslak.stl & .step      : Kumpasla ölçülen tam (telafisiz) referans CAD modeli",
            "- cad/model_kodu.py           : Katmanlı build123d parametrik Python kaynak kodu",
            "- baski_gunlugu.json          : Deneme baskısı uyum ve ayar notları",
        ]
        zf.writestr(f"{kok_ad}/OKUBENI.txt", "\n".join(okubeni))

    return tampon.getvalue(), zip_adi


def tolerans_oku(proje_klasoru: Path) -> dict[str, Any]:
    kayit = json_oku(proje_klasoru / "cad" / "tolerans.json", None)
    if isinstance(kayit, dict):
        return {**VARSAYILAN_TOLERANS, **kayit}
    return dict(VARSAYILAN_TOLERANS)


def tolerans_kaydet(proje_klasoru: Path, veri: dict[str, Any]) -> dict[str, Any]:
    birlesik = {**VARSAYILAN_TOLERANS, **veri, "guncelleme": simdi_iso()}
    (proje_klasoru / "cad").mkdir(parents=True, exist_ok=True)
    json_yaz(proje_klasoru / "cad" / "tolerans.json", birlesik)
    return birlesik
