"""
Parça Stüdyosu — Güvenli build123d Çalıştırıcı (cad_motor.py)

AI tarafından üretilen veya kullanıcının güncellediği parametrelerle çalışan
`model_uret(p: dict)` fonksiyonunu ayrı bir Python alt sürecinde (zaman aşımıyla)
çalıştırır; STL ve STEP dosyalarını üretir ve gerçek CAD boyut zarfını döndürür.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CALISTIRICI_KODU = r'''
import json, sys, traceback
from pathlib import Path

kod_yolu = Path(sys.argv[1])
param_yolu = Path(sys.argv[2])
stl_yolu = Path(sys.argv[3])
step_yolu = Path(sys.argv[4])

try:
    import build123d as b3d
    from build123d import export_stl, export_step

    parametreler = json.loads(param_yolu.read_text(encoding="utf-8"))
    kaynak = kod_yolu.read_text(encoding="utf-8")

    if "Mode.SUBTRACT" in kaynak and "BuildPart" not in kaynak:
        raise RuntimeError(
            "Kodda Mode.SUBTRACT kullanılmış ama 'with BuildPart() as parca:' bloğu yok; "
            "tüm Box ve Cylinder işlemleri 'with BuildPart() as parca:' içinde olmalı ve 'return parca.part' dönmelidir."
        )

    ortam = {"__builtins__": __builtins__}
    exec(compile(kaynak, str(kod_yolu), "exec"), ortam, ortam)

    if "model_uret" not in ortam or not callable(ortam["model_uret"]):
        raise RuntimeError("Kodda 'model_uret(p)' fonksiyonu bulunamadı.")

    sonuc = ortam["model_uret"](parametreler)
    if hasattr(sonuc, "part"):
        sonuc = sonuc.part
    if sonuc is None:
        raise RuntimeError("model_uret(p) boş (None) döndürdü.")

    export_stl(sonuc, str(stl_yolu), tolerance=0.02, angular_tolerance=0.1)
    try:
        export_step(sonuc, str(step_yolu))
    except Exception:
        pass

    bb = sonuc.bounding_box()
    boyut = [
        round(float(bb.max.X - bb.min.X), 3),
        round(float(bb.max.Y - bb.min.Y), 3),
        round(float(bb.max.Z - bb.min.Z), 3),
    ]
    hacim = round(float(getattr(sonuc, "volume", 0.0)), 2)
    print(json.dumps({"ok": True, "boyut_mm": boyut, "hacim_mm3": hacim}))
except Exception as e:
    print(json.dumps({"ok": False, "hata": str(e), "iz": traceback.format_exc()}))
    sys.exit(1)
'''


def cad_model_uret(
    kod: str,
    parametreler: dict[str, float],
    cikti_klasoru: Path,
    zaman_asimi: int = 45,
) -> dict:
    """`build123d` kodunu ayrı süreçte çalıştırır; `taslak.stl` ve `taslak.step` üretir."""
    cikti_klasoru.mkdir(parents=True, exist_ok=True)
    kod_yolu = cikti_klasoru / "model_kodu.py"
    param_yolu = cikti_klasoru / "parametreler_calistir.json"
    stl_yolu = cikti_klasoru / "taslak.stl"
    step_yolu = cikti_klasoru / "taslak.step"

    kod_yolu.write_text(kod, encoding="utf-8")
    param_yolu.write_text(json.dumps(parametreler, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        sonuc = subprocess.run(
            [
                sys.executable,
                "-c",
                CALISTIRICI_KODU,
                str(kod_yolu),
                str(param_yolu),
                str(stl_yolu),
                str(step_yolu),
            ],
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
        raise RuntimeError(f"{hata}\n{iz[-800:]}")

    if not stl_yolu.is_file() or stl_yolu.stat().st_size == 0:
        raise RuntimeError("STL dosyası oluşturulamadı.")

    return {
        "stl_dosyasi": stl_yolu.name,
        "step_dosyasi": step_yolu.name if step_yolu.is_file() else None,
        "boyut_mm": veri["boyut_mm"],
        "hacim_mm3": veri["hacim_mm3"],
    }
