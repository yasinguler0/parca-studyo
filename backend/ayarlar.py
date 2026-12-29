"""
Parça Stüdyosu — Çalışma Ortamı, Paketlenmiş (.app) Yollar ve Ayar Yönetimi (ayarlar.py)

Hem geliştirici ortamında (`./baslat.sh`) hem de tam bağımsız macOS uygulama paketi
(`Parça Stüdyosu.app` / PyInstaller) içinde aynı kodun sorunsuz çalışmasını sağlar:
- Paketlenmiş `.app` içinde uygulama klasörü salt-okunur olduğu için proje verileri ve
  `.env` ayar dosyası otomatik olarak `~/Library/Application Support/ParcaStudyo/`
  altında saklanır.
- `build123d` alt süreçleri, normal Python'da `python -c`, PyInstaller paketinde ise
  `parca-sunucu --calistir-kod` bayrağıyla çağrılır.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

DESTEKLENEN_MODELLER = [
    "gemini-2.5-flash",
    "gemini-3.8-flash",
    "gemini-2.5-pro",
]


def paketli_mi() -> bool:
    return bool(getattr(sys, "frozen", False))


def kaynak_dizini() -> Path:
    ozel = (os.environ.get("PARCA_KAYNAK_DIZINI") or "").strip()
    if ozel:
        return Path(ozel).expanduser().resolve()
    if paketli_mi():
        return Path(getattr(sys, "_MEIPASS")).resolve()
    return Path(__file__).resolve().parent.parent


def veri_dizini() -> Path:
    ozel = (os.environ.get("PARCA_VERI_DIZINI") or "").strip()
    if ozel:
        d = Path(ozel).expanduser().resolve()
    elif paketli_mi():
        d = Path.home() / "Library" / "Application Support" / "ParcaStudyo"
    else:
        d = kaynak_dizini() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def env_yolu() -> Path:
    ozel = (os.environ.get("PARCA_ENV_YOLU") or "").strip()
    if ozel:
        return Path(ozel).expanduser().resolve()
    if paketli_mi() or (os.environ.get("PARCA_VERI_DIZINI") or "").strip():
        return veri_dizini() / ".env"
    return kaynak_dizini() / ".env"


def arayuz_dizini() -> Path:
    ozel = (os.environ.get("PARCA_ARAYUZ_DIZINI") or "").strip()
    if ozel:
        return Path(ozel).expanduser().resolve()
    return kaynak_dizini() / "frontend"


def tarayici_yolu() -> Path:
    ozel = (os.environ.get("PARCA_TARAYICI_YOLU") or "").strip()
    if ozel:
        return Path(ozel).expanduser().resolve()
    k = kaynak_dizini()
    adaylar = [
        k / "bin" / "parca-tarama",
        k.parent / "bin" / "parca-tarama",
        k / "scanner" / ".build" / "release" / "parca-tarama",
    ]
    for a in adaylar:
        if a.is_file():
            return a
    return adaylar[-1]


def python_alt_komut(kod: str, *argumanlar: str) -> list[str]:
    if paketli_mi():
        return [sys.executable, "--calistir-kod", kod, *argumanlar]
    return [sys.executable, "-c", kod, *argumanlar]


def _anahtar_maskele(anahtar: str) -> str:
    temiz = (anahtar or "").strip()
    if not temiz or "buraya-" in temiz.lower():
        return ""
    if len(temiz) <= 8:
        return "••••"
    return f"{temiz[:4]}••••••••{temiz[-4:]}"


def ayarlari_oku() -> dict:
    yol = env_yolu()
    if yol.is_file():
        load_dotenv(yol, override=True)
    anahtar = (os.getenv("GEMINI_API_KEY") or "").strip()
    gecerli = bool(anahtar) and "buraya-" not in anahtar.lower()
    model = (os.getenv("GEMINI_MODEL") or DESTEKLENEN_MODELLER[0]).strip() or DESTEKLENEN_MODELLER[0]
    return {
        "hazir": gecerli,
        "maskeli_anahtar": _anahtar_maskele(anahtar) if gecerli else "",
        "saglayici": "gemini",
        "model": model,
        "modeller": DESTEKLENEN_MODELLER,
        "veri_dizini": str(veri_dizini()),
        "env_yolu": str(yol),
    }


def ayarlari_kaydet(yeni_anahtar: str | None, model: str | None) -> dict:
    mevcut = ayarlari_oku()
    yol = env_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)

    eski_anahtar = (os.getenv("GEMINI_API_KEY") or "").strip()
    if yeni_anahtar is not None and yeni_anahtar.strip():
        son_anahtar = yeni_anahtar.strip()
    else:
        son_anahtar = eski_anahtar

    secilen_model = (model or mevcut["model"] or DESTEKLENEN_MODELLER[0]).strip()
    satirlar = [
        f"GEMINI_API_KEY={son_anahtar}",
        f"GEMINI_MODEL={secilen_model}",
        "",
    ]
    yol.write_text("\n".join(satirlar), encoding="utf-8")
    try:
        os.chmod(yol, 0o600)
    except OSError:
        pass
    os.environ["GEMINI_API_KEY"] = son_anahtar
    os.environ["GEMINI_MODEL"] = secilen_model
    return ayarlari_oku()
