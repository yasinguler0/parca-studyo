/**
 * 5. Baskıya Hazırlama, Tolerans, Deneme Parçası, Baskı Günlüğü, Sürümler ve Dışa Aktar (disa-aktar-adimi.js)
 * - 4. Adımdaki nominal (gerçek kumpas) ölçülerini bozmadan Qidi Q2 / ASA çekme ve delik/pim
 *   geçme toleranslarını dışa aktarma katmanında uygular.
 * - Seçili bölge "Deneme Parçası" kesim kutusunu 3D sahnede turuncu yarı saydam kutu olarak canlı gösterir.
 * - Baskı günlüğü (fotoğraflı uyum notları), adlandırılmış sürüm geçmişi ve STL / STEP / ZIP indirme sunar.
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";
import { istek, kacis, tarihMetni, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);

export class DisaAktarAdimi {
  constructor(uygulama) {
    this.uyg = uygulama;
    this.el = {
      bolum: $("adim-disa-aktar"),
      bildirim: $("disa-bildirim"),
      olcuUyari: $("disa-olcu-uyari"),
      bosDurum: $("disa-bos-durum"),
      anaIcerik: $("disa-ana-icerik"),
      sagPanel: $("disa-sag-panel"),
      btnOlcumeDon: $("btn-disa-olcume-don"),

      // 3D Sahne
      canvasKapsayici: $("disa-canvas"),
      aktifModelEtiketi: $("disa-aktif-etiket"),
      btnTel: $("btn-disa-tel"),
      btnKutuGoster: $("btn-disa-kutu-goster"),
      kameraDugmeleri: document.querySelectorAll("[data-disa-kamera]"),

      // İndirme kartı
      boyutBilgi: $("disa-boyut-bilgi"),
      btnIndirBaskiStl: $("btn-indir-baski-stl"),
      btnIndirBaskiStep: $("btn-indir-baski-step"),
      denemeIndirSatiri: $("disa-deneme-indir-satiri"),
      btnIndirDenemeStl: $("btn-indir-deneme-stl"),
      btnIndirDenemeStep: $("btn-indir-deneme-step"),
      btnIndirHamStl: $("btn-indir-ham-stl"),
      btnIndirPython: $("btn-indir-python"),
      btnIndirZip: $("btn-indir-zip"),

      // Tolerans kartı
      secimProfil: $("secim-tolerans-profil"),
      girdiMalzeme: $("girdi-tolerans-malzeme"),
      girdiCekmeXy: $("girdi-cekme-xy"),
      girdiCekmeZ: $("girdi-cekme-z"),
      girdiDelikPayi: $("girdi-delik-payi"),
      girdiPimPayi: $("girdi-pim-payi"),
      btnToleransUygula: $("btn-tolerans-uygula"),
      farkListesi: $("tolerans-fark-listesi"),

      // Deneme parçası kesimi
      kesimHizliDugmeler: document.querySelectorAll("[data-kesim-bolge]"),
      girdiMinX: $("kesim-min-x"),
      girdiMaxX: $("kesim-max-x"),
      girdiMinY: $("kesim-min-y"),
      girdiMaxY: $("kesim-max-y"),
      girdiMinZ: $("kesim-min-z"),
      girdiMaxZ: $("kesim-max-z"),
      btnDenemeKes: $("btn-deneme-kes"),
      btnTamParcayaDon: $("btn-tam-parcaya-don"),

      // Baskı günlüğü
      formGunluk: $("form-baski-gunlugu"),
      girdiGunlukMalzeme: $("gunluk-malzeme"),
      secimGunlukSonuc: $("gunluk-sonuc"),
      girdiGunlukAyar: $("gunluk-ayarlar"),
      girdiGunlukNot: $("gunluk-notlar"),
      girdiGunlukFoto: $("gunluk-foto"),
      gunlukListesi: $("baski-gunluk-listesi"),

      // Sürüm geçmişi
      girdiSurumEtiket: $("girdi-surum-etiket"),
      girdiSurumNot: $("girdi-surum-not"),
      btnSurumKaydet: $("btn-surum-kaydet"),
      surumListesi: $("surum-gecmisi-listesi"),
    };

    this.acik = false;
    this.projeId = null;
    this.veri = null;
    this.profiller = [];
    this.tamSinirlar = null;
    this.telModu = false;
    this.kutuGorunur = false;
    this.sahneKuruldu = false;
    this.animId = null;
    this.mesh = null;
    this.kesimKutuGrubu = null;
    this.merkez = new THREE.Vector3();
    this.yaricap = 30;

    this._olaylariBagla();
  }

  _olaylariBagla() {
    this.el.btnOlcumeDon.addEventListener("click", () => {
      if (this.projeId) location.hash = `#/proje/${this.projeId}/olcum`;
    });

    this.el.btnTel.addEventListener("click", () => {
      this.telModu = !this.telModu;
      this.el.btnTel.classList.toggle("secili", this.telModu);
      if (this.mesh?.material) this.mesh.material.wireframe = this.telModu;
    });

    this.el.btnKutuGoster.addEventListener("click", () => {
      this.kutuGorunur = !this.kutuGorunur;
      this.el.btnKutuGoster.classList.toggle("secili", this.kutuGorunur);
      this._kesimKutusunuGuncelle();
    });

    this.el.kameraDugmeleri.forEach((b) => {
      b.addEventListener("click", () => this._kameraAyarla(b.dataset.disaKamera));
    });

    this.el.secimProfil.addEventListener("change", () => {
      const p = this.profiller.find((x) => x.id === this.el.secimProfil.value);
      if (!p) return;
      this.el.girdiMalzeme.value = p.ad.replace(" (Varsayılan)", "");
      this.el.girdiCekmeXy.value = p.cekme_xy_yuzde;
      this.el.girdiCekmeZ.value = p.cekme_z_yuzde;
      this.el.girdiDelikPayi.value = p.delik_payi_mm;
      this.el.girdiPimPayi.value = p.pim_payi_mm;
    });

    this.el.btnToleransUygula.addEventListener("click", () => this.toleransUygula());

    [
      this.el.girdiMinX,
      this.el.girdiMaxX,
      this.el.girdiMinY,
      this.el.girdiMaxY,
      this.el.girdiMinZ,
      this.el.girdiMaxZ,
    ].forEach((inp) => {
      inp.addEventListener("input", () => {
        this.kutuGorunur = true;
        this.el.btnKutuGoster.classList.add("secili");
        this._kesimKutusunuGuncelle();
      });
    });

    this.el.kesimHizliDugmeler.forEach((b) => {
      b.addEventListener("click", () => this._hizliBolgeSec(b.dataset.kesimBolge));
    });

    this.el.btnDenemeKes.addEventListener("click", () => this.denemeParcasiKes());
    this.el.btnTamParcayaDon.addEventListener("click", () => this.tamParcayaDon());

    this.el.formGunluk.addEventListener("submit", (e) => {
      e.preventDefault();
      this.gunlukEkle();
    });

    this.el.gunlukListesi.addEventListener("click", (e) => {
      const sil = e.target.closest("[data-gunluk-sil]");
      if (sil) this.gunlukSil(sil.dataset.gunlukSil);
    });

    this.el.btnSurumKaydet.addEventListener("click", () => this.surumKaydet());
    this.el.surumListesi.addEventListener("click", (e) => {
      const yukle = e.target.closest("[data-surum-yukle]");
      if (yukle) this.surumYukle(yukle.dataset.surumYukle);
      const sil = e.target.closest("[data-surum-sil]");
      if (sil) this.surumSil(sil.dataset.surumSil);
    });
  }

  _sahneyiKur() {
    if (this.sahneKuruldu) return;
    this.sahneKuruldu = true;
    this.sahne = new THREE.Scene();
    const arka =
      getComputedStyle(document.documentElement).getPropertyValue("--renk-sahne-arkaplan").trim() ||
      "#14171c";
    this.sahne.background = new THREE.Color(arka);
    this.kamera = new THREE.PerspectiveCamera(40, 1, 0.01, 5000);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.el.canvasKapsayici.appendChild(this.renderer.domElement);

    this.kontroller = new OrbitControls(this.kamera, this.renderer.domElement);
    this.kontroller.enableDamping = true;
    this.kontroller.dampingFactor = 0.08;

    this.sahne.add(new THREE.AmbientLight(0xffffff, 0.85));
    const l1 = new THREE.DirectionalLight(0xffffff, 1.15);
    l1.position.set(1.2, 2.0, 1.5);
    this.sahne.add(l1);
    const l2 = new THREE.DirectionalLight(0xfed7aa, 0.5);
    l2.position.set(-1.5, 1.0, -1.2);
    this.sahne.add(l2);

    this.izgara = null;
    new ResizeObserver(() => this._boyutla()).observe(this.el.canvasKapsayici);
  }

  _boyutla() {
    if (!this.sahneKuruldu) return;
    const w = this.el.canvasKapsayici.clientWidth;
    const h = this.el.canvasKapsayici.clientHeight;
    if (!w || !h) return;
    this.kamera.aspect = w / h;
    this.kamera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _dongu() {
    if (this.animId) return;
    const kare = () => {
      if (!this.acik) return;
      this.animId = requestAnimationFrame(kare);
      this.kontroller.update();
      this.renderer.render(this.sahne, this.kamera);
    };
    this.animId = requestAnimationFrame(kare);
  }

  _kameraAyarla(kip) {
    const m = this.merkez;
    const r = this.yaricap;
    this.kontroller.target.copy(m);
    if (kip === "ust") this.kamera.position.set(m.x, m.y + r * 2.6, m.z + 0.001);
    else if (kip === "on") this.kamera.position.set(m.x, m.y + r * 0.2, m.z + r * 2.6);
    else if (kip === "yan") this.kamera.position.set(m.x + r * 2.6, m.y + r * 0.2, m.z);
    else this.kamera.position.set(m.x + r * 1.7, m.y + r * 1.5, m.z + r * 1.7);
    this.kontroller.update();
  }

  async goster(proje) {
    this._sahneyiKur();
    this.acik = true;
    this.projeId = proje.id;
    this.el.bolum.hidden = false;
    bildirimYaz(this.el.bildirim, "");
    this._boyutla();
    this._dongu();

    try {
      const veri = await istek(`/api/projeler/${proje.id}/disa-aktar`);
      if (!this.acik || this.projeId !== proje.id) return;
      await this._ciz(veri, true);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  gizle() {
    this.acik = false;
    this.el.bolum.hidden = true;
    if (this.animId) {
      cancelAnimationFrame(this.animId);
      this.animId = null;
    }
  }

  async _stlSahneyeYukle(stlUrl, denemeMi) {
    if (this.mesh) {
      this.sahne.remove(this.mesh);
      this.mesh = null;
    }
    if (this.izgara) {
      this.sahne.remove(this.izgara);
      this.izgara = null;
    }
    if (!stlUrl) return;
    const yukleyici = new STLLoader();
    const geo = await yukleyici.loadAsync(stlUrl);
    geo.computeVertexNormals();
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshStandardMaterial({
      color: denemeMi ? 0xfdba74 : 0xe2e8f0,
      roughness: 0.38,
      metalness: 0.16,
      wireframe: this.telModu,
    });
    this.mesh = new THREE.Mesh(geo, mat);
    this.sahne.add(this.mesh);

    const kutu = new THREE.Box3().setFromObject(this.mesh);
    const boyut = new THREE.Vector3();
    kutu.getCenter(this.merkez);
    kutu.getSize(boyut);
    this.yaricap = Math.max(boyut.x, boyut.y, boyut.z, 5) * 0.55;

    this.izgara = new THREE.GridHelper(this.yaricap * 3.6, 18, 0x3b4252, 0x232832);
    this.izgara.position.set(this.merkez.x, kutu.min.y - 0.15, this.merkez.z);
    this.sahne.add(this.izgara);

    this._kameraAyarla("izometrik");
  }

  _kesimKutusunuGuncelle() {
    if (!this.sahneKuruldu) return;
    if (this.kesimKutuGrubu) {
      this.sahne.remove(this.kesimKutuGrubu);
      this.kesimKutuGrubu = null;
    }
    if (!this.kutuGorunur || !this.tamSinirlar) return;

    const x1 = parseFloat(this.el.girdiMinX.value);
    const x2 = parseFloat(this.el.girdiMaxX.value);
    const y1 = parseFloat(this.el.girdiMinY.value);
    const y2 = parseFloat(this.el.girdiMaxY.value);
    const z1 = parseFloat(this.el.girdiMinZ.value);
    const z2 = parseFloat(this.el.girdiMaxZ.value);
    if (![x1, x2, y1, y2, z1, z2].every(Number.isFinite)) return;

    const dx = Math.max(0.5, Math.abs(x2 - x1));
    const dy = Math.max(0.5, Math.abs(y2 - y1));
    const dz = Math.max(0.5, Math.abs(z2 - z1));

    // build123d (x, y, z) -> rotateX(-PI/2) sonrası Three.js (x, z, -y)
    const geo = new THREE.BoxGeometry(dx, dz, dy);
    const dolgu = new THREE.Mesh(
      geo,
      new THREE.MeshBasicMaterial({
        color: 0xf97316,
        transparent: true,
        opacity: 0.16,
        depthWrite: false,
      })
    );
    const kenar = new THREE.LineSegments(
      new THREE.EdgesGeometry(geo),
      new THREE.LineBasicMaterial({ color: 0xf97316 })
    );
    const grup = new THREE.Group();
    grup.add(dolgu);
    grup.add(kenar);
    grup.position.set(0.5 * (x1 + x2), 0.5 * (z1 + z2), -0.5 * (y1 + y2));
    this.sahne.add(grup);
    this.kesimKutuGrubu = grup;
  }

  _hizliBolgeSec(kip) {
    const s = this.tamSinirlar;
    if (!s) return;
    const boyX = s.max_x - s.min_x;
    let x1 = s.min_x;
    let x2 = s.max_x;
    if (kip === "sol") {
      x1 = s.min_x;
      x2 = +(s.min_x + boyX * 0.36).toFixed(2);
    } else if (kip === "orta") {
      x1 = +(s.min_x + boyX * 0.32).toFixed(2);
      x2 = +(s.min_x + boyX * 0.68).toFixed(2);
    } else if (kip === "sag") {
      x1 = +(s.min_x + boyX * 0.64).toFixed(2);
      x2 = s.max_x;
    }
    this.el.girdiMinX.value = x1;
    this.el.girdiMaxX.value = x2;
    this.el.girdiMinY.value = s.min_y;
    this.el.girdiMaxY.value = s.max_y;
    this.el.girdiMinZ.value = s.min_z;
    this.el.girdiMaxZ.value = s.max_z;
    this.kutuGorunur = true;
    this.el.btnKutuGoster.classList.add("secili");
    this._kesimKutusunuGuncelle();
  }

  async _ciz(veri, kutuSinirlariniSifirla = false) {
    this.veri = veri;
    this.profiller = veri.profiller || [];

    if (!veri.hazir) {
      this.el.bosDurum.hidden = false;
      this.el.anaIcerik.hidden = true;
      this.el.sagPanel.hidden = true;
      return;
    }
    this.el.bosDurum.hidden = true;
    this.el.anaIcerik.hidden = false;
    this.el.sagPanel.hidden = false;

    // Ölçü durumu özeti (kırmızı tahmin kaldıysa dürüstçe uyar)
    const oz = veri.olcu_ozeti;
    if (oz) {
      if (oz.tahmin > 0) {
        bildirimYaz(
          this.el.olcuUyari,
          `Ölçü durumu: ${oz.olculdu}/${oz.toplam} kesin ölçüldü, ${oz.tahmin} ölçü hâlâ kırmızı (tahmin). Tam baskıdan önce aşağıdaki “Seçili Bölge Deneme Parçası” ile hızlı uyum testi basmanız önerilir.`,
          "uyari"
        );
      } else {
        bildirimYaz(
          this.el.olcuUyari,
          `Tüm tahmin ölçüleri tamamlandı (${oz.olculdu} kesin ölçüldü${oz.deneme ? `, ${oz.deneme} baskıyla denenecek` : ""}). Baskıya hazır dosyaları indirebilirsiniz.`,
          "basari"
        );
      }
    }

    // Aktif 3D model (deneme parçası kesilmişse onu, yoksa tam baskı modelini göster)
    const deneme = veri.deneme_sonuc;
    const baski = veri.baski_sonuc;
    this.tamSinirlar = baski?.tam_sinirlar || null;

    if (deneme) {
      this.el.aktifModelEtiketi.textContent = `Önizleme: Deneme Parçası (${deneme.boyut_mm.join(" × ")} mm)`;
      await this._stlSahneyeYukle(deneme.stl_url, true);
    } else {
      this.el.aktifModelEtiketi.textContent = `Önizleme: Baskıya Hazır Tam Parça (${baski.boyut_mm.join(" × ")} mm)`;
      await this._stlSahneyeYukle(baski.stl_url, false);
    }

    // İndirme bağlantıları
    const taban = `/api/projeler/${this.projeId}/disa-aktar`;
    this.el.btnIndirBaskiStl.href = `${taban}/indir/baski-stl`;
    this.el.btnIndirBaskiStep.href = `${taban}/indir/baski-step`;
    this.el.btnIndirHamStl.href = `${taban}/indir/ham-stl`;
    this.el.btnIndirPython.href = `${taban}/indir/python`;
    this.el.btnIndirZip.href = `${taban}/zip`;

    this.el.denemeIndirSatiri.hidden = !deneme;
    if (deneme) {
      this.el.btnIndirDenemeStl.href = `${taban}/indir/deneme-stl`;
      this.el.btnIndirDenemeStep.href = `${taban}/indir/deneme-step`;
    }

    const aktifSonuc = deneme || baski;
    this.el.boyutBilgi.textContent = aktifSonuc
      ? `${deneme ? "Deneme kutusu" : "Baskı kutusu"}: ${aktifSonuc.boyut_mm[0]} × ${aktifSonuc.boyut_mm[1]} × ${aktifSonuc.boyut_mm[2]} mm • Hacim: ${aktifSonuc.hacim_mm3} mm³`
      : "";

    // Tolerans formu
    const tol = veri.tolerans;
    this.el.secimProfil.innerHTML = this.profiller
      .map((p) => `<option value="${kacis(p.id)}" ${p.id === tol.profil ? "selected" : ""}>${kacis(p.ad)}</option>`)
      .join("");
    this.el.girdiMalzeme.value = tol.yazici_malzeme || "Qidi Q2 — ASA";
    this.el.girdiCekmeXy.value = tol.cekme_xy_yuzde;
    this.el.girdiCekmeZ.value = tol.cekme_z_yuzde;
    this.el.girdiDelikPayi.value = tol.delik_payi_mm;
    this.el.girdiPimPayi.value = tol.pim_payi_mm;
    if (!this.el.girdiGunlukMalzeme.value) {
      this.el.girdiGunlukMalzeme.value = tol.yazici_malzeme || "Qidi Q2 — ASA";
    }

    const farklar = baski?.uygulanan_farklar || [];
    this.el.farkListesi.innerHTML = farklar.length
      ? farklar
          .map(
            (f) => `
          <li class="belirsizlik-oge">
            <div class="belirsizlik-ust">
              <span>${kacis(f.ad)}</span>
              <span class="deger-kod">${f.nominal_mm} → ${f.baski_mm} mm</span>
            </div>
            <div class="yardimci-yazi">${kacis(f.neden)} (4. adımdaki gerçek ölçü bozulmadı)</div>
          </li>`
          )
          .join("")
      : `<li class="cetvel-bos">Bu ayarlarda çap telafisi uygulanan delik/pim parametresi yok (yalnızca genel çekme ölçeği aktif).</li>`;

    // Kesim kutusu sınırları
    if (this.tamSinirlar && (kutuSinirlariniSifirla || deneme?.kesim)) {
      const k = deneme?.kesim || this.tamSinirlar;
      this.el.girdiMinX.value = k.min_x;
      this.el.girdiMaxX.value = k.max_x;
      this.el.girdiMinY.value = k.min_y;
      this.el.girdiMaxY.value = k.max_y;
      this.el.girdiMinZ.value = k.min_z;
      this.el.girdiMaxZ.value = k.max_z;
    }
    this.el.btnTamParcayaDon.hidden = !deneme;
    this._kesimKutusunuGuncelle();

    // Baskı günlüğü
    const gunluk = veri.baski_gunlugu || [];
    const rozetSinif = {
      tam_oturdu: "rozet-olculdu",
      siki: "rozet-deneme",
      gevsek: "rozet-deneme",
      olmadi: "rozet-tahmin",
    };
    this.el.gunlukListesi.innerHTML = gunluk.length
      ? gunluk
          .map(
            (g) => `
          <li class="param-oge">
            <div class="belirsizlik-ust">
              <span>${kacis(g.malzeme)}</span>
              <span class="rozet ${rozetSinif[g.sonuc] || "rozet-notr"}">${kacis(g.sonuc_metni)}</span>
            </div>
            <div class="yardimci-yazi">${tarihMetni(g.tarih)} • ${kacis(g.tolerans_ozeti || "")}</div>
            ${g.ayarlar ? `<div class="yardimci-yazi">Ayar: ${kacis(g.ayarlar)}</div>` : ""}
            ${g.notlar ? `<div style="font-size:12.5px">${kacis(g.notlar)}</div>` : ""}
            ${g.foto_url ? `<img src="${g.foto_url}" class="gunluk-foto-onizleme" alt="Baskı fotoğrafı" loading="lazy" />` : ""}
            <div class="varsayim-dugmeler">
              <button type="button" class="dugme dugme-kucuk dugme-tehlike" data-gunluk-sil="${kacis(g.id)}">Kaydı Sil</button>
            </div>
          </li>`
          )
          .join("")
      : `<li class="cetvel-bos">Henüz deneme baskısı kaydı yok. İlk baskıdan sonra uyum sonucunu buraya not edin.</li>`;

    // Sürüm geçmişi
    const surumler = veri.surumler || [];
    this.el.surumListesi.innerHTML = surumler.length
      ? surumler
          .map(
            (s) => `
          <li class="param-oge">
            <div class="belirsizlik-ust">
              <span>${kacis(s.etiket)}</span>
              <span class="deger-kod">${s.olculen_sayisi}/${s.toplam_parametre} ölçü</span>
            </div>
            <div class="yardimci-yazi">${tarihMetni(s.tarih)} • ${s.katman_sayisi} katman</div>
            ${s.notlar ? `<div class="yardimci-yazi">${kacis(s.notlar)}</div>` : ""}
            <div class="varsayim-dugmeler">
              <button type="button" class="dugme dugme-kucuk" data-surum-yukle="${kacis(s.id)}">Bu Sürüme Dön</button>
              <button type="button" class="dugme dugme-kucuk dugme-tehlike" data-surum-sil="${kacis(s.id)}">Sil</button>
            </div>
          </li>`
          )
          .join("")
      : `<li class="cetvel-bos">Kaydedilmiş adlandırılmış sürüm yok.</li>`;
  }

  async toleransUygula() {
    this.el.btnToleransUygula.disabled = true;
    bildirimYaz(this.el.bildirim, "Tolerans ve çekme payı uygulanarak baskı modeli üretiliyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/disa-aktar/tolerans`, {
        json: {
          profil: this.el.secimProfil.value,
          yazici_malzeme: this.el.girdiMalzeme.value.trim() || "Qidi Q2 — ASA",
          cekme_xy_yuzde: parseFloat(this.el.girdiCekmeXy.value) || 0,
          cekme_z_yuzde: parseFloat(this.el.girdiCekmeZ.value) || 0,
          delik_payi_mm: parseFloat(this.el.girdiDelikPayi.value) || 0,
          pim_payi_mm: parseFloat(this.el.girdiPimPayi.value) || 0,
        },
      });
      await this._ciz(veri, !veri.deneme_sonuc);
      bildirimYaz(this.el.bildirim, "Baskıya hazır STL ve STEP dosyaları yeni toleranslarla güncellendi.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnToleransUygula.disabled = false;
    }
  }

  async denemeParcasiKes() {
    this.el.btnDenemeKes.disabled = true;
    bildirimYaz(this.el.bildirim, "Seçili bölge kesilerek deneme parçası üretiliyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/disa-aktar/deneme-kes`, {
        json: {
          min_x: parseFloat(this.el.girdiMinX.value),
          max_x: parseFloat(this.el.girdiMaxX.value),
          min_y: parseFloat(this.el.girdiMinY.value),
          max_y: parseFloat(this.el.girdiMaxY.value),
          min_z: parseFloat(this.el.girdiMinZ.value),
          max_z: parseFloat(this.el.girdiMaxZ.value),
        },
      });
      this.kutuGorunur = false;
      this.el.btnKutuGoster.classList.remove("secili");
      await this._ciz(veri, false);
      bildirimYaz(this.el.bildirim, "Deneme parçası kesildi! Üstteki indirme kartından hemen STL olarak indirebilirsiniz.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnDenemeKes.disabled = false;
    }
  }

  async tamParcayaDon() {
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/disa-aktar/deneme-kes`, { method: "DELETE" });
      this.kutuGorunur = false;
      this.el.btnKutuGoster.classList.remove("secili");
      await this._ciz(veri, true);
      bildirimYaz(this.el.bildirim, "Tam parça görünümüne dönüldü.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async gunlukEkle() {
    const fd = new FormData();
    fd.append("malzeme", this.el.girdiGunlukMalzeme.value.trim() || "Qidi Q2 — ASA");
    fd.append("sonuc", this.el.secimGunlukSonuc.value);
    fd.append("ayarlar", this.el.girdiGunlukAyar.value.trim());
    fd.append("notlar", this.el.girdiGunlukNot.value.trim());
    const dosya = this.el.girdiGunlukFoto.files?.[0];
    if (dosya) fd.append("foto", dosya);

    try {
      const veri = await istek(`/api/projeler/${this.projeId}/baski-gunlugu`, {
        method: "POST",
        body: fd,
      });
      this.el.girdiGunlukAyar.value = "";
      this.el.girdiGunlukNot.value = "";
      this.el.girdiGunlukFoto.value = "";
      await this._ciz(veri, false);
      bildirimYaz(this.el.bildirim, "Deneme baskısı kaydı günlüğe eklendi (AI sonraki revizyonlarda bu notu da görür).", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async gunlukSil(id) {
    if (!confirm("Bu baskı günlüğü kaydı silinsin mi?")) return;
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/baski-gunlugu/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      await this._ciz(veri, false);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async surumKaydet() {
    const etiket = this.el.girdiSurumEtiket.value.trim();
    if (!etiket) {
      bildirimYaz(this.el.bildirim, "Lütfen sürüm için kısa bir ad yazın (örn: v1 — Rulman testi öncesi).", "hata");
      return;
    }
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/surumler`, {
        json: { etiket, notlar: this.el.girdiSurumNot.value.trim() },
      });
      this.el.girdiSurumEtiket.value = "";
      this.el.girdiSurumNot.value = "";
      await this._ciz(veri, false);
      bildirimYaz(this.el.bildirim, `"${etiket}" sürümü kaydedildi.`, "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async surumYukle(id) {
    if (!confirm("Seçilen sürüme dönülsün mü? (Şu anki durumunuz otomatik geri alma geçmişine yedeklenir.)")) return;
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/surumler/${encodeURIComponent(id)}/yukle`, {
        method: "POST",
      });
      await this._ciz(veri, true);
      bildirimYaz(this.el.bildirim, "Seçilen sürüm geri yüklendi ve 3D modeller güncellendi.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async surumSil(id) {
    if (!confirm("Bu kayıtlı sürüm silinsin mi?")) return;
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/surumler/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      await this._ciz(veri, false);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }
}
