/**
 * 2. Tarama adımı: taramayı arayüzden başlatma, canlı ilerleme, iptal ve son tarama özeti.
 */
import { istek, kacis, tarihMetni, sureMetni, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);
const DETAY_ADLARI = { reduced: "Düşük", medium: "Orta", full: "Yüksek" };

export class TaramaAdimi {
  constructor(uygulama) {
    this.uyg = uygulama;
    this.el = {
      bolum: $("adim-tarama"),
      bildirim: $("tarama-bildirim"),
      fotoSayisi: $("tarama-foto-sayisi"),
      secimDetay: $("secim-detay"),
      secimHassas: $("secim-hassas"),
      uyariFoto: $("tarama-uyari-foto"),
      uyariMevcut: $("tarama-uyari-mevcut"),
      btnBaslat: $("btn-tarama-baslat"),
      btnIptal: $("btn-tarama-iptal"),
      ilerlemeKarti: $("tarama-ilerleme-karti"),
      asama: $("tarama-asama"),
      yuzde: $("tarama-yuzde"),
      cubuk: $("tarama-cubuk"),
      gecen: $("tarama-gecen"),
      kalan: $("tarama-kalan"),
      red: $("tarama-red"),
      gunluk: $("tarama-gunluk"),
      sonucKarti: $("tarama-sonuc-karti"),
      sonucRozet: $("tarama-sonuc-rozet"),
      sonucIcerik: $("tarama-sonuc-icerik"),
      btnOlcegeGec: $("btn-olcege-gec"),
    };
    this.zamanlayici = null;
    this.izleniyor = false;
    this.yoklamaSayaci = 0;

    this.el.btnBaslat.addEventListener("click", () => this.baslat());
    this.el.btnIptal.addEventListener("click", () => this.iptal());
    this.el.btnOlcegeGec.addEventListener("click", () => {
      if (this.uyg.proje) location.hash = `#/proje/${this.uyg.proje.id}/olcek`;
    });
  }

  async goster() {
    this.el.bolum.hidden = false;
    bildirimYaz(this.el.bildirim, "");
    await this.durumuYukle();
  }

  gizle() {
    this.el.bolum.hidden = true;
    clearTimeout(this.zamanlayici);
  }

  async durumuYukle() {
    clearTimeout(this.zamanlayici);
    const id = this.uyg.proje?.id;
    if (!id) return;
    let d;
    try {
      d = await istek(`/api/projeler/${id}/tarama/durum`);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
      return;
    }
    if (this.el.bolum.hidden || this.uyg.proje?.id !== id) return;

    if (d.calisiyor) {
      this.izleniyor = true;
      // Sol paneldeki durum yüzdesi de ara ara güncellensin
      if (++this.yoklamaSayaci % 5 === 0) this.uyg.projeyiYenile();
    } else if (this.izleniyor) {
      this.izleniyor = false;
      await this.uyg.projeyiYenile();
    }
    this.ciz(d);
    if (d.calisiyor) this.zamanlayici = setTimeout(() => this.durumuYukle(), 1000);
  }

  ciz(d) {
    const p = this.uyg.proje;
    const calisiyor = !!d.calisiyor;
    this.el.fotoSayisi.textContent = p.foto_sayisi;
    this.el.btnBaslat.hidden = calisiyor;
    this.el.btnIptal.hidden = !calisiyor;
    this.el.btnBaslat.disabled = p.foto_sayisi === 0;
    this.el.secimDetay.disabled = calisiyor;
    this.el.secimHassas.disabled = calisiyor;
    this.el.uyariFoto.hidden = p.foto_sayisi > 0;
    this.el.uyariMevcut.hidden = !(p.tarama_var && !calisiyor);

    const gunluk = d.gunluk || [];
    this.el.ilerlemeKarti.hidden = !calisiyor && gunluk.length === 0;
    if (!this.el.ilerlemeKarti.hidden) {
      const yuzde = d.yuzde ?? 0;
      this.el.asama.textContent = calisiyor ? d.asama || "Çalışıyor" : "Tarama günlüğü";
      this.el.yuzde.textContent = `%${yuzde}`;
      this.el.cubuk.style.width = `${yuzde}%`;
      this.el.gecen.textContent = sureMetni(d.gecen_sn);
      this.el.kalan.textContent = calisiyor ? d.kalan || "hesaplanıyor" : "-";
      this.el.red.textContent = `${d.reddedilen ?? 0} / ${d.atlanan ?? 0}`;
      const enAltta =
        this.el.gunluk.scrollTop + this.el.gunluk.clientHeight >= this.el.gunluk.scrollHeight - 8;
      this.el.gunluk.textContent = gunluk.join("\n");
      if (enAltta) this.el.gunluk.scrollTop = this.el.gunluk.scrollHeight;
    }

    const s = d.sonuc;
    this.el.sonucKarti.hidden = calisiyor || !s;
    if (!calisiyor && s) {
      this.el.sonucRozet.className = `rozet ${s.basarili ? "rozet-olculdu" : "rozet-tahmin"}`;
      this.el.sonucRozet.textContent = s.basarili ? "Başarılı" : s.iptal ? "İptal edildi" : "Başarısız";
      const satirlar = [
        ["Tarih", tarihMetni(s.tarih)],
        ["Süre", sureMetni(s.sure_sn)],
        ["Model ayrıntısı", DETAY_ADLARI[s.detay] || s.detay || "-"],
      ];
      if (s.foto_sayisi != null) satirlar.push(["Fotoğraf", String(s.foto_sayisi)]);
      if (s.modele_katilan) satirlar.push(["Modele katılan", s.modele_katilan]);
      if (s.reddedilen != null) satirlar.push(["Reddedilen / atlanan", `${s.reddedilen} / ${s.atlanan ?? 0}`]);
      if (s.not) satirlar.push(["Not", s.not]);
      this.el.sonucIcerik.innerHTML =
        satirlar
          .map(([k, v]) => `<div class="bilgi-satiri"><span>${kacis(k)}</span><span class="deger-kod">${kacis(v)}</span></div>`)
          .join("") + (s.hata ? `<div class="bildirim-kutusu bildirim-hata">${kacis(s.hata)}</div>` : "");
    }
    this.el.btnOlcegeGec.hidden = calisiyor || !p.tarama_var;
  }

  async baslat() {
    const p = this.uyg.proje;
    if (!p) return;
    if (
      p.tarama_var &&
      !confirm("Yeni tarama başarılı olursa mevcut 3D tarama ve ona bağlı ölçek/cetvel ölçümleri yenisiyle değiştirilecek. Devam edilsin mi?")
    )
      return;
    this.el.btnBaslat.disabled = true;
    bildirimYaz(this.el.bildirim, "");
    try {
      const d = await istek(`/api/projeler/${p.id}/tarama`, {
        json: { detay: this.el.secimDetay.value, hassas: this.el.secimHassas.checked, sirali: true },
      });
      this.izleniyor = true;
      await this.uyg.projeyiYenile();
      this.ciz(d);
      this.zamanlayici = setTimeout(() => this.durumuYukle(), 1000);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
      this.el.btnBaslat.disabled = false;
    }
  }

  async iptal() {
    const p = this.uyg.proje;
    if (!p || !confirm("Çalışan tarama iptal edilsin mi?")) return;
    try {
      await istek(`/api/projeler/${p.id}/tarama/iptal`, { method: "POST" });
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
    await this.durumuYukle();
  }
}
