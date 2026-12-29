/**
 * 3. Ölçek ve 3B Kumpas Kalibrasyonu Adımı (olcek-adimi.js)
 * - Gerçek dokulu 3B tarama ağını (veya kumpasla kalibre edilmiş `kalibre_*.obj` ağını) stüdyo
 *   aydınlatması ve ACES ton eşlemesiyle gerçek renkleriyle gösterir.
 * - Sahne içinde hem A ↔ B referans ölçeğini hem de AI/kullanıcı kumpas ölçülerini GERÇEK 3B
 *   PARALEL KUMPAS ÇENELERİ, dik izdüşüm (tanık) çizgileri ve milimetre etiketiyle parçanın tam
 *   ölçülecek yüzeyine oturtur.
 * - Tüm ilk tur kumpas ölçüleri tamamlandığında kalan tahmini bölgeleri otomatik denetler.
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";
import { istek, kacis, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);

export class OlcekAdimi {
  constructor(uygulama) {
    this.uyg = uygulama;
    this.el = {
      bolum: $("adim-olcek"),
      kapsayici: $("canvas-kapsayici"),
      etiketKatmani: $("etiket-katmani"),
      yukleme: $("yukleme-katmani"),
      ustRozet: $("ust-olcek-rozeti"),
      ustMetin: $("ust-olcek-metni"),
      aiRozet: $("ai-durum-rozet-olcek"),
      btnBaskiyaGecUst: $("btn-baskiya-gec-ust"),
      istatistik: $("sahne-istatistik"),
      ipucu: $("sahne-ipucu"),
      bildirim: $("olcek-bildirim"),
      aiAnahtarUyari: $("ai-anahtar-uyari-olcek"),

      // 1. Ana Referans Ölçeği (A <-> B)
      abRozet: $("ab-durum-rozeti"),
      btnAbDaralt: $("btn-ab-daralt"),
      abOzetSatiri: $("ab-ozet-satiri"),
      abOzetMetni: $("ab-ozet-metni"),
      btnAbOdakla: $("btn-ab-odakla"),
      abDetayGovde: $("ab-detay-govde"),
      abKumpasKutusu: $("ab-kumpas-kutusu"),
      btnOtoAb: $("btn-oto-ab"),
      btnHedefA: $("btn-hedef-a"),
      btnHedefB: $("btn-hedef-b"),
      degerA: $("deger-nokta-a"),
      degerB: $("deger-nokta-b"),
      degerHam: $("deger-ham-mesafe"),
      girdiMm: $("girdi-gercek-mm"),
      girdiAciklama: $("girdi-aciklama"),
      btnKaydet: $("btn-olcek-kaydet"),
      btnOnOlcekOnayla: $("btn-on-olcek-onayla"),
      btnSifirla: $("btn-olcek-sifirla"),
      girdiKare: $("girdi-kare-mm"),
      btnKareli: $("btn-kareli-hesapla"),

      // 2. Bölgesel 3B Kumpas Kalibrasyonu
      olcuIlerlemeRozet: $("olcu-ilerleme-rozet"),
      kumpasKilitKutusu: $("kumpas-kilit-kutusu"),
      kumpasAktifGovde: $("kumpas-aktif-govde"),
      girdiAiNot: $("girdi-ai-not"),
      btnKumpasPlanla: $("btn-kumpas-planla"),
      olcumPlaniKutusu: $("olcum-plani-kutusu"),
      denetimRaporKutusu: $("denetim-rapor-kutusu"),
      siradakiIcerik: $("siradaki-olcu-icerik"),

      // 3. Kumpas Ölçü Listesi ve Manuel Kumpas Ekleme
      kartTumOlculer: $("kart-tum-olculer"),
      btnManuelAc: $("btn-manuel-kumpas-ac"),
      manuelForm: $("manuel-kumpas-formu"),
      btnManuelIptal: $("btn-manuel-iptal"),
      girdiManuelAd: $("girdi-manuel-ad"),
      secimManuelKip: $("secim-manuel-kip"),
      manuelNoktaDurum: $("manuel-nokta-durum"),
      girdiManuelMm: $("girdi-manuel-mm"),
      btnManuelKaydet: $("btn-manuel-kaydet"),
      kumpasOlcuListesi: $("kumpas-olcu-listesi"),

      // Araçlar, Cetvel ve Ekipmanlar
      btnTumCizgiler: $("btn-tum-olculer-cizgi"),
      btnKagit: $("btn-kagit-gizle"),
      btnIzgara: $("btn-izgara"),
      btnKameraSifirla: $("btn-kamera-sifirla"),
      btnCetvel: $("btn-cetvel"),
      btnCetvelPanel: $("btn-cetvel-panel"),
      btnCetvelTemizle: $("btn-cetvel-temizle"),
      cetvelListesi: $("cetvel-listesi"),
      ekipmanListesi: $("ekipman-listesi"),
    };

    this.durum = {
      projeId: null,
      model: null,
      yukluObjAnahtari: null,
      kagitGizli: true,
      abDaraltildi: false,
      tumCizgilerGorunur: false,
      // Sahnede hangi 3B kumpas gösteriliyor: "AB" veya kumpas_plani içindeki olcu.id
      aktifSahneModu: "AB",
      seciliOlcuId: null,
      // Etkileşimli tıklama hedefi:
      // null | "A" | "B" | "CETVEL_1" | "CETVEL_2" | "OLCU_SEC_1" | "OLCU_SEC_2" | "MANUEL_1" | "MANUEL_2"
      aktifHedef: null,
      noktaA: null,
      noktaB: null,
      temasA: null,
      temasB: null,
      cetvelBaslangic: null,
      cetvelKayitlari: [],
      geciciP1: null,
      geciciP2: null,
      olcekKatsayisi: null,
      olcekDurumu: null,
      gorunumModu: "dokulu",
      modelMerkezi: new THREE.Vector3(),
      yerelMerkez: new THREE.Vector3(),
      yerelYukari: new THREE.Vector3(0, 1, 0),
      modelYaricapi: 0.25,
      yukluMeshler: [],
      ekipmanlar: { tum: [], secili: ["Dijital kumpas", "Cetvel"] },
      planlaniyor: false,
      denetleniyor: false,
      acik: false,
    };

    this.sahneKuruldu = false;
    this.animasyonId = null;
    this.cetvelNesneleri = [];
    this.arkaPlanOlcuEtiketleri = [];
    this.basmaAni = null;
    this.raycaster = new THREE.Raycaster();
    this.fareNDC = new THREE.Vector2();
    this.geciciV = new THREE.Vector3();
    this.ortaGecici = new THREE.Vector3();
    this.aktifEtiketBilgisi = { p1: null, p2: null, orta: null, e1: "", e2: "", eOrta: "", kip: "dis_cene" };

    this._olaylariBagla();
  }

  _sahneyiKur() {
    if (this.sahneKuruldu) return;
    this.sahneKuruldu = true;

    this.sahne = new THREE.Scene();
    const arka =
      getComputedStyle(document.documentElement).getPropertyValue("--renk-sahne-arkaplan").trim() ||
      "#13171d";
    this.sahne.background = new THREE.Color(arka);

    this.kamera = new THREE.PerspectiveCamera(38, 1, 0.001, 200);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.32;
    this.el.kapsayici.appendChild(this.renderer.domElement);

    this.kontroller = new OrbitControls(this.kamera, this.renderer.domElement);
    this.kontroller.enableDamping = true;
    this.kontroller.dampingFactor = 0.08;
    this.kontroller.screenSpacePanning = true;

    // Koyu / siyah dokulu objelerin (ör. mat siyah disk kilidi) detay ve renklerini net gösteren stüdyo ışıkları
    this.sahne.add(new THREE.HemisphereLight(0xf8fafc, 0x475569, 1.45));
    const anaIsik = new THREE.DirectionalLight(0xffffff, 1.35);
    anaIsik.position.set(2.6, 4.2, 3.2);
    this.sahne.add(anaIsik);
    const yanDolgu = new THREE.DirectionalLight(0xe0f2fe, 0.85);
    yanDolgu.position.set(-3.2, 2.4, -2.6);
    this.sahne.add(yanDolgu);
    const altOnDolgu = new THREE.DirectionalLight(0xfef3c7, 0.55);
    altOnDolgu.position.set(0.6, -1.8, 3.0);
    this.sahne.add(altOnDolgu);

    this.matGri = new THREE.MeshStandardMaterial({
      color: 0xcbd5e1,
      roughness: 0.46,
      metalness: 0.12,
      side: THREE.DoubleSide,
    });

    this.sahneKokGrubu = new THREE.Group();
    this.sahne.add(this.sahneKokGrubu);

    this.kumpas3BGrubu = new THREE.Group();
    this.arkaPlanOlcuGrubu = new THREE.Group();
    this.isaretGrubu = new THREE.Group();
    this.cetvelGrubu = new THREE.Group();
    this.sahneKokGrubu.add(this.arkaPlanOlcuGrubu);
    this.sahneKokGrubu.add(this.kumpas3BGrubu);
    this.sahneKokGrubu.add(this.isaretGrubu);
    this.sahneKokGrubu.add(this.cetvelGrubu);

    this.kureGecici1 = this._kureOlustur(0x38bdf8, this.isaretGrubu);
    this.kureCetvel1 = this._kureOlustur(0x38bdf8, this.isaretGrubu);

    this.etiketU1 = this._etiketOlustur("etiket-ab");
    this.etiketU2 = this._etiketOlustur("etiket-ab");
    this.etiketOrta = this._etiketOlustur("etiket-ab etiket-orta");
    this.etiketGecici1 = this._etiketOlustur("etiket-cd");

    this.zeminIzgarasi = null;
    this.yukluKok = null;

    new ResizeObserver(() => this._boyutGuncelle()).observe(this.el.kapsayici);

    this.renderer.domElement.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      this.basmaAni = { x: e.clientX, y: e.clientY, t: performance.now() };
    });
    this.renderer.domElement.addEventListener("pointerup", (e) => this._tiklamaIsle(e));
  }

  _grupTemizle(grup) {
    while (grup.children.length > 0) {
      const c = grup.children.pop();
      if (c.geometry) c.geometry.dispose();
      if (c.material) {
        if (Array.isArray(c.material)) c.material.forEach((m) => m.dispose());
        else c.material.dispose();
      }
    }
  }

  _kureOlustur(renk, grup) {
    const m = new THREE.Mesh(
      new THREE.SphereGeometry(1, 18, 18),
      new THREE.MeshBasicMaterial({ color: renk, depthTest: false, transparent: true, opacity: 0.95 })
    );
    m.renderOrder = 18;
    m.visible = false;
    grup.add(m);
    return m;
  }

  _cizgiOlustur(renk, grup, kesikli = true, opaklik = 0.95) {
    const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]);
    const mat = kesikli
      ? new THREE.LineDashedMaterial({
          color: renk,
          dashSize: 0.015,
          gapSize: 0.01,
          depthTest: false,
          transparent: true,
          opacity: opaklik,
        })
      : new THREE.LineBasicMaterial({
          color: renk,
          depthTest: false,
          transparent: true,
          opacity: opaklik,
        });
    const c = new THREE.Line(geo, mat);
    c.renderOrder = 17;
    c.visible = false;
    grup.add(c);
    return c;
  }

  _etiketOlustur(sinif) {
    const div = document.createElement("div");
    div.className = `sahne-etiketi ${sinif}`;
    div.hidden = true;
    this.el.etiketKatmani.appendChild(div);
    return div;
  }

  _olaylariBagla() {
    this.el.btnAbDaralt.addEventListener("click", () => {
      this.durum.abDaraltildi = !this.durum.abDaraltildi;
      if (!this.durum.abDaraltildi) {
        this.durum.aktifSahneModu = "AB";
      }
      this._arayuzuGuncelle();
    });

    this.el.btnAbOdakla.addEventListener("click", () => {
      this.durum.aktifSahneModu = "AB";
      this._arayuzuGuncelle();
      if (this.durum.noktaA && this.durum.noktaB) {
        this._kumpasaKameraOdakla(this.durum.noktaA, this.durum.noktaB);
      }
    });

    this.el.btnOtoAb.addEventListener("click", () => {
      this.durum.aktifSahneModu = "AB";
      this._otomatikAbUygula();
      if (!this.durum.model?.olcek) {
        this.durum.olcekKatsayisi = null;
        this.durum.olcekDurumu = null;
      }
      this._arayuzuGuncelle();
    });
    this.el.btnHedefA.addEventListener("click", () => {
      this.durum.aktifSahneModu = "AB";
      this._hedefSec(this.durum.aktifHedef === "A" ? null : "A");
    });
    this.el.btnHedefB.addEventListener("click", () => {
      this.durum.aktifSahneModu = "AB";
      this._hedefSec(this.durum.aktifHedef === "B" ? null : "B");
    });

    const cetvelAcKapat = () => {
      const cetveldeMi =
        this.durum.aktifHedef === "CETVEL_1" || this.durum.aktifHedef === "CETVEL_2";
      this.durum.cetvelBaslangic = null;
      this._hedefSec(cetveldeMi ? null : "CETVEL_1");
      this._arayuzuGuncelle();
    };
    this.el.btnCetvel.addEventListener("click", cetvelAcKapat);
    this.el.btnCetvelPanel.addEventListener("click", cetvelAcKapat);
    this.el.btnCetvelTemizle.addEventListener("click", () => this._cetvelTumunuSil());
    this.el.cetvelListesi.addEventListener("click", (e) => {
      const sil = e.target.closest("[data-cetvel-sil]");
      if (sil) this._cetvelSil(sil.dataset.cetvelSil);
    });

    this.el.btnTumCizgiler.addEventListener("click", () => {
      this.durum.tumCizgilerGorunur = !this.durum.tumCizgilerGorunur;
      this.el.btnTumCizgiler.classList.toggle("secili", this.durum.tumCizgilerGorunur);
      this._arkaPlanOlcuCizgileriniYenile();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.durum.acik && this.durum.aktifHedef) {
        this.durum.cetvelBaslangic = null;
        this.durum.geciciP1 = null;
        this.durum.geciciP2 = null;
        if (!this.el.manuelForm.hidden) this.el.manuelForm.hidden = true;
        this._hedefSec(null);
        this._arayuzuGuncelle();
      }
    });

    this.el.girdiMm.addEventListener("input", () => {
      this._kumpasSvgCanliGuncelle("ab", parseFloat(this.el.girdiMm.value));
      this._btnKaydetDurumGuncelle();
    });
    this.el.btnKaydet.addEventListener("click", () => this._olcekKaydet());
    this.el.btnOnOlcekOnayla.addEventListener("click", () => this._onOlcegiOnayla());
    this.el.btnSifirla.addEventListener("click", () => this._olcekSifirla());
    this.el.btnKareli.addEventListener("click", () => this._kareliHesapla());

    // AI Kumpas Planı ve Sihirbaz Olayları
    this.el.btnKumpasPlanla.addEventListener("click", () => this._kumpasPlaniOlustur());
    this.el.aiAnahtarUyari.addEventListener("click", (e) => {
      if (e.target.closest("[data-ayarlar-ac]")) this.uyg.ayarlarModalAc?.();
    });

    this.el.siradakiIcerik.addEventListener("click", (e) => {
      const kaydet = e.target.closest("[data-kumpas-kaydet]");
      if (kaydet) this._kumpasOlcusuKaydet(kaydet.dataset.kumpasKaydet, "olculdu");
      const deneme = e.target.closest("[data-kumpas-deneme]");
      if (deneme) this._kumpasOlcusuKaydet(deneme.dataset.kumpasDeneme, "deneme");
      const noktaSec = e.target.closest("[data-kumpas-nokta-sec]");
      if (noktaSec) {
        const aktifMi =
          this.durum.aktifHedef === "OLCU_SEC_1" || this.durum.aktifHedef === "OLCU_SEC_2";
        this.durum.geciciP1 = null;
        this.durum.geciciP2 = null;
        this._hedefSec(aktifMi ? null : "OLCU_SEC_1");
        this._arayuzuGuncelle();
      }
      if (e.target.closest("[data-kumpas-denetle]")) this._kumpasBelirsizlikDenetle();
    });

    this.el.siradakiIcerik.addEventListener("input", (e) => {
      if (e.target.id === "girdi-siradaki-mm") {
        this._kumpasSvgCanliGuncelle("aktif", parseFloat(e.target.value));
      }
    });

    // Kumpas listesi ve manuel ekleme
    this.el.kumpasOlcuListesi.addEventListener("click", (e) => {
      const sil = e.target.closest("[data-olcu-sil]");
      if (sil) {
        e.stopPropagation();
        this._kumpasOlcusuSil(sil.dataset.olcuSil);
        return;
      }
      const satir = e.target.closest("[data-olcu-sec]");
      if (satir) {
        const id = satir.dataset.olcuSec;
        this.durum.seciliOlcuId = id;
        this.durum.aktifSahneModu = id;
        this.durum.geciciP1 = null;
        this.durum.geciciP2 = null;
        this._hedefSec(null);
        this._arayuzuGuncelle();
        const o = this._olcuBul(id);
        if (o?.nokta_1 && o?.nokta_2) {
          this._kumpasaKameraOdakla(
            new THREE.Vector3(...o.nokta_1),
            new THREE.Vector3(...o.nokta_2),
            o.eksen_vektor
          );
        }
      }
    });

    this.el.btnManuelAc.addEventListener("click", () => {
      const aciliyor = this.el.manuelForm.hidden;
      this.el.manuelForm.hidden = !aciliyor;
      this.durum.geciciP1 = null;
      this.durum.geciciP2 = null;
      this.el.girdiManuelAd.value = "";
      this.el.girdiManuelMm.value = "";
      this.el.btnManuelKaydet.disabled = true;
      this._hedefSec(aciliyor ? "MANUEL_1" : null);
      this._manuelDurumGuncelle();
      this._arayuzuGuncelle();
    });
    this.el.btnManuelIptal.addEventListener("click", () => {
      this.el.manuelForm.hidden = true;
      this.durum.geciciP1 = null;
      this.durum.geciciP2 = null;
      this._hedefSec(null);
      this._arayuzuGuncelle();
    });
    this.el.girdiManuelAd.addEventListener("input", () => this._manuelDurumGuncelle());
    this.el.girdiManuelMm.addEventListener("input", () => this._manuelDurumGuncelle());
    this.el.btnManuelKaydet.addEventListener("click", () => this._manuelKumpasKaydet());

    this.el.ekipmanListesi.addEventListener("change", () => this._ekipmanlariKaydet());

    this.el.btnKagit.addEventListener("click", async () => {
      if (!this.durum.model) return;
      this.durum.kagitGizli = !this.durum.kagitGizli;
      await this._modeliSahneyeYukle(this.durum.model, false, true);
      this._arayuzuGuncelle();
    });

    document.querySelectorAll("[data-kamera]").forEach((btn) =>
      btn.addEventListener("click", () => this._kamerayiKonumlandir(btn.dataset.kamera))
    );
    this.el.btnKameraSifirla.addEventListener("click", () => this._kamerayiKonumlandir("izometrik"));
    document.querySelectorAll("[data-gorunum]").forEach((btn) =>
      btn.addEventListener("click", () => this._gorunumModuUygula(btn.dataset.gorunum))
    );
    this.el.btnIzgara.addEventListener("click", () => {
      const yeni = !this.el.btnIzgara.classList.contains("secili");
      this.el.btnIzgara.classList.toggle("secili", yeni);
      if (this.zeminIzgarasi) this.zeminIzgarasi.visible = yeni;
    });
  }

  async ayarlarGuncellendi() {
    if (!this.durum.acik || !this.durum.projeId) return;
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/model`);
      this._sunucuVerisiniUygula(veri, false);
    } catch {
      /* sessiz */
    }
  }

  async projeBilgisiGuncellendi() {
    if (!this.durum.acik || !this.durum.projeId) return;
    await this.ayarlarGuncellendi();
  }

  async goster(proje) {
    this._sahneyiKur();
    this.durum.acik = true;
    const projeDegisti = this.durum.projeId !== proje.id;
    this.durum.projeId = proje.id;
    if (projeDegisti) {
      this.durum.yukluObjAnahtari = null;
      this.durum.seciliOlcuId = null;
    }
    this.el.bolum.hidden = false;
    this.el.ustRozet.hidden = false;
    bildirimYaz(this.el.bildirim, "");
    this._boyutGuncelle();
    this._donguyuBaslat();

    try {
      const veri = await istek(`/api/projeler/${proje.id}/model`);
      if (!this.durum.acik || this.durum.projeId !== proje.id) return;
      this.durum.model = veri;
      await this._modeliSahneyeYukle(veri, true, true);
      this._sunucuVerisiniUygula(veri, true);
    } catch (err) {
      this.el.yukleme.textContent = `Hata: ${err.message}`;
      this.el.yukleme.hidden = false;
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  gizle() {
    this.durum.acik = false;
    this.durum.aktifHedef = null;
    this.durum.cetvelBaslangic = null;
    this.durum.geciciP1 = null;
    this.durum.geciciP2 = null;
    this.el.bolum.hidden = true;
    if (this.animasyonId) {
      cancelAnimationFrame(this.animasyonId);
      this.animasyonId = null;
    }
  }

  _donguyuBaslat() {
    if (this.animasyonId) return;
    const adim = () => {
      if (!this.durum.acik) return;
      this.animasyonId = requestAnimationFrame(adim);
      this.kontroller.update();
      this.renderer.render(this.sahne, this.kamera);
      this._etiketleriCiz();
    };
    this.animasyonId = requestAnimationFrame(adim);
  }

  _boyutGuncelle() {
    if (!this.sahneKuruldu) return;
    const w = this.el.kapsayici.clientWidth;
    const h = this.el.kapsayici.clientHeight;
    if (!w || !h) return;
    this.kamera.aspect = w / h;
    this.kamera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _kamerayiKonumlandir(mod = "izometrik") {
    const m = this.durum.modelMerkezi;
    const r = Math.max(this.durum.modelYaricapi, 0.04);
    const uzak = r * 1.9;
    this.kamera.near = Math.max(r * 0.002, 0.0005);
    this.kamera.far = Math.max(r * 55, 25);
    this.kamera.updateProjectionMatrix();
    this.kontroller.target.copy(m);
    if (mod === "ust") this.kamera.position.set(m.x, m.y + uzak * 1.4, m.z + 0.0001);
    else if (mod === "on") this.kamera.position.set(m.x, m.y + r * 0.25, m.z + uzak * 1.4);
    else if (mod === "yan") this.kamera.position.set(m.x + uzak * 1.4, m.y + r * 0.25, m.z);
    else this.kamera.position.set(m.x + uzak * 0.92, m.y + uzak * 0.88, m.z + uzak * 0.92);
    this.kontroller.update();
  }

  _kumpasaKameraOdakla(yerelP1, yerelP2, yerelEksenVek = null) {
    if (!yerelP1 || !yerelP2) return;
    const p1 = this.sahneKokGrubu.localToWorld(yerelP1.clone());
    const p2 = this.sahneKokGrubu.localToWorld(yerelP2.clone());
    const orta = new THREE.Vector3().addVectors(p1, p2).multiplyScalar(0.5);
    const r = Math.max(this.durum.modelYaricapi, 0.04);
    const aciklik = p1.distanceTo(p2);
    const eksen = yerelEksenVek
      ? new THREE.Vector3(...yerelEksenVek).applyQuaternion(this.sahneKokGrubu.quaternion).normalize()
      : new THREE.Vector3().subVectors(p2, p1).normalize();
    if (eksen.lengthSq() < 1e-6) eksen.set(1, 0, 0);

    // Kumpas çizgisine dik yatay yönü seç ve özelliğin bulunduğu dış yarı-uzaya doğru çevir
    const yukari = new THREE.Vector3(0, 1, 0);
    let yan = new THREE.Vector3().crossVectors(eksen, yukari);
    if (yan.lengthSq() < 0.05) yan = new THREE.Vector3().crossVectors(eksen, new THREE.Vector3(0, 0, 1));
    yan.normalize();

    const disari = new THREE.Vector3().subVectors(orta, this.durum.modelMerkezi);
    disari.y = 0;
    if (disari.lengthSq() > (r * 0.08) ** 2) {
      if (yan.dot(disari) < 0) yan.negate();
    } else {
      const mevcutYon = new THREE.Vector3().subVectors(this.kamera.position, this.durum.modelMerkezi);
      if (yan.dot(mevcutYon) < 0) yan.negate();
    }

    const mesafe = Math.max(r * 1.9, aciklik * 1.85);
    const hedefKamera = orta
      .clone()
      .addScaledVector(yan, mesafe * 0.85)
      .addScaledVector(yukari, mesafe * 0.72)
      .addScaledVector(eksen, mesafe * 0.22);

    this.kontroller.target.copy(this.durum.modelMerkezi).lerp(orta, 0.55);
    this.kamera.position.copy(hedefKamera);
    this.kontroller.update();
  }

  _gorunumModuUygula(mod) {
    this.durum.gorunumModu = mod;
    for (const mesh of this.durum.yukluMeshler) {
      if (mod === "mat") {
        mesh.material = this.matGri;
        this.matGri.wireframe = false;
      } else if (mod === "tel") {
        mesh.material = this.matGri;
        this.matGri.wireframe = true;
      } else {
        mesh.material = mesh.userData.orijinalMateryal;
        const list = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
        list.forEach((m) => m && (m.wireframe = false));
      }
    }
    document.querySelectorAll("[data-gorunum]").forEach((b) =>
      b.classList.toggle("secili", b.dataset.gorunum === mod)
    );
  }

  _aktifObjUrlSec(bilgi) {
    if (!this.durum.kagitGizli || !bilgi.zemin_temizlendi) return bilgi.ham_obj_url;
    return bilgi.kalibre_obj_url || bilgi.temiz_obj_url;
  }

  async _modeliSahneyeYukle(bilgi, kameraSifirla = true, zorla = false) {
    const objUrl = this._aktifObjUrlSec(bilgi);
    if (!zorla && this.durum.yukluObjAnahtari === objUrl && this.yukluKok) {
      return;
    }
    this.durum.yukluObjAnahtari = objUrl;

    this.el.yukleme.textContent = "Dokulu 3B parça modeli yükleniyor...";
    this.el.yukleme.hidden = false;

    if (this.yukluKok) {
      this.sahneKokGrubu.remove(this.yukluKok);
      this.yukluKok = null;
    }
    if (this.zeminIzgarasi) {
      this.sahne.remove(this.zeminIzgarasi);
      this.zeminIzgarasi = null;
    }
    this.durum.yukluMeshler = [];

    const objYukleyici = new OBJLoader();
    if (bilgi.mtl_url) {
      const mtl = new MTLLoader();
      mtl.setResourcePath(bilgi.dosya_taban_url);
      const materyaller = await mtl.loadAsync(bilgi.mtl_url);
      materyaller.preload();
      objYukleyici.setMaterials(materyaller);
    }

    const nesne = await objYukleyici.loadAsync(objUrl);
    nesne.traverse((c) => {
      if (!c.isMesh) return;
      if (c.geometry && !c.geometry.attributes.normal) {
        c.geometry.computeVertexNormals();
      }
      const duzelt = (mat) => {
        if (!mat) return;
        if (mat.color) mat.color.setHex(0xffffff);
        if (mat.specular) mat.specular.setHex(0x1e293b);
        if (typeof mat.shininess === "number") mat.shininess = 18;
        if (mat.map) {
          mat.map.colorSpace = THREE.SRGBColorSpace;
          mat.map.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
        }
        mat.side = THREE.DoubleSide;
      };
      if (Array.isArray(c.material)) c.material.forEach(duzelt);
      else duzelt(c.material);
      c.userData.orijinalMateryal = c.material;
      this.durum.yukluMeshler.push(c);
    });

    // Tarama ağının masa düzlemine dik yukarı yönünü (yukari_vektor) Three.js +Y eksenine hizala ki
    // ters taranmış modellerde bile parçanın kapalı üst yüzeyi yukarı, kesilen tabanı ızgaraya baksın!
    const yv = Array.isArray(bilgi.yukari_vektor) && bilgi.yukari_vektor.length === 3
      ? new THREE.Vector3(...bilgi.yukari_vektor).normalize()
      : new THREE.Vector3(0, 1, 0);
    if (yv.lengthSq() < 1e-6) yv.set(0, 1, 0);
    this.durum.yerelYukari.copy(yv);
    this.sahneKokGrubu.quaternion.setFromUnitVectors(yv, new THREE.Vector3(0, 1, 0));
    this.sahneKokGrubu.add(nesne);
    this.sahneKokGrubu.updateMatrixWorld(true);
    this.yukluKok = nesne;

    const kutu = new THREE.Box3().setFromObject(nesne);
    const boyut = new THREE.Vector3();
    kutu.getCenter(this.durum.modelMerkezi);
    this.durum.yerelMerkez.copy(this.durum.modelMerkezi);
    this.sahneKokGrubu.worldToLocal(this.durum.yerelMerkez);
    kutu.getSize(boyut);
    this.durum.modelYaricapi = Math.max(boyut.x, boyut.y, boyut.z, 0.02) * 0.5;

    const izgaraBoyu = Math.max(this.durum.modelYaricapi * 3.8, 0.15);
    this.zeminIzgarasi = new THREE.GridHelper(izgaraBoyu, 20, 0x3b4252, 0x232832);
    this.zeminIzgarasi.position.set(
      this.durum.modelMerkezi.x,
      kutu.min.y - this.durum.modelYaricapi * 0.012,
      this.durum.modelMerkezi.z
    );
    this.zeminIzgarasi.visible = this.el.btnIzgara.classList.contains("secili");
    this.sahne.add(this.zeminIzgarasi);

    this._gorunumModuUygula(this.durum.gorunumModu);
    if (kameraSifirla) this._kamerayiKonumlandir("izometrik");
    this.el.yukleme.hidden = true;
  }

  // ---------------------------------------------------------------- 3B Sahne İçi Gerçek Kumpas Çeneleri
  _kumpas3BSahnedeCiz(ozellik) {
    this._grupTemizle(this.kumpas3BGrubu);
    this.aktifEtiketBilgisi = { p1: null, p2: null, orta: null, e1: "", e2: "", eOrta: "", kip: "dis_cene" };
    if (!ozellik || !ozellik.p1 || !ozellik.p2) return;

    const { p1, p2, t1, t2, kip = "dis_cene", e1 = "P1", e2 = "P2", ortaMetin = "", eksenVek, dikVek } = ozellik;
    const temas1 = t1 || p1;
    const temas2 = t2 || p2;

    const r = Math.max(this.durum.modelYaricapi, 0.04);
    const aciklik = p1.distanceTo(p2);
    if (aciklik < 1e-6) return;

    // 1) Ortonormal (u, v, w) kumpas çerçevesi:
    //    u: ölçüm ekseni (p1 -> p2)
    //    v: parçadan dışarı, kumpas ana gövdesine doğru dik yön
    //    w: çene yaprağı genişlik yönü
    const u = eksenVek
      ? new THREE.Vector3(...eksenVek).normalize()
      : new THREE.Vector3().subVectors(p2, p1).normalize();
    if (u.dot(new THREE.Vector3().subVectors(p2, p1)) < 0) u.negate();

    const orta = new THREE.Vector3().addVectors(p1, p2).multiplyScalar(0.5);
    // Yatay (X/Y) ölçülerde kumpas gövdesi parçanın ÜSTÜNDE (yerelYukari yönünde),
    // dikey (Z kalınlık) ölçülerde ise parçanın yan dışında dursun!
    const v = this.durum.yerelYukari.clone().addScaledVector(u, -this.durum.yerelYukari.dot(u));
    if (v.lengthSq() < 0.08) {
      v.subVectors(orta, this.durum.yerelMerkez);
      v.addScaledVector(u, -v.dot(u));
    }
    if (v.lengthSq() < 1e-7 && dikVek) {
      v.set(...dikVek);
      v.addScaledVector(u, -v.dot(u));
    }
    if (v.lengthSq() < 1e-7) {
      const aday = Math.abs(u.y) < 0.85 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(0, 0, 1);
      v.copy(aday).addScaledVector(u, -aday.dot(u));
    }
    v.normalize();
    const w = new THREE.Vector3().crossVectors(u, v).normalize();
    const rotMat = new THREE.Matrix4().makeBasis(u, v, w);
    const kuaterniyon = new THREE.Quaternion().setFromRotationMatrix(rotMat);

    const anaRenk = kip === "ic_cene" ? 0x38bdf8 : kip === "derinlik_cubugu" ? 0xfb923c : 0xf97316;
    const noktaBoy = Math.max(r * 0.019, 0.0014);

    // 2) Yüzey temas noktaları ve kesikli izdüşüm (tanık) çizgileri
    for (const [pn, tn] of [
      [p1, temas1],
      [p2, temas2],
    ]) {
      const kureU = this._kureOlustur(anaRenk, this.kumpas3BGrubu);
      kureU.position.copy(pn);
      kureU.scale.setScalar(noktaBoy);
      kureU.visible = true;

      if (pn.distanceTo(tn) > noktaBoy * 0.6) {
        const kureT = this._kureOlustur(0xfef08a, this.kumpas3BGrubu);
        kureT.position.copy(tn);
        kureT.scale.setScalar(noktaBoy * 0.72);
        kureT.visible = true;

        const tanik = this._cizgiOlustur(anaRenk, this.kumpas3BGrubu, true, 0.72);
        tanik.geometry.setFromPoints([tn, pn]);
        tanik.material.dashSize = r * 0.022;
        tanik.material.gapSize = r * 0.016;
        tanik.computeLineDistances();
        tanik.visible = true;
      }
    }

    // 3) Ana kumpas ölçü ekseni çizgisi (p1 <-> p2)
    const anaCizgi = this._cizgiOlustur(anaRenk, this.kumpas3BGrubu, true, 0.98);
    anaCizgi.geometry.setFromPoints([p1, p2]);
    anaCizgi.material.dashSize = r * 0.032;
    anaCizgi.material.gapSize = r * 0.02;
    anaCizgi.computeLineDistances();
    anaCizgi.visible = true;

    // 4) 3B Paralel Kumpas Çeneleri + Kumpas Ana Cetvel Gövdesi
    const ceneYuk = Math.max(r * 0.34, Math.min(r * 0.72, aciklik * 0.32));
    const ceneGen = Math.max(r * 0.24, Math.min(r * 0.55, aciklik * 0.28));
    const ceneKalin = Math.max(r * 0.028, 0.0018);
    const kirisYuk = Math.max(r * 0.085, 0.005);

    const kutuEkle = (boyU, boyV, boyW, merkezVek, renkHex, opaklik, kenarRenkHex) => {
      const geo = new THREE.BoxGeometry(boyU, boyV, boyW);
      const mesh = new THREE.Mesh(
        geo,
        new THREE.MeshStandardMaterial({
          color: renkHex,
          roughness: 0.32,
          metalness: 0.55,
          transparent: true,
          opacity: opaklik,
          depthWrite: false,
        })
      );
      mesh.quaternion.copy(kuaterniyon);
      mesh.position.copy(merkezVek);
      mesh.renderOrder = 14;
      this.kumpas3BGrubu.add(mesh);

      const kenar = new THREE.LineSegments(
        new THREE.EdgesGeometry(geo),
        new THREE.LineBasicMaterial({
          color: kenarRenkHex,
          depthTest: false,
          transparent: true,
          opacity: 0.9,
        })
      );
      kenar.quaternion.copy(kuaterniyon);
      kenar.position.copy(merkezVek);
      kenar.renderOrder = 15;
      this.kumpas3BGrubu.add(kenar);
    };

    if (kip === "derinlik_cubugu") {
      // p2 üst referans omuzu, p1 dip noktası: p2'de referans taban plakası + p2 -> p1 derinlik çubuğu
      kutuEkle(ceneKalin * 1.1, ceneGen * 0.85, ceneGen * 0.85, p2, 0x334155, 0.36, anaRenk);
      kutuEkle(aciklik, ceneKalin * 0.95, ceneKalin * 0.95, orta, anaRenk, 0.65, 0xfed7aa);
    } else {
      // Kumpas üst cetvel kirişi (beam1 -> beam2)
      const kirisSol = p1.clone().addScaledVector(v, ceneYuk).addScaledVector(u, -ceneKalin * 2.5);
      const kirisSag = p2.clone().addScaledVector(v, ceneYuk).addScaledVector(u, r * 0.28);
      const kirisBoy = kirisSol.distanceTo(kirisSag);
      const kirisOrta = new THREE.Vector3().addVectors(kirisSol, kirisSag).multiplyScalar(0.5);
      kutuEkle(kirisBoy, kirisYuk, ceneKalin * 1.4, kirisOrta, 0x334155, 0.72, 0x94a3b8);

      // Hareketli dijital ekran kızağı (p2 üzerinde)
      const kizakMerkez = p2
        .clone()
        .addScaledVector(v, ceneYuk)
        .addScaledVector(u, r * 0.09);
      kutuEkle(Math.max(r * 0.22, ceneKalin * 4), kirisYuk * 1.45, ceneKalin * 2.2, kizakMerkez, 0x0f172a, 0.85, anaRenk);

      // Sol çene (p1) ve Sağ çene (p2):
      // Dış çenede ölçüm yüzeyleri içe (birbirine), iç çenede dışa (yarık duvarlarına) bakar!
      const ofsetYon = kip === "ic_cene" ? 1 : -1;
      const t1Derin = Math.max(0, -new THREE.Vector3().subVectors(temas1, p1).dot(v));
      const t2Derin = Math.max(0, -new THREE.Vector3().subVectors(temas2, p2).dot(v));
      const boyV1 = ceneYuk + Math.min(t1Derin, r * 0.8) + r * 0.05;
      const boyV2 = ceneYuk + Math.min(t2Derin, r * 0.8) + r * 0.05;

      const c1Merkez = p1
        .clone()
        .addScaledVector(u, ofsetYon * ceneKalin * 0.5)
        .addScaledVector(v, ceneYuk - boyV1 * 0.5);
      const c2Merkez = p2
        .clone()
        .addScaledVector(u, -ofsetYon * ceneKalin * 0.5)
        .addScaledVector(v, ceneYuk - boyV2 * 0.5);

      kutuEkle(ceneKalin, boyV1, ceneGen, c1Merkez, anaRenk, 0.28, anaRenk);
      kutuEkle(ceneKalin, boyV2, ceneGen, c2Merkez, anaRenk, 0.28, anaRenk);
    }

    this.aktifEtiketBilgisi = {
      p1: p1.clone(),
      p2: p2.clone(),
      orta: orta.clone(),
      e1,
      e2,
      eOrta: ortaMetin,
      kip,
    };
  }

  _arkaPlanOlcuCizgileriniYenile() {
    this._grupTemizle(this.arkaPlanOlcuGrubu);
    for (const oge of this.arkaPlanOlcuEtiketleri) {
      oge.etiket.remove();
    }
    this.arkaPlanOlcuEtiketleri = [];

    if (!this.durum.tumCizgilerGorunur) return;
    const olculer = this.durum.model?.kumpas_plani?.olculer || [];
    const r = Math.max(this.durum.modelYaricapi, 0.04);

    for (const o of olculer) {
      if (o.id === this.durum.aktifSahneModu || !o.nokta_1 || !o.nokta_2) continue;
      const p1 = new THREE.Vector3(...o.nokta_1);
      const p2 = new THREE.Vector3(...o.nokta_2);
      const renk = o.durum === "olculdu" ? 0x22c55e : o.durum === "deneme" ? 0xeab308 : 0xef4444;
      const cizgi = this._cizgiOlustur(renk, this.arkaPlanOlcuGrubu, true, 0.62);
      cizgi.geometry.setFromPoints([p1, p2]);
      cizgi.material.dashSize = r * 0.022;
      cizgi.material.gapSize = r * 0.015;
      cizgi.computeLineDistances();
      cizgi.visible = true;

      const etiket = this._etiketOlustur(
        `etiket-orta ${o.durum === "olculdu" ? "etiket-yesil" : "etiket-cd"}`
      );
      this.arkaPlanOlcuEtiketleri.push({
        orta: new THREE.Vector3().addVectors(p1, p2).multiplyScalar(0.5),
        metin: `${o.ad}: ${Number(o.deger_mm).toFixed(1)} mm`,
        etiket,
      });
    }
  }

  // ---------------------------------------------------------------- SVG Canlı Dijital Kumpas Rehberi
  _kumpasAciklikPx(mm) {
    const tumDegerler = (this.durum.model?.kumpas_plani?.olculer || []).map((x) => Number(x.deger_mm) || 0);
    const abMm = parseFloat(this.el.girdiMm.value) || 0;
    const maks = Math.max(95, abMm, ...tumDegerler);
    const oran = Math.max(0.08, Math.min(1.0, (Number(mm) || 12) / maks));
    return Math.round(14 + oran * 108);
  }

  _kumpasAnimasyonuHtml(onek, kip, mm) {
    const deger = Number.isFinite(mm) && mm > 0 ? mm : 12.0;
    const dx = this._kumpasAciklikPx(deger);
    const kipBaslik =
      kip === "ic_cene"
        ? "İç Çene Ölçümü (Yarık / İç Boşluk)"
        : kip === "derinlik_cubugu"
        ? "Derinlik Çubuğu Ölçümü (Derinlik / Çıkıntı)"
        : "Dış Çene Ölçümü (Dış Boy / Çap / Kalınlık)";

    let parcaCizim = "";
    if (kip === "dis_cene") {
      const pw = Math.max(10, dx);
      parcaCizim = `
        <rect id="kumpas-sekil-${onek}" x="44" y="84" width="${pw}" height="24" rx="4"
          fill="rgba(249,115,22,0.24)" stroke="#f97316" stroke-width="1.6" />
        <g class="kumpas-ok-nabiz" stroke="#fdba74" stroke-width="1.5">
          <line x1="29" y1="96" x2="41" y2="96" />
          <polyline points="37,92 42,96 37,100" fill="none" />
        </g>`;
    } else if (kip === "ic_cene") {
      const bosluk = Math.max(12, dx);
      parcaCizim = `
        <path id="kumpas-sekil-${onek}"
          d="M 28,6 L 28,32 L 44,32 L 44,14 L ${44 + bosluk},14 L ${44 + bosluk},32 L ${60 + bosluk},32 L ${60 + bosluk},6 Z"
          fill="rgba(56,189,248,0.18)" stroke="#38bdf8" stroke-width="1.5" />
        <g class="kumpas-ok-nabiz" stroke="#38bdf8" stroke-width="1.4">
          <line x1="47" y1="22" x2="${Math.max(50, 41 + bosluk)}" y2="22" />
        </g>`;
    } else {
      const derin = Math.max(14, Math.round(dx * 0.52));
      parcaCizim = `
        <line id="kumpas-sekil-${onek}" x1="262" y1="53" x2="${262 + derin}" y2="53"
          stroke="#f97316" stroke-width="3.2" stroke-linecap="round" />
        <path d="M 262,36 L 262,72 L ${262 + derin + 12},72 L ${262 + derin + 12},60 L ${262 + derin},60 L ${262 + derin},46 L ${262 + derin + 12},46 L ${262 + derin + 12},36 Z"
          fill="none" stroke="#f97316" stroke-width="1.4" stroke-dasharray="3,2" class="kumpas-ok-nabiz" />`;
    }

    const cetvelCizgileri = Array.from({ length: 21 }, (_, i) => {
      const x = 48 + i * 10;
      const uzun = i % 5 === 0;
      return `<line x1="${x}" y1="45" x2="${x}" y2="${uzun ? 54 : 50}" stroke="#64748b" stroke-width="${uzun ? 1.2 : 0.8}" />`;
    }).join("");

    return `
      <div class="kumpas-sahne">
        <div class="kumpas-kip-satiri">
          <span>${kipBaslik}</span>
          <span style="color:var(--renk-yazi-soluk);font-weight:400">3B Sahneyle Eşzamanlı</span>
        </div>
        <svg class="kumpas-svg" viewBox="0 0 336 118" aria-label="Dijital kumpas animasyonu">
          ${parcaCizim}
          <path d="M 34,44 L 264,44 L 264,62 L 44,62 L 44,112 L 34,104 L 34,62 Z"
            fill="#334155" stroke="#64748b" stroke-width="1.2" />
          <path d="M 38,44 L 38,14 L 44,20 L 44,44 Z"
            fill="#475569" stroke="#94a3b8" stroke-width="1.1" />
          ${cetvelCizgileri}
          <g id="kumpas-kizak-${onek}" class="kumpas-kizak" data-kip="${kip}" style="transform: translateX(${dx}px)">
            <path d="M 44,44 L 44,20 L 50,14 L 50,44 Z"
              fill="${kip === "ic_cene" ? "#38bdf8" : "#64748b"}" stroke="#cbd5e1" stroke-width="1.1" />
            <path d="M 44,62 L 55,62 L 55,104 L 44,112 Z"
              fill="${kip === "dis_cene" ? "#f97316" : "#475569"}" stroke="#cbd5e1" stroke-width="1.1" />
            <rect x="44" y="38" width="76" height="30" rx="4" fill="#1e293b" stroke="${kip === "ic_cene" ? "#38bdf8" : "#f97316"}" stroke-width="1.4" />
            <rect x="49" y="43" width="66" height="19" rx="2" fill="#0b1320" stroke="#334155" stroke-width="0.9" />
            <text id="kumpas-lcd-${onek}" x="111" y="57" text-anchor="end"
              fill="#f8fafc" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12.5" font-weight="700">
              ${deger.toFixed(2)}
            </text>
            <rect x="76" y="33" width="8" height="5" rx="1" fill="#94a3b8" />
          </g>
        </svg>
      </div>`;
  }

  _kumpasSvgCanliGuncelle(onek, mm) {
    const kizak = $(`kumpas-kizak-${onek}`);
    const lcd = $(`kumpas-lcd-${onek}`);
    if (!kizak || !lcd || !Number.isFinite(mm) || mm <= 0) return;
    const dx = this._kumpasAciklikPx(mm);
    kizak.style.transform = `translateX(${dx}px)`;
    lcd.textContent = mm.toFixed(2);
    const kip = kizak.dataset.kip;
    const sekil = $(`kumpas-sekil-${onek}`);
    if (kip === "dis_cene" && sekil) {
      sekil.setAttribute("width", String(Math.max(10, dx)));
    } else if (kip === "ic_cene" && sekil) {
      const b = Math.max(12, dx);
      sekil.setAttribute(
        "d",
        `M 28,6 L 28,32 L 44,32 L 44,14 L ${44 + b},14 L ${44 + b},32 L ${60 + b},32 L ${60 + b},6 Z`
      );
    }
  }

  _hedefSec(hedef) {
    this.durum.aktifHedef = hedef;
    const cetvelAcik = hedef === "CETVEL_1" || hedef === "CETVEL_2";
    this.el.btnHedefA.classList.toggle("dugme-secili", hedef === "A");
    this.el.btnHedefB.classList.toggle("dugme-secili", hedef === "B");
    this.el.btnCetvel.classList.toggle("secili", cetvelAcik);
    this.el.btnCetvelPanel.classList.toggle("dugme-kontrol-secili", cetvelAcik);
    this.el.btnCetvelPanel.textContent = cetvelAcik ? "Cetveli Kapat" : "Cetveli Aç";
    this.el.kapsayici.classList.toggle("secim-modu", !!hedef);

    if (hedef === "CETVEL_1") {
      this.el.ipucu.textContent = "Serbest Cetvel: 1. noktaya tıklayın (Esc ile kapat)";
    } else if (hedef === "CETVEL_2") {
      this.el.ipucu.textContent = "Serbest Cetvel: 2. noktaya tıklayın (Esc ile iptal)";
    } else if (hedef === "A" || hedef === "B") {
      this.el.ipucu.textContent = `Nokta ${hedef} için 3B model üzerinde yüzeye tıklayın`;
    } else if (hedef === "OLCU_SEC_1" || hedef === "MANUEL_1") {
      this.el.ipucu.textContent = "Kumpasın 1. çenesinin değeceği yüzeye tıklayın (Esc: iptal)";
    } else if (hedef === "OLCU_SEC_2" || hedef === "MANUEL_2") {
      this.el.ipucu.textContent = "Kumpasın 2. çenesinin değeceği karşı yüzeye tıklayın (Esc: iptal)";
    } else {
      this.el.ipucu.textContent = "Sol sürükle: Döndür • Sağ sürükle: Kaydır • Tekerlek: Yakınlaştır";
    }
  }

  _olcuBul(id) {
    return (this.durum.model?.kumpas_plani?.olculer || []).find((x) => x.id === id) || null;
  }

  _aktifKumpasOlcusuSec() {
    const olculer = this.durum.model?.kumpas_plani?.olculer || [];
    if (!olculer.length) return null;
    if (this.durum.seciliOlcuId) {
      const secili = olculer.find((o) => o.id === this.durum.seciliOlcuId);
      if (secili) return secili;
    }
    return olculer.find((o) => o.durum === "tahmin") || olculer[0];
  }

  _btnKaydetDurumGuncelle() {
    const hamAB =
      this.durum.noktaA && this.durum.noktaB ? this.durum.noktaA.distanceTo(this.durum.noktaB) : null;
    const girilenMm = parseFloat(this.el.girdiMm.value);
    this.el.btnKaydet.disabled = !(hamAB && hamAB > 1e-6 && Number.isFinite(girilenMm) && girilenMm > 0);
  }

  _manuelDurumGuncelle() {
    if (this.el.manuelForm.hidden) return;
    if (!this.durum.geciciP1) {
      this.el.manuelNoktaDurum.textContent = "1. Kumpas çenesi için 3B model üzerinde ilk yüzeye tıklayın...";
    } else if (!this.durum.geciciP2) {
      this.el.manuelNoktaDurum.textContent = "Şimdi karşıdaki 2. yüzeye tıklayın...";
    } else {
      const ham = this.durum.geciciP1.distanceTo(this.durum.geciciP2);
      const yakMm = this.durum.olcekKatsayisi ? (ham * this.durum.olcekKatsayisi).toFixed(2) : "-";
      this.el.manuelNoktaDurum.textContent = `İki yüzey seçildi (Ağ mesafesi ≈ ${yakMm} mm). Kumpas ölçüsünü girip kaydedin.`;
      if (!this.el.girdiManuelMm.value && yakMm !== "-") {
        this.el.girdiManuelMm.value = yakMm;
      }
    }
    const adTamam = this.el.girdiManuelAd.value.trim().length > 0;
    const mm = parseFloat(this.el.girdiManuelMm.value);
    this.el.btnManuelKaydet.disabled = !(
      this.durum.geciciP1 &&
      this.durum.geciciP2 &&
      adTamam &&
      Number.isFinite(mm) &&
      mm > 0
    );
  }

  _cizgiGuncelle(cizgi, p1, p2) {
    if (!p1 || !p2) {
      cizgi.visible = false;
      return;
    }
    const o = Math.max(this.durum.modelYaricapi, 0.04);
    cizgi.geometry.setFromPoints([p1, p2]);
    cizgi.material.dashSize = o * 0.03;
    cizgi.material.gapSize = o * 0.02;
    cizgi.computeLineDistances();
    cizgi.visible = true;
  }

  _cetvelSahnedeYenile() {
    for (const oge of this.cetvelNesneleri) {
      this.cetvelGrubu.remove(oge.k1, oge.k2, oge.cizgi);
      oge.etiket.remove();
    }
    this.cetvelNesneleri = [];

    const r = Math.max(this.durum.modelYaricapi * 0.017, 0.0014);
    for (const kayit of this.durum.cetvelKayitlari) {
      const p1 = new THREE.Vector3(...kayit.nokta_1);
      const p2 = new THREE.Vector3(...kayit.nokta_2);
      const k1 = this._kureOlustur(0x38bdf8, this.cetvelGrubu);
      const k2 = this._kureOlustur(0x38bdf8, this.cetvelGrubu);
      const cizgi = this._cizgiOlustur(0x38bdf8, this.cetvelGrubu);
      k1.position.copy(p1);
      k1.scale.setScalar(r);
      k1.visible = true;
      k2.position.copy(p2);
      k2.scale.setScalar(r);
      k2.visible = true;
      this._cizgiGuncelle(cizgi, p1, p2);
      const etiket = this._etiketOlustur("etiket-cd etiket-orta");
      this.cetvelNesneleri.push({ k1, k2, cizgi, etiket, p1, p2, kayit });
    }
  }

  _cetvelListesiCiz() {
    const k = this.durum.olcekKatsayisi;
    this.el.btnCetvelTemizle.disabled = this.durum.cetvelKayitlari.length === 0;
    if (!this.durum.cetvelKayitlari.length) {
      this.el.cetvelListesi.innerHTML = `<li class="cetvel-bos">Henüz serbest cetvel ölçümü yok.</li>`;
      return;
    }
    this.el.cetvelListesi.innerHTML = this.durum.cetvelKayitlari
      .map((o) => {
        const deger = k
          ? `~${(o.ham_mesafe * k).toFixed(2)} mm`
          : `${o.ham_mesafe.toFixed(4)} br (ölçeksiz)`;
        return `
          <li class="cetvel-oge">
            <span class="cetvel-no">#${o.no}</span>
            <span class="cetvel-deger">${deger}</span>
            <button type="button" class="cetvel-sil" data-cetvel-sil="${kacis(o.id)}" title="Sil">×</button>
          </li>`;
      })
      .join("");
  }

  _ekipmanlariCiz(ekipman) {
    if (!ekipman) return;
    this.durum.ekipmanlar = ekipman;
    const secili = new Set(ekipman.secili || []);
    this.el.ekipmanListesi.innerHTML = (ekipman.tum || [])
      .map(
        (ad) => `
        <label class="onay-kutusu">
          <input type="checkbox" value="${kacis(ad)}" ${secili.has(ad) ? "checked" : ""} />
          <span>${kacis(ad)}</span>
        </label>`
      )
      .join("");
  }

  async _ekipmanlariKaydet() {
    const secili = Array.from(this.el.ekipmanListesi.querySelectorAll("input:checked")).map((i) => i.value);
    try {
      const yanit = await istek("/api/ekipmanlar", { method: "PUT", json: { secili } });
      this.durum.ekipmanlar = yanit;
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  _aiDurumCiz(ai) {
    if (!ai) return;
    if (ai.hazir) {
      this.el.aiRozet.className = "rozet rozet-olculdu";
      this.el.aiRozet.textContent = `AI Hazır (${ai.model || ai.varsayilan_model || "gemini-2.5-flash"})`;
      this.el.aiAnahtarUyari.hidden = true;
    } else {
      this.el.aiRozet.className = "rozet rozet-tahmin";
      this.el.aiRozet.textContent = "API Anahtarı Eksik";
      this.el.aiAnahtarUyari.hidden = false;
      this.el.aiAnahtarUyari.innerHTML = `AI kumpas planı için Gemini API anahtarı gerekiyor. Sağ üstteki <button type="button" class="baglanti-dugme" data-ayarlar-ac>⚙ AI Ayarları</button> düğmesinden girebilirsiniz.`;
    }
  }

  _kumpasPaneliniCiz() {
    const olcekTamam = Boolean(this.durum.olcekKatsayisi && this.durum.olcekDurumu === "olculdu");
    this.el.kumpasKilitKutusu.hidden = olcekTamam;
    this.el.kumpasAktifGovde.hidden = !olcekTamam;
    this.el.btnBaskiyaGecUst.hidden = !olcekTamam;
    if (olcekTamam && this.durum.projeId) {
      this.el.btnBaskiyaGecUst.href = `#/proje/${this.durum.projeId}/disa-aktar`;
    }

    if (!olcekTamam) {
      this.el.olcuIlerlemeRozet.className = "rozet rozet-notr";
      this.el.olcuIlerlemeRozet.textContent = "Ölçek Bekleniyor";
      this.el.kartTumOlculer.hidden = true;
      return;
    }

    const plan = this.durum.model?.kumpas_plani;
    const olculer = plan?.olculer || [];
    this.el.btnKumpasPlanla.disabled = this.durum.planlaniyor;
    this.el.btnKumpasPlanla.textContent = this.durum.planlaniyor
      ? "3B Model İnceleniyor ve Kumpas Noktaları Hesaplanıyor..."
      : olculer.length
      ? "AI Kumpas Planını Sıfırdan Yenile"
      : "AI ile Ölçülecek Yerleri 3B Modelde İşaretle";

    this.el.kartTumOlculer.hidden = false;

    if (!olculer.length) {
      this.el.olcuIlerlemeRozet.className = "rozet rozet-tahmin";
      this.el.olcuIlerlemeRozet.textContent = "Plan Hazır Değil";
      this.el.olcumPlaniKutusu.hidden = true;
      this.el.denetimRaporKutusu.hidden = true;
      this.el.siradakiIcerik.innerHTML = `
        <div class="yardimci-yazi">
          Yukarıdaki <strong>“AI ile Ölçülecek Yerleri 3B Modelde İşaretle”</strong> düğmesine basın. Sistem parçanın kaç bölgesinden hangi dış, iç ve derinlik ölçülerinin alınacağını hesaplayıp 3B model üzerinde sırayla kumpasla gösterecektir.
        </div>`;
      this.el.kumpasOlcuListesi.innerHTML = `<li class="cetvel-bos">Henüz kumpas ölçüsü yok. AI ile planlayabilir veya “+ Modelden Ekle” ile kendiniz seçebilirsiniz.</li>`;
      return;
    }

    const olculenSayisi = olculer.filter((o) => o.durum === "olculdu").length;
    const denemeSayisi = olculer.filter((o) => o.durum === "deneme").length;
    const bekleyenIlk = olculer.find((o) => o.durum === "tahmin") || null;
    const aktifOlcu = this._aktifKumpasOlcusuSec();

    // Bölge dağılım rozetleri
    const bolgeHarita = new Map();
    for (const o of olculer) {
      const b = o.bolge || "Genel";
      const s = bolgeHarita.get(b) || { tamam: 0, toplam: 0 };
      s.toplam += 1;
      if (o.durum === "olculdu" || o.durum === "deneme") s.tamam += 1;
      bolgeHarita.set(b, s);
    }
    const aktifBolge = aktifOlcu?.bolge || "";
    const bolgeHtml = Array.from(bolgeHarita.entries())
      .map(
        ([ad, s]) =>
          `<span class="olcum-bolge-etiket ${ad === aktifBolge ? "aktif-bolge" : ""}">${kacis(ad)} (${s.tamam}/${s.toplam})</span>`
      )
      .join("");
    this.el.olcumPlaniKutusu.hidden = false;
    this.el.olcumPlaniKutusu.innerHTML = `
      <div><strong>Ölçüm Planı:</strong> ${kacis(plan.plan_ozeti || `${bolgeHarita.size} bölgede toplam ${olculer.length} kritik kumpas ölçüsü.`)}</div>
      ${plan.kalibre_boyut_mm ? `<div class="deger-kod" style="font-size:11px;color:var(--renk-yazi-ana)">Güncel Kalibre Zarf: ${plan.kalibre_boyut_mm.join(" × ")} mm</div>` : ""}
      <div class="olcum-bolge-etiketler">${bolgeHtml}</div>`;

    // Son belirsizlik denetimi raporu
    const sd = plan.son_denetim;
    if (sd) {
      this.el.denetimRaporKutusu.hidden = false;
      const uyariMi = sd.durum === "ek_olcu_gerekli" && sd.eklenen_olcu_sayisi > 0;
      this.el.denetimRaporKutusu.className = `bildirim-kutusu ${uyariMi ? "bildirim-uyari" : "bildirim-basari"}`;
      const supheliNot = sd.supheli_bolgeler?.length
        ? `<div style="margin-top:4px"><strong>Kontrol edilen bölgeler:</strong> ${kacis(sd.supheli_bolgeler.join(", "))}</div>`
        : "";
      this.el.denetimRaporKutusu.innerHTML = `<div><strong>Tahmin Denetimi (Tur ${sd.tur}):</strong> ${kacis(sd.ozet)}</div>${supheliNot}`;
    } else {
      this.el.denetimRaporKutusu.hidden = true;
    }

    // Tüm kırmızı tahminler bittiyse ve kullanıcı özel bir satırı düzenlemek için seçmediyse tamamlama & denetim kartı göster
    if (!bekleyenIlk && !this.durum.seciliOlcuId) {
      this.el.olcuIlerlemeRozet.className = "rozet rozet-olculdu";
      this.el.olcuIlerlemeRozet.textContent = `${olculenSayisi}/${olculer.length} Tamam`;
      const denetlendiMi = Boolean(sd && sd.durum === "tamamlandi");
      this.el.siradakiIcerik.innerHTML = `
        <div class="bildirim-kutusu ${denetlendiMi ? "bildirim-basari" : "bildirim-bilgi"}">
          ${
            this.durum.denetleniyor
              ? "🔍 Tüm ölçüler girildi — sistem şimdi kalibre edilen 3B ağı gözden geçirip hâlâ tahmine dayanan bölge kaldı mı kontrol ediyor..."
              : denetlendiMi
              ? `Tüm kumpas ölçüleri ve belirsizlik denetimi tamamlandı (${olculenSayisi} kesin ölçü${denemeSayisi ? `, ${denemeSayisi} baskıyla denenecek` : ""}). Dokulu 3B ağınız milimetrik olarak kalibre edildi!`
              : `Planlanan ${olculer.length} ölçü tamamlandı. Kalan tahmini bölgeleri denetletebilir veya doğrudan baskı adımına geçebilirsiniz.`
          }
        </div>
        <div class="nokta-secim-satiri iki-sutun" style="margin-top:8px">
          <button type="button" class="dugme dugme-kucuk" data-kumpas-denetle ${this.durum.denetleniyor ? "disabled" : ""}>
            ${this.durum.denetleniyor ? "Denetleniyor..." : "🔍 Kalan Tahminleri Denetle"}
          </button>
          <a class="dugme dugme-ana dugme-kucuk indir-baglanti" href="#/proje/${this.durum.projeId}/disa-aktar">
            4. Baskı &amp; Dışa Aktar →
          </a>
        </div>`;
    } else if (aktifOlcu) {
      const siraIdx = olculer.findIndex((x) => x.id === aktifOlcu.id) + 1;
      const turMetin = (aktifOlcu.tur || 1) > 1 ? `Tur ${aktifOlcu.tur} • ` : "";
      this.el.olcuIlerlemeRozet.className = `rozet ${
        aktifOlcu.durum === "olculdu"
          ? "rozet-olculdu"
          : aktifOlcu.durum === "deneme"
          ? "rozet-deneme"
          : "rozet-tahmin"
      }`;
      this.el.olcuIlerlemeRozet.textContent = `${turMetin}Ölçü ${siraIdx} / ${olculer.length}`;

      const aletSecenekleri = (
        this.durum.ekipmanlar.secili?.length ? this.durum.ekipmanlar.secili : ["Dijital kumpas", "Cetvel"]
      )
        .map(
          (a) =>
            `<option value="${kacis(a)}" ${aktifOlcu.kullanilan_alet === a ? "selected" : ""}>${kacis(a)}</option>`
        )
        .join("");

      const noktaSecAktif =
        this.durum.aktifHedef === "OLCU_SEC_1" || this.durum.aktifHedef === "OLCU_SEC_2";
      let ozelNoktaBilgi = "";
      if (noktaSecAktif) {
        ozelNoktaBilgi = `<div class="bildirim-kutusu bildirim-bilgi" style="margin-top:4px">
          ${
            this.durum.aktifHedef === "OLCU_SEC_1"
              ? "3B model üzerinde kumpasın <strong>1. temas noktasına</strong> tıklayın..."
              : "Şimdi 3B model üzerinde karşıdaki <strong>2. temas noktasına</strong> tıklayın..."
          }
        </div>`;
      } else if (this.durum.geciciP1 && this.durum.geciciP2) {
        const yeniTahmin = this.durum.olcekKatsayisi
          ? (this.durum.geciciP1.distanceTo(this.durum.geciciP2) * this.durum.olcekKatsayisi).toFixed(2)
          : "";
        ozelNoktaBilgi = `<div class="bildirim-kutusu bildirim-basari" style="margin-top:4px">
          ✓ 3B modelden yeni ölçüm yeri seçildi${yeniTahmin ? ` (ağ karşılığı ~${yeniTahmin} mm)` : ""}. Kumpas değerini girip kaydedin.
        </div>`;
      }

      const gosterilenMm =
        this.durum.geciciP1 && this.durum.geciciP2 && this.durum.olcekKatsayisi
          ? +(this.durum.geciciP1.distanceTo(this.durum.geciciP2) * this.durum.olcekKatsayisi).toFixed(2)
          : Number(aktifOlcu.deger_mm);

      this.el.siradakiIcerik.innerHTML = `
        <div class="belirsizlik-ust">
          <div class="siradaki-baslik" style="margin:0">${kacis(aktifOlcu.ad)}</div>
          <span class="deger-kod" style="font-size:11px;color:var(--renk-yazi-ikincil)">${kacis(aktifOlcu.eksen || "X")} Ekseni</span>
        </div>
        <p class="yardimci-yazi">${kacis(aktifOlcu.aciklama)}</p>
        ${this._kumpasAnimasyonuHtml("aktif", aktifOlcu.olcum_tipi || "dis_cene", gosterilenMm)}
        <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-top:2px">
          <span class="yardimci-yazi"><strong>Yöntem:</strong> ${kacis(aktifOlcu.olcum_yontemi || "Dijital kumpas")}</span>
          <button type="button" class="dugme dugme-kucuk ${noktaSecAktif ? "dugme-secili" : ""}" data-kumpas-nokta-sec="${kacis(aktifOlcu.id)}" title="Kumpasın ölçeceği iki noktayı 3B model üzerinden elle düzeltin">
            ${noktaSecAktif ? "Seçimi İptal Et" : "🎯 Yeri Modelden Seç"}
          </button>
        </div>
        ${ozelNoktaBilgi}
        <div class="alan-grubu" style="margin-top:6px">
          <div class="girdi-satiri">
            <input id="girdi-siradaki-mm" type="number" step="0.05" min="0.05" value="${gosterilenMm}" />
            <span class="birim-eki">mm</span>
          </div>
          <select id="secim-siradaki-alet" class="metin-girdi" style="font-size:12px;padding:6px 8px">
            ${aletSecenekleri}
          </select>
        </div>
        <div class="nokta-secim-satiri iki-sutun" style="margin-top:6px">
          <button type="button" class="dugme dugme-ana dugme-kucuk" data-kumpas-kaydet="${kacis(aktifOlcu.id)}">
            ${bekleyenIlk ? "Ölçtüm → Sıradaki" : "Ölçüyü Güncelle"}
          </button>
          <button type="button" class="dugme dugme-kucuk" data-kumpas-deneme="${kacis(aktifOlcu.id)}">
            Ölçemiyorum (Sarı)
          </button>
        </div>`;
    }

    // Tüm ölçüler listesi
    const aktifId = this.durum.aktifSahneModu;
    this.el.kumpasOlcuListesi.innerHTML = olculer
      .map((o, idx) => {
        const rozetSinif =
          o.durum === "olculdu" ? "rozet-olculdu" : o.durum === "deneme" ? "rozet-deneme" : "rozet-tahmin";
        const rozetMetin =
          o.durum === "olculdu" ? "Ölçüldü" : o.durum === "deneme" ? "Deneme" : "Tahmin";
        const kipKisa =
          o.olcum_tipi === "ic_cene" ? "İç Çene" : o.olcum_tipi === "derinlik_cubugu" ? "Derinlik" : "Dış Çene";
        const seciliMi = o.id === aktifId;
        return `
          <li class="kumpas-liste-oge ${seciliMi ? "aktif-olcu-satiri" : ""}" data-olcu-sec="${kacis(o.id)}">
            <div class="belirsizlik-ust">
              <span>${idx + 1}. ${kacis(o.ad)}</span>
              <div style="display:flex;align-items:center;gap:6px">
                <span class="rozet ${rozetSinif}">${rozetMetin}</span>
                <button type="button" class="cetvel-sil" data-olcu-sil="${kacis(o.id)}" title="Bu ölçüyü listeden kaldır">×</button>
              </div>
            </div>
            <div class="belirsizlik-alt">
              <span>${kacis(o.bolge || "Genel")} • ${kipKisa} (${kacis(o.eksen || "X")})</span>
              <span class="belirsizlik-deger">${o.durum === "tahmin" ? "~" : ""}${Number(o.deger_mm).toFixed(2)} mm</span>
            </div>
          </li>`;
      })
      .join("");
  }

  _sahnedekiAktifKumpasiGuncelle() {
    const r = Math.max(this.durum.modelYaricapi * 0.019, 0.0014);

    // Geçici 1. tıklama noktası (cetvel veya özel 2 nokta seçimi sırasında)
    const geciciNokta = this.durum.cetvelBaslangic || (this.durum.geciciP1 && !this.durum.geciciP2 ? this.durum.geciciP1 : null);
    if (geciciNokta) {
      this.kureGecici1.position.copy(geciciNokta);
      this.kureGecici1.scale.setScalar(r);
      this.kureGecici1.visible = true;
    } else {
      this.kureGecici1.visible = false;
    }

    const olcekTamam = Boolean(this.durum.olcekKatsayisi && this.durum.olcekDurumu === "olculdu");
    const olculer = this.durum.model?.kumpas_plani?.olculer || [];

    // Kumpas planı varsa ve kullanıcı açıkça AB modunu seçmediyse aktif kumpas ölçüsünü 3B modelde göster
    if (olcekTamam && olculer.length > 0 && this.durum.aktifSahneModu !== "AB") {
      const o = this._olcuBul(this.durum.aktifSahneModu) || this._aktifKumpasOlcusuSec();
      if (o) {
        this.durum.aktifSahneModu = o.id;
        const p1 =
          this.durum.geciciP1 && this.durum.geciciP2
            ? this.durum.geciciP1
            : new THREE.Vector3(...o.nokta_1);
        const p2 =
          this.durum.geciciP1 && this.durum.geciciP2
            ? this.durum.geciciP2
            : new THREE.Vector3(...o.nokta_2);
        const t1 =
          this.durum.geciciP1 && this.durum.geciciP2
            ? this.durum.geciciP1
            : new THREE.Vector3(...(o.temas_1 || o.nokta_1));
        const t2 =
          this.durum.geciciP1 && this.durum.geciciP2
            ? this.durum.geciciP2
            : new THREE.Vector3(...(o.temas_2 || o.nokta_2));
        const onEk = o.durum === "olculdu" ? "✓ " : "~";
        this._kumpas3BSahnedeCiz({
          p1,
          p2,
          t1,
          t2,
          kip: o.olcum_tipi || "dis_cene",
          e1: "P1",
          e2: "P2",
          ortaMetin: `${o.ad}: ${onEk}${Number(o.deger_mm).toFixed(2)} mm`,
          eksenVek: this.durum.geciciP1 && this.durum.geciciP2 ? null : o.eksen_vektor,
          dikVek: o.cene_dik_vektor,
        });
        this._arkaPlanOlcuCizgileriniYenile();
        return;
      }
    }

    // Aksi halde A <-> B ana referans kumpasını 3B modelde göster
    if (this.durum.noktaA && this.durum.noktaB) {
      const ham = this.durum.noktaA.distanceTo(this.durum.noktaB);
      let metin = "A ↔ B (Bu dış boyu kumpasla ölçün)";
      if (this.durum.olcekKatsayisi && this.durum.olcekDurumu === "olculdu") {
        metin = `A ↔ B: ✓ ${(ham * this.durum.olcekKatsayisi).toFixed(2)} mm`;
      } else if (this.durum.olcekKatsayisi && this.durum.olcekDurumu === "tahmin") {
        metin = `A ↔ B: ~${(ham * this.durum.olcekKatsayisi).toFixed(1)} mm (onay bekliyor)`;
      }
      const onerilen = this.durum.model?.onerilen_ab;
      this._kumpas3BSahnedeCiz({
        p1: this.durum.noktaA,
        p2: this.durum.noktaB,
        t1: this.durum.temasA || this.durum.noktaA,
        t2: this.durum.temasB || this.durum.noktaB,
        kip: "dis_cene",
        e1: "A",
        e2: "B",
        ortaMetin: metin,
        eksenVek: onerilen?.eksen || null,
        dikVek: null,
      });
    } else {
      this._kumpas3BSahnedeCiz(null);
    }
    this._arkaPlanOlcuCizgileriniYenile();
  }

  _arayuzuGuncelle() {
    const kMetin = (v) => (v ? `(${v.x.toFixed(3)}, ${v.y.toFixed(3)}, ${v.z.toFixed(3)})` : "Seçilmedi");
    this.el.degerA.textContent = kMetin(this.durum.noktaA);
    this.el.degerB.textContent = kMetin(this.durum.noktaB);

    const hamAB =
      this.durum.noktaA && this.durum.noktaB ? this.durum.noktaA.distanceTo(this.durum.noktaB) : null;
    this.el.degerHam.textContent = hamAB !== null ? `${hamAB.toFixed(5)} birim` : "-";
    this._btnKaydetDurumGuncelle();

    const abMm = parseFloat(this.el.girdiMm.value) || 50;
    this.el.abKumpasKutusu.innerHTML = this._kumpasAnimasyonuHtml("ab", "dis_cene", abMm);

    const olcekTamam = Boolean(this.durum.olcekKatsayisi && this.durum.olcekDurumu === "olculdu");
    if (olcekTamam) {
      this.el.ustRozet.className = "rozet rozet-olculdu";
      this.el.ustMetin.textContent = `Ölçüldü • 1 br = ${this.durum.olcekKatsayisi.toFixed(2)} mm`;
      this.el.abRozet.className = "rozet rozet-olculdu";
      this.el.abRozet.textContent = "Ölçüldü";
      this.el.btnOnOlcekOnayla.hidden = true;
      this.el.btnSifirla.hidden = false;
      this.el.btnAbDaralt.hidden = false;
      this.el.btnAbDaralt.textContent = this.durum.abDaraltildi ? "Düzenle" : "Daralt";
      this.el.abOzetSatiri.hidden = !this.durum.abDaraltildi;
      this.el.abDetayGovde.hidden = this.durum.abDaraltildi;
      const kayitliMm = this.durum.model?.olcek?.gercek_mesafe_mm || abMm;
      this.el.abOzetMetni.textContent = `A ↔ B = ${Number(kayitliMm).toFixed(2)} mm`;
    } else if (this.durum.olcekKatsayisi && this.durum.olcekDurumu === "tahmin") {
      this.el.ustRozet.className = "rozet rozet-deneme";
      this.el.ustMetin.textContent = `Ön Ölçek (Onay Bekliyor) • 1 br ≈ ${this.durum.olcekKatsayisi.toFixed(2)} mm`;
      this.el.abRozet.className = "rozet rozet-deneme";
      this.el.abRozet.textContent = "Onay Bekliyor";
      this.el.btnOnOlcekOnayla.hidden = false;
      this.el.btnSifirla.hidden = false;
      this.el.btnAbDaralt.hidden = true;
      this.el.abOzetSatiri.hidden = true;
      this.el.abDetayGovde.hidden = false;
    } else {
      this.el.ustRozet.className = "rozet rozet-tahmin";
      this.el.ustMetin.textContent = "Ölçeklenmedi";
      this.el.abRozet.className = "rozet rozet-tahmin";
      this.el.abRozet.textContent = "Ölçü Bekleniyor";
      this.el.btnOnOlcekOnayla.hidden = true;
      this.el.btnSifirla.hidden = true;
      this.el.btnAbDaralt.hidden = true;
      this.el.abOzetSatiri.hidden = true;
      this.el.abDetayGovde.hidden = false;
    }

    if (this.durum.model) {
      const m = this.durum.model;
      const temiz = this.durum.kagitGizli && m.zemin_temizlendi;
      const kose = (temiz ? m.temiz_kose_sayisi : m.ham_kose_sayisi).toLocaleString("tr-TR");
      const ucgen = (temiz ? m.temiz_ucgen_sayisi : m.ham_ucgen_sayisi).toLocaleString("tr-TR");
      const kalEtiket = m.kalibre_obj_url ? " • Kumpasla Kalibre Edildi" : "";
      this.el.istatistik.textContent = `${m.obj_dosyasi} • ${kose} köşe • ${ucgen} üçgen${kalEtiket}`;
      this.el.btnKagit.hidden = !m.zemin_temizlendi;
      this.el.btnKagit.classList.toggle("secili", this.durum.kagitGizli);
      this.el.btnKagit.textContent = this.durum.kagitGizli ? "Kâğıt Temizlendi" : "Kâğıt Görünür";
      this._aiDurumCiz(m.ai);
    }

    this._kumpasPaneliniCiz();
    this._sahnedekiAktifKumpasiGuncelle();
    this._cetvelSahnedeYenile();
    this._cetvelListesiCiz();
  }

  _etiketKonumla(div, p, metin) {
    if (!p || !metin) {
      div.hidden = true;
      return;
    }
    this.geciciV.copy(p);
    this.sahneKokGrubu.localToWorld(this.geciciV);
    this.geciciV.project(this.kamera);
    if (this.geciciV.z > 1) {
      div.hidden = true;
      return;
    }
    const w = this.el.kapsayici.clientWidth;
    const h = this.el.kapsayici.clientHeight;
    div.style.left = `${(this.geciciV.x * 0.5 + 0.5) * w}px`;
    div.style.top = `${(-this.geciciV.y * 0.5 + 0.5) * h}px`;
    div.textContent = metin;
    div.hidden = false;
  }

  _etiketleriCiz() {
    const b = this.aktifEtiketBilgisi;
    const maviMi = b.kip === "ic_cene";
    this.etiketU1.className = `sahne-etiketi ${maviMi ? "etiket-cd" : "etiket-ab"}`;
    this.etiketU2.className = `sahne-etiketi ${maviMi ? "etiket-cd" : "etiket-ab"}`;
    this.etiketOrta.className = `sahne-etiketi ${maviMi ? "etiket-cd" : "etiket-ab"} etiket-orta`;

    this._etiketKonumla(this.etiketU1, b.p1, b.e1);
    this._etiketKonumla(this.etiketU2, b.p2, b.e2);
    this._etiketKonumla(this.etiketOrta, b.orta, b.eOrta);

    const geciciNokta =
      this.durum.cetvelBaslangic || (this.durum.geciciP1 && !this.durum.geciciP2 ? this.durum.geciciP1 : null);
    this._etiketKonumla(this.etiketGecici1, geciciNokta, "1. Nokta");

    for (const oge of this.arkaPlanOlcuEtiketleri) {
      this._etiketKonumla(oge.etiket, oge.orta, oge.metin);
    }

    const k = this.durum.olcekKatsayisi;
    for (const oge of this.cetvelNesneleri) {
      this.ortaGecici.addVectors(oge.p1, oge.p2).multiplyScalar(0.5);
      const metin = k
        ? `#${oge.kayit.no}: ~${(oge.kayit.ham_mesafe * k).toFixed(2)} mm`
        : `#${oge.kayit.no}: ${oge.kayit.ham_mesafe.toFixed(3)} br`;
      this._etiketKonumla(oge.etiket, this.ortaGecici, metin);
    }
  }

  async _tiklamaIsle(e) {
    if (e.button !== 0 || !this.basmaAni) return;
    const mesafePx = Math.hypot(e.clientX - this.basmaAni.x, e.clientY - this.basmaAni.y);
    const gecenMs = performance.now() - this.basmaAni.t;
    this.basmaAni = null;
    if (mesafePx > 4 || gecenMs > 450) return;
    if (!this.durum.aktifHedef || !this.durum.yukluMeshler.length) return;

    const rect = this.renderer.domElement.getBoundingClientRect();
    this.fareNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.fareNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.fareNDC, this.kamera);
    const kesisimler = this.raycaster.intersectObjects(this.durum.yukluMeshler, false);
    if (!kesisimler.length) return;

    const p = this.sahneKokGrubu.worldToLocal(kesisimler[0].point.clone());
    bildirimYaz(this.el.bildirim, "");

    if (this.durum.aktifHedef === "A") {
      this.durum.noktaA = p;
      this.durum.temasA = p;
      this.durum.olcekKatsayisi = null;
      this.durum.olcekDurumu = null;
      this._hedefSec("B");
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "B") {
      this.durum.noktaB = p;
      this.durum.temasB = p;
      this.durum.olcekKatsayisi = null;
      this.durum.olcekDurumu = null;
      this._hedefSec(null);
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "OLCU_SEC_1") {
      this.durum.geciciP1 = p;
      this.durum.geciciP2 = null;
      this._hedefSec("OLCU_SEC_2");
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "OLCU_SEC_2") {
      this.durum.geciciP2 = p;
      this._hedefSec(null);
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "MANUEL_1") {
      this.durum.geciciP1 = p;
      this.durum.geciciP2 = null;
      this._hedefSec("MANUEL_2");
      this._manuelDurumGuncelle();
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "MANUEL_2") {
      this.durum.geciciP2 = p;
      this._hedefSec(null);
      this._manuelDurumGuncelle();
      this._kumpas3BSahnedeCiz({
        p1: this.durum.geciciP1,
        p2: this.durum.geciciP2,
        t1: this.durum.geciciP1,
        t2: this.durum.geciciP2,
        kip: this.el.secimManuelKip.value,
        e1: "P1",
        e2: "P2",
        ortaMetin: `${this.el.girdiManuelAd.value.trim() || "Yeni Ölçü"}: ~${this.el.girdiManuelMm.value || ""} mm`,
      });
    } else if (this.durum.aktifHedef === "CETVEL_1") {
      this.durum.cetvelBaslangic = p;
      this._hedefSec("CETVEL_2");
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "CETVEL_2") {
      const p1 = this.durum.cetvelBaslangic;
      this.durum.cetvelBaslangic = null;
      this._hedefSec("CETVEL_1");
      await this._cetvelEkle(p1, p);
    }
  }

  _otomatikAbUygula() {
    const o = this.durum.model?.onerilen_ab;
    if (!o) return;
    this.durum.noktaA = new THREE.Vector3(...o.nokta_a);
    this.durum.noktaB = new THREE.Vector3(...o.nokta_b);
    this.durum.temasA = o.temas_a ? new THREE.Vector3(...o.temas_a) : this.durum.noktaA.clone();
    this.durum.temasB = o.temas_b ? new THREE.Vector3(...o.temas_b) : this.durum.noktaB.clone();
    this.el.girdiAciklama.value = o.aciklama || "Parça toplam dış uzunluğu";
    this._hedefSec(null);
  }

  _sunucuVerisiniUygula(bilgi, ilkYukleme = false) {
    this.durum.model = bilgi;
    this.durum.cetvelKayitlari = bilgi.cetvel || [];
    if (bilgi.ekipmanlar) this._ekipmanlariCiz(bilgi.ekipmanlar);

    const onerilen = bilgi.onerilen_ab;
    if (bilgi.olcek) {
      this.durum.noktaA = new THREE.Vector3(...bilgi.olcek.nokta_a);
      this.durum.noktaB = new THREE.Vector3(...bilgi.olcek.nokta_b);
      this.durum.temasA = onerilen?.temas_a ? new THREE.Vector3(...onerilen.temas_a) : this.durum.noktaA.clone();
      this.durum.temasB = onerilen?.temas_b ? new THREE.Vector3(...onerilen.temas_b) : this.durum.noktaB.clone();
      this.durum.olcekKatsayisi = bilgi.olcek.olcek_katsayisi;
      this.durum.olcekDurumu = bilgi.olcek.durum || "olculdu";
      this.el.girdiMm.value = bilgi.olcek.gercek_mesafe_mm;
      this.el.girdiAciklama.value = bilgi.olcek.aciklama || "";
      if (ilkYukleme && this.durum.olcekDurumu === "olculdu") {
        this.durum.abDaraltildi = true;
      }
      this._hedefSec(null);
    } else {
      this.durum.olcekKatsayisi = null;
      this.durum.olcekDurumu = null;
      this.durum.abDaraltildi = false;
      this.durum.aktifSahneModu = "AB";
      this.el.girdiMm.value = "";
      this._otomatikAbUygula();
    }

    const olculer = bilgi.kumpas_plani?.olculer || [];
    if (this.durum.olcekDurumu === "olculdu" && olculer.length > 0) {
      const hedef = this._aktifKumpasOlcusuSec();
      if (hedef && (ilkYukleme || this.durum.aktifSahneModu !== "AB")) {
        this.durum.aktifSahneModu = hedef.id;
      }
    } else {
      this.durum.aktifSahneModu = "AB";
    }

    this._arayuzuGuncelle();
  }

  // ---------------------------------------------------------------- API İşlemleri
  async _olcekKaydet() {
    if (!this.durum.noktaA || !this.durum.noktaB) return;
    const mm = parseFloat(this.el.girdiMm.value);
    if (!Number.isFinite(mm) || mm <= 0) return;
    this.el.btnKaydet.disabled = true;
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/olcek`, {
        json: {
          nokta_a: [this.durum.noktaA.x, this.durum.noktaA.y, this.durum.noktaA.z],
          nokta_b: [this.durum.noktaB.x, this.durum.noktaB.y, this.durum.noktaB.z],
          gercek_mesafe_mm: mm,
          aciklama: this.el.girdiAciklama.value,
        },
      });
      this.durum.abDaraltildi = true;
      await this._modeliSahneyeYukle(veri, false);
      this._sunucuVerisiniUygula(veri, false);
      await this.uyg.projeyiYenile();
      bildirimYaz(
        this.el.bildirim,
        `Referans ölçek kaydedildi (A ↔ B = ${mm.toFixed(2)} mm). Şimdi aşağıdaki 2. karttan “AI ile Ölçülecek Yerleri 3B Modelde İşaretle” düğmesine basarak kumpas ölçümlerine başlayabilirsiniz.`,
        "basari"
      );
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
      this._arayuzuGuncelle();
    }
  }

  async _onOlcegiOnayla() {
    this.el.btnOnOlcekOnayla.disabled = true;
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/olcek/onayla`, { method: "POST" });
      this.durum.abDaraltildi = true;
      await this._modeliSahneyeYukle(veri, false);
      this._sunucuVerisiniUygula(veri, false);
      await this.uyg.projeyiYenile();
      bildirimYaz(
        this.el.bildirim,
        "Ön ölçek onaylandı. Şimdi 2. karttan AI ile ölçülecek bölgeleri 3B model üzerinde işaretleyebilirsiniz.",
        "basari"
      );
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnOnOlcekOnayla.disabled = false;
    }
  }

  async _olcekSifirla() {
    if (!confirm("Referans ölçek ve kumpas ölçüm planı sıfırlansın mı?")) return;
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/olcek`, { method: "DELETE" });
      this.durum.seciliOlcuId = null;
      this.durum.aktifSahneModu = "AB";
      await this._modeliSahneyeYukle(veri, false, true);
      this._sunucuVerisiniUygula(veri, false);
      await this.uyg.projeyiYenile();
      bildirimYaz(this.el.bildirim, "Ölçek sıfırlandı; otomatik dik A ↔ B kumpasına dönüldü.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _kareliHesapla() {
    const kareMm = parseFloat(this.el.girdiKare.value);
    if (!Number.isFinite(kareMm) || kareMm <= 0) return;
    this.el.btnKareli.disabled = true;
    this.el.btnKareli.textContent = "Analiz...";
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/olcek/kareli-kagit`, {
        json: { kare_mm: kareMm },
      });
      this._sunucuVerisiniUygula(veri, false);
      await this.uyg.projeyiYenile();
      const onMm = veri.olcek?.gercek_mesafe_mm;
      bildirimYaz(
        this.el.bildirim,
        `Kareli altlıktan ön ölçek bulundu (A ↔ B ≈ ${onMm} mm). Kumpasla doğrulayıp kaydedin veya “✓ Kareli Altlık Ön Ölçeğini Onayla” düğmesine basın.`,
        "basari"
      );
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnKareli.disabled = false;
      this.el.btnKareli.textContent = "Altlıktan Bul";
    }
  }

  async _kumpasPlaniOlustur() {
    this.durum.planlaniyor = true;
    this._kumpasPaneliniCiz();
    bildirimYaz(
      this.el.bildirim,
      "Gemini fotoğrafları ve 3B tarama ağını inceliyor; ölçülecek kritik yüzeylere 3B kumpas çeneleri yerleştiriliyor...",
      "bilgi"
    );
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/kumpas/planla`, {
        json: { ek_not: this.el.girdiAiNot.value.trim() },
      });
      this.durum.planlaniyor = false;
      this.durum.seciliOlcuId = null;
      this.durum.geciciP1 = null;
      this.durum.geciciP2 = null;
      await this._modeliSahneyeYukle(veri, false);
      const ilk = veri.kumpas_plani?.olculer?.[0];
      if (ilk) this.durum.aktifSahneModu = ilk.id;
      this._sunucuVerisiniUygula(veri, false);
      await this.uyg.projeyiYenile();
      if (ilk?.nokta_1 && ilk?.nokta_2) {
        this._kumpasaKameraOdakla(
          new THREE.Vector3(...ilk.nokta_1),
          new THREE.Vector3(...ilk.nokta_2),
          ilk.eksen_vektor
        );
      }
      const adet = veri.kumpas_plani?.olculer?.length || 0;
      bildirimYaz(
        this.el.bildirim,
        `Kumpas ölçüm planı hazır (${adet} kritik ölçü). 3B model üzerinde işaretlenen 1. ölçüden başlayabilirsiniz.`,
        "basari"
      );
    } catch (err) {
      this.durum.planlaniyor = false;
      this._kumpasPaneliniCiz();
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _kumpasOlcusuKaydet(olcuId, durum) {
    const girdi = $("girdi-siradaki-mm");
    const aletSecim = $("secim-siradaki-alet");
    const mm = parseFloat(girdi?.value);
    if (!Number.isFinite(mm) || mm <= 0) {
      bildirimYaz(this.el.bildirim, "Lütfen geçerli bir milimetre (mm) değeri girin.", "hata");
      return;
    }

    const istekGovde = {
      deger_mm: mm,
      durum,
      alet: aletSecim?.value || "Dijital kumpas",
    };
    if (this.durum.geciciP1 && this.durum.geciciP2) {
      istekGovde.nokta_1 = [this.durum.geciciP1.x, this.durum.geciciP1.y, this.durum.geciciP1.z];
      istekGovde.nokta_2 = [this.durum.geciciP2.x, this.durum.geciciP2.y, this.durum.geciciP2.z];
    }

    try {
      const veri = await istek(
        `/api/projeler/${this.durum.projeId}/kumpas/olcu/${encodeURIComponent(olcuId)}`,
        { method: "PATCH", json: istekGovde }
      );
      this.durum.geciciP1 = null;
      this.durum.geciciP2 = null;
      this.durum.seciliOlcuId = null;

      await this._modeliSahneyeYukle(veri, false);
      const kalanTahmin = (veri.kumpas_plani?.olculer || []).find((o) => o.durum === "tahmin");
      if (kalanTahmin) {
        this.durum.aktifSahneModu = kalanTahmin.id;
      }
      this._sunucuVerisiniUygula(veri, false);
      await this.uyg.projeyiYenile();

      if (kalanTahmin?.nokta_1 && kalanTahmin?.nokta_2) {
        this._kumpasaKameraOdakla(
          new THREE.Vector3(...kalanTahmin.nokta_1),
          new THREE.Vector3(...kalanTahmin.nokta_2),
          kalanTahmin.eksen_vektor
        );
        bildirimYaz(
          this.el.bildirim,
          `Ölçü kaydedildi (${mm.toFixed(2)} mm) ve dokulu 3B model kalibre edildi. Sıradaki ölçü: ${kalanTahmin.ad}.`,
          "basari"
        );
      } else {
        // İlk turdaki tüm kırmızı tahmin ölçüleri tamamlandıysa otomatik belirsizlik denetimini çalıştır!
        const denetimTuru = veri.kumpas_plani?.denetim_turu || 0;
        if (denetimTuru === 0 && veri.ai?.hazir) {
          await this._kumpasBelirsizlikDenetle(true);
        } else {
          bildirimYaz(
            this.el.bildirim,
            `Ölçü kaydedildi (${mm.toFixed(2)} mm) ve dokulu 3B model güncellendi.`,
            "basari"
          );
        }
      }
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _kumpasBelirsizlikDenetle(otomatik = false) {
    if (this.durum.denetleniyor) return;
    this.durum.denetleniyor = true;
    this.durum.seciliOlcuId = null;
    this._kumpasPaneliniCiz();
    bildirimYaz(
      this.el.bildirim,
      otomatik
        ? "Tüm ilk tur kumpas ölçüleri tamamlandı — sistem şimdi kalan tahmini bölgeleri otomatik gözden geçiriyor..."
        : "Kalibre edilen 3B ağ ve ölçülen bölgeler gözden geçiriliyor...",
      "bilgi"
    );
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/kumpas/denetle`, { method: "POST" });
      this.durum.denetleniyor = false;
      const yeniTahmin = (veri.kumpas_plani?.olculer || []).find((o) => o.durum === "tahmin");
      if (yeniTahmin) {
        this.durum.aktifSahneModu = yeniTahmin.id;
      }
      this._sunucuVerisiniUygula(veri, false);
      if (yeniTahmin?.nokta_1 && yeniTahmin?.nokta_2) {
        this._kumpasaKameraOdakla(
          new THREE.Vector3(...yeniTahmin.nokta_1),
          new THREE.Vector3(...yeniTahmin.nokta_2),
          yeniTahmin.eksen_vektor
        );
        bildirimYaz(
          this.el.bildirim,
          `Tahmin denetimi tamamlandı: doğrulama için ${veri.kumpas_plani?.son_denetim?.eklenen_olcu_sayisi || 1} ek kumpas ölçüsü işaretlendi.`,
          "uyari"
        );
      } else {
        bildirimYaz(
          this.el.bildirim,
          "Belirsizlik denetimi tamamlandı: tüm kritik bölgeler doğrulandı! “4. Baskı & Dışa Aktar →” adımına geçebilirsiniz.",
          "basari"
        );
      }
    } catch (err) {
      this.durum.denetleniyor = false;
      this._kumpasPaneliniCiz();
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _manuelKumpasKaydet() {
    if (!this.durum.geciciP1 || !this.durum.geciciP2) return;
    const ad = this.el.girdiManuelAd.value.trim();
    const mm = parseFloat(this.el.girdiManuelMm.value);
    if (!ad || !Number.isFinite(mm) || mm <= 0) return;

    this.el.btnManuelKaydet.disabled = true;
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/kumpas/manuel-ekle`, {
        json: {
          ad,
          olcum_tipi: this.el.secimManuelKip.value,
          nokta_1: [this.durum.geciciP1.x, this.durum.geciciP1.y, this.durum.geciciP1.z],
          nokta_2: [this.durum.geciciP2.x, this.durum.geciciP2.y, this.durum.geciciP2.z],
          deger_mm: mm,
        },
      });
      this.el.manuelForm.hidden = true;
      this.durum.geciciP1 = null;
      this.durum.geciciP2 = null;
      await this._modeliSahneyeYukle(veri, false);
      const son = (veri.kumpas_plani?.olculer || []).slice(-1)[0];
      if (son) this.durum.aktifSahneModu = son.id;
      this._sunucuVerisiniUygula(veri, false);
      await this.uyg.projeyiYenile();
      bildirimYaz(this.el.bildirim, `"${ad}" (${mm.toFixed(2)} mm) eklendi ve 3B ağ kalibre edildi.`, "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
      this._manuelDurumGuncelle();
    }
  }

  async _kumpasOlcusuSil(olcuId) {
    try {
      const veri = await istek(
        `/api/projeler/${this.durum.projeId}/kumpas/olcu/${encodeURIComponent(olcuId)}`,
        { method: "DELETE" }
      );
      if (this.durum.seciliOlcuId === olcuId) this.durum.seciliOlcuId = null;
      if (this.durum.aktifSahneModu === olcuId) this.durum.aktifSahneModu = "AB";
      await this._modeliSahneyeYukle(veri, false);
      this._sunucuVerisiniUygula(veri, false);
      await this.uyg.projeyiYenile();
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _cetvelEkle(p1, p2) {
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/cetvel`, {
        json: { nokta_1: [p1.x, p1.y, p1.z], nokta_2: [p2.x, p2.y, p2.z] },
      });
      this.durum.cetvelKayitlari = veri.cetvel;
      this._arayuzuGuncelle();
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _cetvelSil(id) {
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/cetvel/${id}`, { method: "DELETE" });
      this.durum.cetvelKayitlari = veri.cetvel;
      this._arayuzuGuncelle();
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _cetvelTumunuSil() {
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/cetvel`, { method: "DELETE" });
      this.durum.cetvelKayitlari = veri.cetvel;
      this._arayuzuGuncelle();
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }
}
