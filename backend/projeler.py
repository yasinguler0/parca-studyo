"""
Parça Stüdyosu — Proje klasörleri ve arka plan tarama yöneticisi (projeler.py)

Her parça ayrı bir proje klasöründe tutulur:
  data/projeler/<proje_id>/
    proje.json       -> ad, tarihler, son tarama sonucu
    fotograflar/     -> kullanıcının yüklediği orijinal fotoğraflar
    kucuk/           -> arayüzde gösterilen küçük JPEG önizlemeler (macOS 'sips' aracıyla)
    tarama/          -> Object Capture çıktısı (OBJ/MTL/doku), temizlenmiş ağ, geometri analizi,
                        ölçek (olcek.json) ve cetvel ölçümleri (cetvel.json)
    tarama_gecici/   -> tarama sürerken kullanılan geçici klasör; başarılı olursa tarama/ olur
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Callable, Optional
from urllib.parse import quote

FOTO_UZANTILARI = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".tif", ".tiff"}
ID_DESENI = re.compile(r"^[a-z0-9][a-z0-9-]{5,63}$")
TEMIZ_ONEK = "temiz_"

ILERLEME_DESENI = re.compile(r"^İlerleme: %(\d+)")
ASAMA_DESENI = re.compile(r"^Aşama: (.+?)(?:\s+\(tahmini kalan: (.+)\))?$")
KATILAN_DESENI = re.compile(r"^Modele katılan\s*:\s*(.+)$")


def simdi_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def json_oku(yol: Path, varsayilan: Any) -> Any:
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except Exception:
        return varsayilan


def json_yaz(yol: Path, veri: Any) -> None:
    gecici = yol.with_name(yol.name + ".tmp")
    gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    gecici.replace(yol)


def guvenli_dosya_adi(ad: str) -> str:
    temiz = Path((ad or "").replace("\\", "/")).name.strip()
    if not temiz or temiz.startswith(".") or ".." in temiz or "\x00" in temiz or len(temiz) > 200:
        raise ValueError(f"Geçersiz dosya adı: {ad!r}")
    return temiz


def tarama_obj_var_mi(klasor: Path) -> bool:
    if not klasor.is_dir():
        return False
    return any(
        f.suffix.lower() == ".obj"
        and not f.name.startswith(TEMIZ_ONEK)
        and not f.name.startswith("kalibre_")
        and not f.name.startswith("onarilmis_")
        for f in klasor.iterdir()
    )


def kucuk_resim_uret(kaynak: Path, hedef: Path, boyut: int = 480) -> bool:
    """HEIC dahil fotoğraflardan tarayıcıda gösterilebilen küçük JPEG üretir (macOS 'sips')."""
    hedef.parent.mkdir(parents=True, exist_ok=True)
    try:
        sonuc = subprocess.run(
            [
                "/usr/bin/sips", "-s", "format", "jpeg", "-s", "formatOptions", "78",
                "-Z", str(boyut), str(kaynak), "--out", str(hedef),
            ],
            capture_output=True,
            timeout=90,
        )
    except Exception:
        return False
    return sonuc.returncode == 0 and hedef.exists()


class ProjeDeposu:
    def __init__(self, kok: Path) -> None:
        self.kok = kok
        self.kok.mkdir(parents=True, exist_ok=True)
        self._kilit = threading.Lock()

    def yol(self, pid: str) -> Path:
        if not ID_DESENI.match(pid or ""):
            raise KeyError(pid)
        p = self.kok / pid
        if not (p / "proje.json").is_file():
            raise KeyError(pid)
        return p

    def kimlikler(self) -> list[str]:
        return [
            p.name
            for p in self.kok.iterdir()
            if p.is_dir() and ID_DESENI.match(p.name) and (p / "proje.json").is_file()
        ]

    def olustur(self, ad: str, aciklama: str = "") -> str:
        ad = (ad or "").strip()[:80] or "Adsız parça"
        aciklama_temiz = (aciklama or "").strip()[:500]
        pid = f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        p = self.kok / pid
        (p / "fotograflar").mkdir(parents=True)
        (p / "kucuk").mkdir()
        an = simdi_iso()
        json_yaz(
            p / "proje.json",
            {
                "id": pid,
                "ad": ad,
                "aciklama": aciklama_temiz,
                "olusturma": an,
                "guncelleme": an,
                "son_tarama": None,
            },
        )
        return pid

    def meta(self, pid: str) -> dict:
        return json_oku(self.yol(pid) / "proje.json", {})

    def meta_guncelle(self, pid: str, **alanlar: Any) -> dict:
        with self._kilit:
            yol = self.yol(pid) / "proje.json"
            m = json_oku(yol, {})
            m.update(alanlar)
            m["guncelleme"] = simdi_iso()
            json_yaz(yol, m)
            return m

    def dokun(self, pid: str) -> None:
        self.meta_guncelle(pid)

    def sil(self, pid: str) -> None:
        shutil.rmtree(self.yol(pid))

    def tarama_klasoru(self, pid: str) -> Path:
        return self.yol(pid) / "tarama"

    def fotograflar(self, pid: str) -> list[Path]:
        d = self.yol(pid) / "fotograflar"
        if not d.is_dir():
            return []
        return sorted(
            (
                f for f in d.iterdir()
                if f.is_file() and not f.name.startswith(".") and f.suffix.lower() in FOTO_UZANTILARI
            ),
            key=lambda f: f.name.lower(),
        )

    def kucuk_yolu(self, pid: str, foto_adi: str) -> Path:
        return self.yol(pid) / "kucuk" / f"{foto_adi}.jpg"

    def fotograf_kaydet(self, pid: str, ad: str, kaynak: BinaryIO) -> str:
        ad = guvenli_dosya_adi(ad)
        if Path(ad).suffix.lower() not in FOTO_UZANTILARI:
            raise ValueError("Desteklenmeyen dosya türü (HEIC, JPG, PNG, TIFF kabul edilir).")
        d = self.yol(pid) / "fotograflar"
        d.mkdir(exist_ok=True)
        hedef = d / ad
        sayac = 2
        while hedef.exists():
            hedef = d / f"{Path(ad).stem}_{sayac}{Path(ad).suffix}"
            sayac += 1
        with hedef.open("wb") as f:
            shutil.copyfileobj(kaynak, f, length=1024 * 1024)
        return hedef.name

    def fotograf_sil(self, pid: str, ad: str) -> None:
        ad = guvenli_dosya_adi(ad)
        foto = self.yol(pid) / "fotograflar" / ad
        if not foto.is_file():
            raise FileNotFoundError(ad)
        foto.unlink()
        kucuk = self.kucuk_yolu(pid, ad)
        if kucuk.exists():
            kucuk.unlink()

    def ozet(self, pid: str, canli: Optional[dict] = None) -> dict:
        p = self.yol(pid)
        m = json_oku(p / "proje.json", {})
        fotolar = self.fotograflar(pid)
        tarama_dir = p / "tarama"
        tarama_var = tarama_obj_var_mi(tarama_dir)
        kumpas_plani = json_oku(tarama_dir / "kumpas_plani.json", None) if tarama_var else None
        cad_var = bool(kumpas_plani) or (p / "cad" / "baski_hazir.stl").is_file()
        olcek = json_oku(tarama_dir / "olcek.json", None) if tarama_var else None
        son = m.get("son_tarama")

        olculer = (kumpas_plani or {}).get("olculer") or []
        olculen_adet = sum(1 for x in olculer if x.get("durum") == "olculdu")

        if canli and canli.get("calisiyor"):
            durum, metin = "taraniyor", f"Taranıyor %{canli.get('yuzde', 0)}"
        elif tarama_var and olcek and olcek.get("durum") == "olculdu" and olculer:
            durum, metin = "kalibre", f"Kumpas Kalibrasyonu ({olculen_adet}/{len(olculer)})"
        elif tarama_var and olcek and olcek.get("durum") == "olculdu":
            durum, metin = "olceklendi", "Ölçeklendi"
        elif tarama_var and olcek:
            durum, metin = "on_olcek", "Ön ölçek (tahmin)"
        elif tarama_var:
            durum, metin = "tarandi", "Tarandı • Ölçek bekliyor"
        elif son and not son.get("basarili"):
            durum, metin = "tarama_hatasi", "Tarama başarısız"
        elif fotolar:
            durum, metin = "tarama_bekliyor", "Tarama bekliyor"
        else:
            durum, metin = "fotograf_bekliyor", "Fotoğraf bekleniyor"

        kapak = None
        for f in fotolar:
            if self.kucuk_yolu(pid, f.name).exists():
                kapak = f"/api/projeler/{pid}/kucuk/{quote(f.name)}"
                break

        return {
            "id": pid,
            "ad": m.get("ad", pid),
            "aciklama": m.get("aciklama", ""),
            "olusturma": m.get("olusturma"),
            "guncelleme": m.get("guncelleme"),
            "foto_sayisi": len(fotolar),
            "kapak_url": kapak,
            "tarama_var": tarama_var,
            "cad_var": cad_var,
            "olcek_durumu": olcek.get("durum") if olcek else None,
            "olcek_katsayisi": olcek.get("olcek_katsayisi") if olcek else None,
            "durum": durum,
            "durum_metni": metin,
            "son_tarama": son,
        }


class TaramaYoneticisi:
    """Swift tarama programını arka planda çalıştırır, çıktısını satır satır okuyup ilerlemeyi tutar."""

    def __init__(self, depo: ProjeDeposu, tarayici: Path, tamamlaninca: Callable[[Path], None]) -> None:
        self.depo = depo
        self.tarayici = tarayici
        self.tamamlaninca = tamamlaninca
        self._kilit = threading.Lock()
        self._aktif: Optional[dict] = None
        self._surec: Optional[subprocess.Popen] = None

    def calisan_proje(self) -> Optional[str]:
        with self._kilit:
            if self._aktif and self._aktif["calisiyor"]:
                return self._aktif["proje_id"]
        return None

    def canli_durum(self, pid: str) -> Optional[dict]:
        with self._kilit:
            a = self._aktif
            if not a or a["proje_id"] != pid:
                return None
            kopya = {k: v for k, v in a.items() if k != "gunluk"}
            kopya["gunluk"] = list(a["gunluk"][-150:])
            kopya["gecen_sn"] = round((a.get("bitis") or time.time()) - a["baslangic"], 1)
            return kopya

    def baslat(self, pid: str, detay: str, hassas: bool, sirali: bool) -> dict:
        if detay not in {"reduced", "medium", "full"}:
            raise ValueError("Geçersiz detay seviyesi.")
        if not self.tarayici.is_file():
            raise RuntimeError(
                f"Tarama programı bulunamadı ({self.tarayici}). Uygulama paketini kontrol edin veya ./baslat.sh ile derleyin."
            )
        fotolar = self.depo.fotograflar(pid)
        if not fotolar:
            raise ValueError("Projede fotoğraf yok. Önce Fotoğraf adımında fotoğraf ekleyin.")

        with self._kilit:
            if self._aktif and self._aktif["calisiyor"]:
                raise RuntimeError("Şu an başka bir tarama çalışıyor. Aynı anda yalnızca bir tarama yapılabilir.")
            p = self.depo.yol(pid)
            gecici = p / "tarama_gecici"
            if gecici.exists():
                shutil.rmtree(gecici)
            komut = [str(self.tarayici), str(p / "fotograflar"), str(gecici), "--detay", detay]
            if hassas:
                komut.append("--hassas")
            if sirali:
                komut.append("--sirali")
            surec = subprocess.Popen(
                komut,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            self._surec = surec
            self._aktif = {
                "proje_id": pid,
                "calisiyor": True,
                "durum": "calisiyor",
                "yuzde": 0,
                "asama": "Başlatılıyor",
                "kalan": None,
                "baslangic": time.time(),
                "bitis": None,
                "gunluk": [],
                "reddedilen": 0,
                "atlanan": 0,
                "foto_sayisi": len(fotolar),
                "detay": detay,
                "hata": None,
                "iptal_istendi": False,
                "sonuc": None,
            }
        threading.Thread(target=self._izle, args=(pid, surec, gecici), daemon=True).start()
        durum = self.canli_durum(pid)
        assert durum is not None
        return durum

    def iptal(self, pid: str) -> None:
        with self._kilit:
            a = self._aktif
            if not (a and a["calisiyor"] and a["proje_id"] == pid):
                raise RuntimeError("Bu projede çalışan bir tarama yok.")
            a["iptal_istendi"] = True
            a["asama"] = "İptal ediliyor"
            if self._surec and self._surec.poll() is None:
                self._surec.terminate()

    def _izle(self, pid: str, surec: subprocess.Popen, gecici: Path) -> None:
        model_hatasi: Optional[str] = None
        katilan: Optional[str] = None
        assert surec.stdout is not None
        for ham in surec.stdout:
            satir = ham.rstrip()
            if not satir or satir.startswith("Warning (secondary thread)"):
                continue
            with self._kilit:
                a = self._aktif
                assert a is not None
                m = ILERLEME_DESENI.match(satir)
                if m:
                    a["yuzde"] = int(m.group(1))
                    continue
                m = ASAMA_DESENI.match(satir)
                if m:
                    a["asama"] = m.group(1).strip()
                    a["kalan"] = m.group(2)
                if satir.startswith("REDDEDİLDİ"):
                    a["reddedilen"] += 1
                elif satir.startswith("ATLANDI"):
                    a["atlanan"] += 1
                elif satir.startswith(("MODEL HATASI:", "HATA:", "OTURUM HATASI:")):
                    model_hatasi = satir.split(":", 1)[1].strip()
                k = KATILAN_DESENI.match(satir)
                if k:
                    katilan = k.group(1).strip()
                a["gunluk"].append(satir)
                if len(a["gunluk"]) > 400:
                    del a["gunluk"][:100]

        kod = surec.wait()
        with self._kilit:
            assert self._aktif is not None
            iptal = bool(self._aktif["iptal_istendi"])
            baslangic = self._aktif["baslangic"]

        basarili = kod == 0 and not iptal
        hata: Optional[str] = None
        if basarili:
            try:
                with self._kilit:
                    self._aktif["asama"] = "Altlık kâğıdı temizleniyor ve parça analiz ediliyor"
                    self._aktif["yuzde"] = 100
                hedef = self.depo.yol(pid) / "tarama"
                if hedef.exists():
                    shutil.rmtree(hedef)
                gecici.rename(hedef)
            except Exception as e:
                basarili = False
                hata = f"Tarama sonucu proje klasörüne taşınamadı: {e}"
            if basarili:
                try:
                    self.tamamlaninca(hedef)
                except Exception as e:
                    with self._kilit:
                        self._aktif["gunluk"].append(f"Uyarı: otomatik analiz yapılamadı ({e}).")
        else:
            shutil.rmtree(gecici, ignore_errors=True)
            if iptal:
                hata = "Tarama iptal edildi."
            else:
                hata = self._hata_aciklamasi(model_hatasi or f"Tarama programı {kod} koduyla sonlandı.")

        with self._kilit:
            a = self._aktif
            sonuc = {
                "basarili": basarili,
                "tarih": simdi_iso(),
                "sure_sn": round(time.time() - baslangic, 1),
                "detay": a["detay"],
                "foto_sayisi": a["foto_sayisi"],
                "reddedilen": a["reddedilen"],
                "atlanan": a["atlanan"],
                "modele_katilan": katilan,
                "hata": hata,
                "iptal": iptal,
            }
        try:
            self.depo.meta_guncelle(pid, son_tarama=sonuc)
        except KeyError:
            pass
        with self._kilit:
            self._aktif.update(
                calisiyor=False,
                durum="tamamlandi" if basarili else ("iptal" if iptal else "hata"),
                hata=hata,
                bitis=time.time(),
                sonuc=sonuc,
            )
            self._surec = None

    @staticmethod
    def _hata_aciklamasi(ham: str) -> str:
        kucuk = ham.lower()
        if "error 6" in kucuk:
            return (
                "Fotoğraflar birbirine hizalanamadı (tarama motoru hata kodu 6). Bu genellikle altlık çok düz ve "
                "desensiz olduğunda, parça çekim sırasında elle çevrildiğinde veya fotoğraflar arasındaki açı farkı "
                "çok büyük olduğunda görülür. Desenli (ör. kareli) bir altlık üzerinde, parçaya dokunmadan ve daha "
                f"sık aralıklarla yeniden çekmeyi deneyin. Teknik ayrıntı: {ham}"
            )
        if "issupported" in kucuk or "kullanılamıyor" in kucuk:
            return (
                "Bu ortamda Object Capture kullanılamıyor. Sunucuyu Mac'inizin Terminal uygulamasından "
                f"./baslat.sh ile başlattığınızdan emin olun. Teknik ayrıntı: {ham}"
            )
        return ham
