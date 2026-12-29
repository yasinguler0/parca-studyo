"""
Parça Stüdyosu — Tekil Sunucu ve CAD Alt-Süreç Giriş Noktası (sunucu_baslat.py)

1. `--calistir-kod <python_kodu> <arg1> ...` ile çağrıldığında FastAPI'yi hiç yüklemeden
   yalnızca verilen `build123d` CAD üretim kodunu çalıştırıp çıkar (PyInstaller uyumu).
2. Normal çağrıldığında yerel FastAPI sunucusunu (`127.0.0.1:<port>`) başlatır.
"""

from __future__ import annotations

import sys


def _cad_isci_modu_kontrol() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--calistir-kod":
        kod = sys.argv[2]
        sys.argv = ["-c", *sys.argv[3:]]
        ortam = {"__name__": "__main__", "__builtins__": __builtins__}
        exec(compile(kod, "<cad-iscisi>", "exec"), ortam, ortam)
        sys.exit(0)


_cad_isci_modu_kontrol()

import argparse  # noqa: E402
import multiprocessing  # noqa: E402
import os  # noqa: E402
import signal  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import uvicorn  # noqa: E402

# PyInstaller için açık modül referansları (statik analizde eksiksiz paketlensin)
import build123d  # noqa: F401, E402
import scipy.spatial  # noqa: F401, E402
import PIL.Image  # noqa: F401, E402
from google import genai as _genai  # noqa: F401, E402
from backend.main import app  # noqa: E402


def _ebeveyn_izleyici(ebeveyn_pid: int) -> None:
    """Ana macOS penceresi kapanırsa veya zorla sonlandırılırsa sunucuyu da otomatik kapatır."""
    while True:
        time.sleep(1.2)
        if os.getppid() != ebeveyn_pid:
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.8)
            os._exit(0)
        try:
            os.kill(ebeveyn_pid, 0)
        except ProcessLookupError:
            os._exit(0)
        except PermissionError:
            pass


def ana() -> None:
    multiprocessing.freeze_support()
    ayristirici = argparse.ArgumentParser(description="Parça Stüdyosu Yerel Sunucu")
    ayristirici.add_argument("--host", default="127.0.0.1")
    ayristirici.add_argument("--port", type=int, default=8000)
    ayristirici.add_argument("--ebeveyn-pid", type=int, default=0)
    args = ayristirici.parse_args()
    if args.ebeveyn_pid > 0:
        threading.Thread(target=_ebeveyn_izleyici, args=(args.ebeveyn_pid,), daemon=True).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    ana()
