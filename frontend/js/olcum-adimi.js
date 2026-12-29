/**
 * 4. Ölçüm ve Katmanlı AI CAD Taslak adımı (olcum-adimi.js)
 * - Solda temizlenmiş 3D tarama ağı, sağda katmanlı build123d CAD taslağı (STL).
 * - Adım adım "Sıradaki Ölçü" rehberi: kırmızı (Tahmin) kalan ölçüleri tek tek sorar.
 * - Katmanlı "Bozmadan Düzelt" sistemi: önceki kilitli katmanlara ve yeşil ölçülere dokunmadan
 *   yeni özellik katmanı ekler veya yalnızca seçilen tek katmanı düzeltir.
 * - Gerçek CAD–Tarama sapma (mm) raporu ve "Ekipmanlarım" profili.
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";
import { istek, kacis, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);

class MiniSahne {
  constructor(kapsayici) {
    this.kapsayici = kapsayici;
    this.sahne = new THREE.Scene();
    const arka =
      getComputedStyle(document.documentElement).getPropertyValue("--renk-sahne-arkaplan").trim() ||
      "#14171c";
    this.sahne.background = new THREE.Color(arka);
    this.kamera = new THREE.PerspectiveCamera(40, 1, 0.001, 5000);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.kapsayici.appendChild(this.renderer.domElement);

    this.kontroller = new OrbitControls(this.kamera, this.renderer.domElement);
    this.kontroller.enableDamping = true;
    this.kontroller.dampingFactor = 0.08;

    this.sahne.add(new THREE.AmbientLight(0xffffff, 0.85));
    const l1 = new THREE.DirectionalLight(0xffffff, 1.1);
    l1.position.set(1, 2, 1.5);
    this.sahne.add(l1);
    const l2 = new THREE.DirectionalLight(0xdbeafe, 0.55);
    l2.position.set(-1.5, 1, -1);
    this.sahne.add(l2);

    this.kok = null;
    this.izgara = null;
    new ResizeObserver(() => this.boyutla()).observe(this.kapsayici);
  }

  boyutla() {
    const w = this.kapsayici.clientWidth;
    const h = this.kapsayici.clientHeight;
    if (!w || !h) return;
    this.kamera.aspect = w / h;
    this.kamera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  temizle() {
    if (this.kok) {
      this.sahne.remove(this.kok);
      this.kok = null;
    }
    if (this.izgara) {
      this.sahne.remove(this.izgara);
      this.izgara = null;
    }
  }

  yerlestir(nesne) {
    this.temizle();
    this.sahne.add(nesne);
    this.kok = nesne;

    const kutu = new THREE.Box3().setFromObject(nesne);
    const merkez = new THREE.Vector3();
    const boyut = new THREE.Vector3();
    kutu.getCenter(merkez);
    kutu.getSize(boyut);
    const r = Math.max(boyut.x, boyut.y, boyut.z, 0.05) * 0.5;

    this.izgara = new THREE.GridHelper(r * 3.4, 16, 0x3b4252, 0x232832);
    this.izgara.position.set(merkez.x, kutu.min.y - r * 0.01, merkez.z);
    this.sahne.add(this.izgara);

    this.kamera.near = Math.max(r * 0.002, 0.0005);
    this.kamera.far = Math.max(r * 60, 50);
    this.kamera.updateProjectionMatrix();
    this.kontroller.target.copy(merkez);
    this.kamera.position.set(merkez.x + r * 1.65, merkez.y + r * 1.5, merkez.z + r * 1.65);
    this.kontroller.update();
  }

  ciz() {
    this.kontroller.update();
    this.renderer.render(this.sahne, this.kamera);
  }
}

export class OlcumAdimi {
  constructor(uygulama) {
    this.uyg = uygulama;
    this.el = {
      bolum: $("adim-olcum"),
      bildirim: $("olcum-bildirim"),
      aiDurumRozet: $("ai-durum-rozet"),
      btnDisaAktaraGec: $("btn-disa-aktara-gec"),
      aiAnahtarUyari: $("ai-anahtar-uyari"),
      girdiEkNot: $("girdi-ai-not"),
      btnAnaliz: $("btn-ai-analiz"),
      solCanvas: $("olcum-sol-canvas"),
      sagCanvas: $("olcum-sag-canvas"),
      sagBos: $("olcum-sag-bos"),
      btnCadTel: $("btn-cad-tel"),
      siradakiKart: $("siradaki-olcu-karti"),
      olcuIlerlemeRozet: $("olcu-ilerleme-rozet"),
      siradakiIcerik: $("siradaki-olcu-icerik"),
      katmanKarti: $("katman-karti"),
      hedefKatmanNotu: $("hedef-katman-notu"),
      girdiRevize: $("girdi-revize"),
      btnRevize: $("btn-revize-uygula"),
      btnGeriAl: $("btn-cad-geri-al"),
      btnRevizeIptal: $("btn-revize-iptal"),
      katmanListesi: $("katman-listesi"),
      sapmaKarti: $("sapma-karti"),
      sapmaRozet: $("sapma-rozet"),
      sapmaIcerik: $("sapma-icerik"),
      ozetKart: $("ai-ozet-karti"),
      ozetMetin: $("ai-ozet-metin"),
      ozetBoyut: $("ai-ozet-boyut"),
      varsayimKarti: $("ai-varsayim-karti"),
      varsayimListesi: $("ai-varsayim-listesi"),
      paramKarti: $("ai-param-karti"),
      paramListesi: $("ai-param-listesi"),
      ekipmanListesi: $("ekipman-listesi"),
      kodKarti: $("ai-kod-karti"),
      baglamOzeti: $("ai-baglam-ozeti"),
      kodIcerik: $("ai-kod-icerik"),
      ozetGorsel: $("ai-ozet-gorsel"),
      cadGorsel: $("ai-cad-gorsel"),
    };
    this.acik = false;
    this.projeId = null;
    this.taslak = null;
    this.ekipmanlar = { tum: [], secili: [] };
    this.hedefKatmanId = null;
    this.cadTelModu = false;
    this.cadMesh = null;
    this.sahnelerKuruldu = false;
    this.animId = null;

    this.el.btnAnaliz.addEventListener("click", () => this.analizBaslat());
    this.el.btnRevize.addEventListener("click", () => this.revizeBaslat());
    this.el.btnGeriAl.addEventListener("click", () => this.geriAl());
    this.el.btnRevizeIptal.addEventListener("click", () => this._hedefKatmanSec(null));

    this.el.btnCadTel.addEventListener("click", () => {
      this.cadTelModu = !this.cadTelModu;
      this.el.btnCadTel.classList.toggle("secili", this.cadTelModu);
      if (this.cadMesh?.material) this.cadMesh.material.wireframe = this.cadTelModu;
    });

    this.el.siradakiIcerik.addEventListener("click", (e) => {
      const k = e.target.closest("[data-siradaki-kaydet]");
      if (k) this.siradakiKaydet(k.dataset.siradakiKaydet, "olculdu");
      const d = e.target.closest("[data-siradaki-deneme]");
      if (d) this.siradakiKaydet(d.dataset.siradakiDeneme, "deneme");
    });

    this.el.katmanListesi.addEventListener("click", (e) => {
      const duzelt = e.target.closest("[data-katman-duzelt]");
      if (duzelt) this._hedefKatmanSec(duzelt.dataset.katmanDuzelt);
      const kilit = e.target.closest("[data-katman-kilit]");
      if (kilit) this.katmanKilitDegistir(kilit.dataset.katmanKilit, kilit.dataset.yeniKilit === "1");
      const sil = e.target.closest("[data-katman-sil]");
      if (sil) this.katmanSil(sil.dataset.katmanSil);
    });
    this.el.katmanListesi.addEventListener("change", (e) => {
      const cb = e.target.closest("[data-katman-aktif]");
      if (cb) this.katmanDurumDegistir(cb.dataset.katmanAktif, cb.checked);
    });

    this.el.paramListesi.addEventListener("click", (e) => {
      const kaydet = e.target.closest("[data-param-kaydet]");
      if (kaydet) this.parametreKaydet(kaydet.dataset.paramKaydet, "olculdu");
      const deneme = e.target.closest("[data-param-deneme]");
      if (deneme) this.parametreKaydet(deneme.dataset.paramDeneme, "deneme");
    });
    this.el.varsayimListesi.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-varsayim-id]");
      if (btn) this.varsayimKarar(btn.dataset.varsayimId, btn.dataset.karar);
    });
    this.el.ekipmanListesi.addEventListener("change", () => this.ekipmanlariKaydet());
    this.el.aiAnahtarUyari.addEventListener("click", (e) => {
      if (e.target.closest("[data-ayarlar-ac]")) this.uyg.ayarlarModalAc?.();
    });
  }

  async ayarlarGuncellendi() {
    if (!this.acik || !this.projeId) return;
    try {
      const cadBilgi = await istek(`/api/projeler/${this.projeId}/cad`);
      await this._cadVerisiniCiz(cadBilgi);
    } catch {
      /* sessiz */
    }
  }

  _sahneleriKur() {
    if (this.sahnelerKuruldu) return;
    this.sahnelerKuruldu = true;
    this.solSahne = new MiniSahne(this.el.solCanvas);
    this.sagSahne = new MiniSahne(this.el.sagCanvas);
  }

  _dongu() {
    if (this.animId) return;
    const adim = () => {
      if (!this.acik) return;
      this.animId = requestAnimationFrame(adim);
      this.solSahne.ciz();
      this.sagSahne.ciz();
    };
    this.animId = requestAnimationFrame(adim);
  }

  async goster(proje) {
    this._sahneleriKur();
    this.acik = true;
    this.projeId = proje.id;
    this.hedefKatmanId = null;
    this.el.bolum.hidden = false;
    bildirimYaz(this.el.bildirim, "");
    this.solSahne.boyutla();
    this.sagSahne.boyutla();
    this._dongu();

    try {
      const [modelBilgi, cadBilgi] = await Promise.all([
        istek(`/api/projeler/${proje.id}/model`),
        istek(`/api/projeler/${proje.id}/cad`),
      ]);
      if (!this.acik || this.projeId !== proje.id) return;
      await this._taramayiYukle(modelBilgi);
      await this._cadVerisiniCiz(cadBilgi);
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

  async _taramayiYukle(bilgi) {
    const objUrl = bilgi.zemin_temizlendi ? bilgi.temiz_obj_url : bilgi.ham_obj_url;
    const objYukleyici = new OBJLoader();
    if (bilgi.mtl_url) {
      const mtl = new MTLLoader();
      mtl.setResourcePath(bilgi.dosya_taban_url);
      const mats = await mtl.loadAsync(bilgi.mtl_url);
      mats.preload();
      objYukleyici.setMaterials(mats);
    }
    const nesne = await objYukleyici.loadAsync(objUrl);
    nesne.traverse((c) => {
      if (!c.isMesh) return;
      const duzelt = (m) => {
        if (!m) return;
        if (m.color) m.color.setHex(0xffffff);
        if (m.map) m.map.colorSpace = THREE.SRGBColorSpace;
        m.side = THREE.DoubleSide;
      };
      if (Array.isArray(c.material)) c.material.forEach(duzelt);
      else duzelt(c.material);
    });
    this.solSahne.yerlestir(nesne);
  }

  async _stlYukle(stlUrl) {
    if (!stlUrl) {
      this.sagSahne.temizle();
      this.cadMesh = null;
      this.el.sagBos.hidden = false;
      return;
    }
    const stl = new STLLoader();
    const geo = await stl.loadAsync(stlUrl);
    geo.computeVertexNormals();
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshStandardMaterial({
      color: 0xcbd5e1,
      roughness: 0.42,
      metalness: 0.18,
      wireframe: this.cadTelModu,
    });
    this.cadMesh = new THREE.Mesh(geo, mat);
    this.sagSahne.yerlestir(this.cadMesh);
    this.el.sagBos.hidden = true;
  }

  _hedefKatmanSec(id) {
    this.hedefKatmanId = id;
    if (!id) {
      this.el.hedefKatmanNotu.hidden = true;
      this.el.btnRevizeIptal.hidden = true;
      this.el.btnRevize.textContent = "Bozmadan Ekle / Düzelt";
      return;
    }
    const k = (this.taslak?.katmanlar || []).find((x) => x.id === id);
    this.el.hedefKatmanNotu.textContent = `Hedef katman: "${k?.ad || id}" — yalnızca bu katman güncellenecek, diğer katmanlar değişmeyecek.`;
    this.el.hedefKatmanNotu.hidden = false;
    this.el.btnRevizeIptal.hidden = false;
    this.el.btnRevize.textContent = "Sadece Bu Katmanı Düzelt";
    this.el.girdiRevize.focus();
  }

  _ekipmanlariCiz(ekipman) {
    if (!ekipman) return;
    this.ekipmanlar = ekipman;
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

  _siradakiOlcuyuCiz(params) {
    if (!params.length) {
      this.el.siradakiKart.hidden = true;
      return;
    }
    this.el.siradakiKart.hidden = false;
    const olculen = params.filter((p) => p.durum === "olculdu").length;
    const deneme = params.filter((p) => p.durum === "deneme").length;
    const bekleyen = params.find((p) => p.durum === "tahmin");

    if (!bekleyen) {
      this.el.olcuIlerlemeRozet.className = "rozet rozet-olculdu";
      this.el.olcuIlerlemeRozet.textContent = `${olculen}/${params.length} Tamam`;
      this.el.siradakiIcerik.innerHTML = `
        <div class="bildirim-kutusu bildirim-basari">
          Kırmızı (tahmin) ölçü kalmadı. ${olculen} ölçü kesinleşti${deneme ? `, ${deneme} ölçü baskıyla denenecek` : ""}.
        </div>`;
      return;
    }

    const siraNo = olculen + deneme + 1;
    this.el.olcuIlerlemeRozet.className = "rozet rozet-tahmin";
    this.el.olcuIlerlemeRozet.textContent = `Ölçü ${siraNo} / ${params.length}`;
    const aletSecenekleri = (this.ekipmanlar.secili?.length ? this.ekipmanlar.secili : ["Dijital kumpas", "Cetvel"])
      .map((a) => `<option value="${kacis(a)}">${kacis(a)}</option>`)
      .join("");

    this.el.siradakiIcerik.innerHTML = `
      <div class="siradaki-baslik">${kacis(bekleyen.ad)}</div>
      <p class="yardimci-yazi">${kacis(bekleyen.aciklama)}</p>
      <p class="yardimci-yazi"><strong>Önerilen yöntem:</strong> ${kacis(bekleyen.olcum_yontemi)}</p>
      <div class="alan-grubu" style="margin-top:6px">
        <div class="girdi-satiri">
          <input id="girdi-siradaki-mm" type="number" step="0.05" min="0.05" value="${bekleyen.deger_mm}" />
          <span class="birim-eki">mm</span>
        </div>
        <select id="secim-siradaki-alet" class="metin-girdi" style="font-size:12px;padding:6px 8px">
          ${aletSecenekleri}
        </select>
      </div>
      <div class="nokta-secim-satiri iki-sutun" style="margin-top:6px">
        <button type="button" class="dugme dugme-ana dugme-kucuk" data-siradaki-kaydet="${kacis(bekleyen.id)}">
          Ölçtüm → Sıradaki
        </button>
        <button type="button" class="dugme dugme-kucuk" data-siradaki-deneme="${kacis(bekleyen.id)}">
          Ölçemiyorum (Sarı)
        </button>
      </div>`;
  }

  async _cadVerisiniCiz(veri) {
    const ai = veri.ai;
    this.taslak = veri.taslak;
    this._ekipmanlariCiz(veri.ekipmanlar);

    this.el.aiDurumRozet.className = `rozet ${ai.hazir ? "rozet-olculdu" : "rozet-tahmin"}`;
    this.el.aiDurumRozet.textContent = ai.hazir
      ? `Gemini hazır (${ai.model})`
      : "API anahtarı eksik";
    this.el.aiAnahtarUyari.hidden = ai.hazir;
    if (!ai.hazir) {
      this.el.aiAnahtarUyari.innerHTML =
        `Gemini API anahtarı tanımlı değil. Sağ üstteki <button type="button" class="baglanti-dugme" data-ayarlar-ac>⚙ AI Ayarları</button> penceresinden anahtarınızı kaydedin.`;
    }
    this.el.btnAnaliz.disabled = !ai.hazir;
    this.el.btnRevize.disabled = !ai.hazir;
    const gecmisSayisi = veri.gecmis_sayisi || 0;
    this.el.btnGeriAl.disabled = gecmisSayisi === 0;
    this.el.btnGeriAl.textContent = gecmisSayisi > 0 ? `↩ Geri Al (${gecmisSayisi})` : "↩ Geri Al";
    this.el.btnAnaliz.textContent = this.taslak
      ? "Sıfırdan Yeniden Analiz Et"
      : "AI ile Parçayı Analiz Et ve Taslak Üret";
    if (this.el.btnDisaAktaraGec) {
      this.el.btnDisaAktaraGec.hidden = !this.taslak;
      this.el.btnDisaAktaraGec.href = `#/proje/${this.projeId}/disa-aktar`;
    }

    if (!this.taslak) {
      await this._stlYukle(null);
      this.el.siradakiKart.hidden = true;
      this.el.katmanKarti.hidden = true;
      this.el.sapmaKarti.hidden = true;
      this.el.ozetKart.hidden = true;
      this.el.varsayimKarti.hidden = true;
      this.el.paramKarti.hidden = true;
      this.el.kodKarti.hidden = true;
      return;
    }

    await this._stlYukle(this.taslak.stl_url);

    // Sıradaki ölçü rehberi
    const params = this.taslak.parametreler || [];
    this._siradakiOlcuyuCiz(params);

    // Katmanlar (bozmadan düzeltme)
    const katmanlar = this.taslak.katmanlar || [];
    this.el.katmanKarti.hidden = false;
    this._hedefKatmanSec(this.hedefKatmanId);
    this.el.katmanListesi.innerHTML = katmanlar
      .map(
        (k, idx) => `
      <li class="katman-oge">
        <div class="belirsizlik-ust">
          <label class="onay-kutusu">
            <input type="checkbox" data-katman-aktif="${kacis(k.id)}" ${k.aktif !== false ? "checked" : ""} />
            <span><strong>${idx + 1}. ${kacis(k.ad)}</strong></span>
          </label>
          <button type="button" class="metin-dugme" data-katman-kilit="${kacis(k.id)}" data-yeni-kilit="${k.kilitli ? "0" : "1"}"
            title="Kilitli katmanın kodu revizyonda değiştirilemez">
            ${k.kilitli ? "🔒 Kilitli" : "🔓 Açık"}
          </button>
        </div>
        <div class="yardimci-yazi">${kacis(k.aciklama)}</div>
        <div class="varsayim-dugmeler">
          <button type="button" class="dugme dugme-kucuk" data-katman-duzelt="${kacis(k.id)}">Sadece Bunu Düzelt</button>
          ${katmanlar.length > 1 ? `<button type="button" class="dugme dugme-kucuk dugme-tehlike" data-katman-sil="${kacis(k.id)}">Sil</button>` : ""}
        </div>
      </li>`
      )
      .join("");

    // CAD - Tarama sapma kartı
    const s = this.taslak.sapma;
    this.el.sapmaKarti.hidden = !s;
    if (s) {
      const iyiMi = s.ortalama_mm <= 1.2;
      this.el.sapmaRozet.className = `rozet ${iyiMi ? "rozet-olculdu" : "rozet-tahmin"}`;
      this.el.sapmaRozet.textContent = `Ort. ${s.ortalama_mm} mm`;
      this.el.sapmaIcerik.innerHTML = `
        <div>Ortalama yüzey farkı: <strong>${s.ortalama_mm} mm</strong> • En büyük (%98): <strong>${s.en_buyuk_mm} mm</strong></div>
        <div style="margin-top:4px">En çok sapan bölge: <strong>${kacis(s.en_cok_sapan_bolge)}</strong></div>`;
    }

    // Özet
    this.el.ozetKart.hidden = false;
    this.el.ozetMetin.textContent = this.taslak.parca_ozeti || "";
    const b = this.taslak.cad_sonuc?.boyut_mm;
    const h = this.taslak.cad_sonuc?.hacim_mm3;
    this.el.ozetBoyut.textContent = b
      ? `CAD kutusu: ${b[0]} × ${b[1]} × ${b[2]} mm • Hacim: ${h} mm³`
      : "";

    // Varsayımlar
    const varsayimlar = this.taslak.varsayimlar || [];
    this.el.varsayimKarti.hidden = varsayimlar.length === 0;
    this.el.varsayimListesi.innerHTML = varsayimlar
      .map(
        (v) => `
      <li class="varsayim-oge">
        <div class="varsayim-soru">${kacis(v.soru)}</div>
        <div class="yardimci-yazi">${kacis(v.aciklama)}</div>
        <div class="varsayim-dugmeler">
          <button type="button" class="dugme dugme-kucuk ${v.karar === "evet" ? "dugme-secili" : ""}"
            data-varsayim-id="${kacis(v.id)}" data-karar="evet">Evet</button>
          <button type="button" class="dugme dugme-kucuk ${v.karar === "hayir" ? "dugme-secili" : ""}"
            data-varsayim-id="${kacis(v.id)}" data-karar="hayir">Hayır, ayrı ölçeceğim</button>
        </div>
      </li>`
      )
      .join("");

    // Tüm parametreler
    this.el.paramKarti.hidden = false;
    this.el.paramListesi.innerHTML = params
      .map((p) => {
        const rozet =
          p.durum === "olculdu"
            ? `<span class="rozet rozet-olculdu">Ölçüldü</span>`
            : p.durum === "deneme"
            ? `<span class="rozet rozet-deneme">Baskıyla denenecek</span>`
            : `<span class="rozet rozet-tahmin">Tahmin</span>`;
        const aletNotu = p.kullanilan_alet ? ` • Alet: ${kacis(p.kullanilan_alet)}` : "";
        return `
        <li class="param-oge">
          <div class="belirsizlik-ust">
            <span>${kacis(p.ad)}</span>
            ${rozet}
          </div>
          <div class="yardimci-yazi">${kacis(p.aciklama)}${aletNotu}</div>
          <div class="param-satir">
            <div class="girdi-satiri">
              <input type="number" step="0.05" min="0.05" value="${p.deger_mm}" data-param-girdi="${kacis(p.id)}" />
              <span class="birim-eki">mm</span>
            </div>
            <button type="button" class="dugme dugme-ana dugme-kucuk" data-param-kaydet="${kacis(p.id)}">Ölçtüm</button>
            <button type="button" class="dugme dugme-kucuk" data-param-deneme="${kacis(p.id)}" title="Ölçülemiyor">?</button>
          </div>
        </li>`;
      })
      .join("");

    this.el.kodKarti.hidden = false;
    this.el.kodIcerik.textContent = this.taslak.build123d_kodu || "";
    this._baglamOzetiniCiz();
    if (this.taslak.ozet_gorsel_url) {
      this.el.ozetGorsel.src = this.taslak.ozet_gorsel_url;
      this.el.ozetGorsel.hidden = false;
    }
    if (this.taslak.cad_gorsel_url) {
      this.el.cadGorsel.src = this.taslak.cad_gorsel_url;
      this.el.cadGorsel.hidden = false;
    } else {
      this.el.cadGorsel.hidden = true;
    }
  }

  projeBilgisiGuncellendi() {
    if (this.taslak) this._baglamOzetiniCiz();
  }

  _baglamOzetiniCiz() {
    const bg = this.taslak?.ai_baglam_ozeti;
    if (!bg) {
      this.el.baglamOzeti.textContent = "";
      return;
    }
    const sonAciklama = (bg.parca_aciklamasi || "").trim();
    const guncelAciklama = (this.uyg.proje?.aciklama || "").trim();
    let aciklamaBilgisi = sonAciklama
      ? `Parça açıklaması (“${kacis(sonAciklama)}”)`
      : "Parça açıklaması (son analizde girilmemişti)";
    if (guncelAciklama && guncelAciklama !== sonAciklama) {
      aciklamaBilgisi += ` • Yeni açıklama hazır, sonraki AI çağrısında gönderilecek: “${kacis(guncelAciklama)}”`;
    }
    this.el.baglamOzeti.innerHTML =
      `<div><strong>AI'ya gönderilen veriler:</strong> ` +
      `Parça adı (${kacis(bg.parca_adi)}), ${aciklamaBilgisi}, ` +
      `${bg.gonderilen_gercek_foto_sayisi} gerçek fotoğraf, ` +
      `4 açılı tarama${bg.mevcut_cad_4aci_gorseli ? " + 4 açılı mevcut CAD" : ""}, ` +
      `${bg.tespit_edilen_ust_oyuk_sayisi} üst oyuk / ${bg.tespit_edilen_alt_delik_sayisi} alt delik sayısal tablosu` +
      `${bg.cetvel_olcumleri?.length ? `, Cetvel (${kacis(bg.cetvel_olcumleri.join(", "))})` : ""}` +
      `${bg.baski_gunlugu_kayit_sayisi ? `, Baskı günlüğü (${bg.baski_gunlugu_kayit_sayisi} kayıt)` : ""}, ` +
      `Ekipmanlar (${kacis((bg.ekipmanlar || []).join(", "))}).</div>`;
  }

  async analizBaslat() {
    if (
      this.taslak &&
      !confirm("Sıfırdan yeniden analiz yapılırsa mevcut katmanlar ve ölçüler sıfırlanır. Önceki modeli bozmadan düzeltmek için sağdaki 'Özellik Katmanları' kutusunu kullanabilirsiniz. Yine de sıfırdan başlansın mı?")
    ) {
      return;
    }
    this.el.btnAnaliz.disabled = true;
    this.el.btnAnaliz.textContent = "Gemini analiz ediyor...";
    bildirimYaz(this.el.bildirim, "Parça görüntüleri Gemini'ye gönderiliyor, katmanlı build123d taslağı oluşturuluyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/analiz`, {
        json: { ek_not: this.el.girdiEkNot.value.trim() },
      });
      this.hedefKatmanId = null;
      await this._cadVerisiniCiz(veri);
      bildirimYaz(this.el.bildirim, `Katmanlı CAD taslağı üretildi (${veri.taslak.katmanlar.length} katman, ${veri.taslak.parametreler.length} parametre).`, "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
      this.el.btnAnaliz.disabled = false;
      this.el.btnAnaliz.textContent = "AI ile Parçayı Analiz Et ve Taslak Üret";
    }
  }

  async revizeBaslat() {
    const metin = this.el.girdiRevize.value.trim();
    if (metin.length < 3) {
      bildirimYaz(this.el.bildirim, "Lütfen ne ekleneceğini veya düzeltileceğini kısaca yazın.", "hata");
      return;
    }
    this.el.btnRevize.disabled = true;
    this.el.btnRevize.textContent = "Katman üretiliyor...";
    bildirimYaz(this.el.bildirim, "Önceki kilitli katmanlar korunarak yeni katman oluşturuluyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/revize`, {
        json: { duzeltme: metin, hedef_katman_id: this.hedefKatmanId },
      });
      this.el.girdiRevize.value = "";
      this.hedefKatmanId = null;
      await this._cadVerisiniCiz(veri);
      bildirimYaz(
        this.el.bildirim,
        veri.taslak.son_revizyon_notu || "Yeni katman eklendi; önceki katmanlar ve yeşil ölçüler korundu.",
        "basari"
      );
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnRevize.disabled = false;
      this._hedefKatmanSec(this.hedefKatmanId);
    }
  }

  async katmanKilitDegistir(id, kilitli) {
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/katman/${encodeURIComponent(id)}`, {
        method: "PATCH",
        json: { kilitli },
      });
      await this._cadVerisiniCiz(veri);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async geriAl() {
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/geri-al`, { method: "POST" });
      await this._cadVerisiniCiz(veri);
      bildirimYaz(this.el.bildirim, "Son değişiklik geri alındı.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async katmanDurumDegistir(id, aktif) {
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/katman/${encodeURIComponent(id)}`, {
        method: "PATCH",
        json: { aktif },
      });
      await this._cadVerisiniCiz(veri);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async katmanSil(id) {
    if (!confirm("Bu katman kaldırılsın mı? Diğer katmanlar korunacak.")) return;
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/katman/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      if (this.hedefKatmanId === id) this.hedefKatmanId = null;
      await this._cadVerisiniCiz(veri);
      bildirimYaz(this.el.bildirim, "Katman kaldırıldı ve CAD modeli güncellendi.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async siradakiKaydet(paramId, durum) {
    const mm = parseFloat($("girdi-siradaki-mm")?.value);
    const alet = $("secim-siradaki-alet")?.value || null;
    if (!Number.isFinite(mm) || mm <= 0) {
      bildirimYaz(this.el.bildirim, "Geçerli bir milimetre değeri girin.", "hata");
      return;
    }
    await this._parametreGonder(paramId, mm, durum, alet);
  }

  async parametreKaydet(paramId, durum) {
    const girdi = this.el.paramListesi.querySelector(`[data-param-girdi="${CSS.escape(paramId)}"]`);
    const mm = parseFloat(girdi?.value);
    if (!Number.isFinite(mm) || mm <= 0) {
      bildirimYaz(this.el.bildirim, "Sıfırdan büyük bir milimetre değeri girin.", "hata");
      return;
    }
    const varsayilanAlet = this.ekipmanlar.secili?.[0] || "Dijital kumpas";
    await this._parametreGonder(paramId, mm, durum, varsayilanAlet);
  }

  async _parametreGonder(paramId, mm, durum, alet) {
    bildirimYaz(this.el.bildirim, "build123d modeli güncelleniyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/parametre/${encodeURIComponent(paramId)}`, {
        method: "PATCH",
        json: { deger_mm: mm, durum, alet },
      });
      await this._cadVerisiniCiz(veri);
      bildirimYaz(this.el.bildirim, `Ölçü kaydedildi ve 3D CAD güncellendi (${mm} mm).`, "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async varsayimKarar(id, karar) {
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/varsayim/${encodeURIComponent(id)}`, {
        method: "PATCH",
        json: { karar },
      });
      await this._cadVerisiniCiz(veri);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async ekipmanlariKaydet() {
    const secili = Array.from(this.el.ekipmanListesi.querySelectorAll("input:checked")).map((i) => i.value);
    try {
      const veri = await istek("/api/ekipmanlar", { method: "PUT", json: { secili } });
      this.ekipmanlar = veri;
      if (this.taslak) this._siradakiOlcuyuCiz(this.taslak.parametreler || []);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }
}
