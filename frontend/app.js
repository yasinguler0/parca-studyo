/**
 * Parça Stüdyosu — Aşama 2 İstemci Kodu
 * - Otomatik zemin (kâğıt) temizlenmiş 3D modeli varsayılan olarak açar (istenirse tek tıkla kâğıtlı ham model gösterilir).
 * - Henüz ölçek yoksa parçanın en uzun dış kenarına (A ↔ B) otomatik odaklanır.
 * - Kareli kâğıt (örn. 5 mm) dokusundan ön-ölçek tahmini ("Tahmin" rozetiyle) veya kumpas ölçüsü ("Ölçüldü" rozetiyle) destekler.
 * - Belirsizlik listesinde hangi ölçülerin kesin, hangilerinin tahmin kaldığını canlı gösterir.
 */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";

const durum = {
  tarama: null,
  kagitGizli: true,
  aktifHedef: null, // null | "A" | "B" | "C" | "D"
  noktaA: null,
  noktaB: null,
  noktaC: null,
  noktaD: null,
  olcekKatsayisi: null,
  olcekDurumu: null, // null | "tahmin" | "olculdu"
  gorunumModu: "dokulu",
  modelMerkezi: new THREE.Vector3(),
  modelYaricapi: 0.25,
  yukluMeshler: [],
};

const el = {
  kapsayici: document.getElementById("canvas-kapsayici"),
  etiketKatmani: document.getElementById("etiket-katmani"),
  yuklemeKatmani: document.getElementById("yukleme-katmani"),
  aktifDosyaBilgisi: document.getElementById("aktif-dosya-bilgisi"),
  ustOlcekRozeti: document.getElementById("ust-olcek-rozeti"),
  ustOlcekMetni: document.getElementById("ust-olcek-metni"),
  bilgiKose: document.getElementById("bilgi-kose"),
  bilgiUcgen: document.getElementById("bilgi-ucgen"),
  bilgiZemin: document.getElementById("bilgi-zemin"),
  bilgiDurum: document.getElementById("bilgi-durum"),
  bildirim: document.getElementById("bildirim-kutusu"),
  abDurumRozeti: document.getElementById("ab-durum-rozeti"),
  btnOtoAb: document.getElementById("btn-oto-ab"),
  btnHedefA: document.getElementById("btn-hedef-a"),
  btnHedefB: document.getElementById("btn-hedef-b"),
  degerNoktaA: document.getElementById("deger-nokta-a"),
  degerNoktaB: document.getElementById("deger-nokta-b"),
  degerHamMesafe: document.getElementById("deger-ham-mesafe"),
  girdiGercekMm: document.getElementById("girdi-gercek-mm"),
  girdiAciklama: document.getElementById("girdi-aciklama"),
  btnOlcekKaydet: document.getElementById("btn-olcek-kaydet"),
  btnOlcekSifirla: document.getElementById("btn-olcek-sifirla"),
  girdiKareMm: document.getElementById("girdi-kare-mm"),
  btnKareliHesapla: document.getElementById("btn-kareli-hesapla"),
  belirsizlikListesi: document.getElementById("belirsizlik-listesi"),
  btnHedefCd: document.getElementById("btn-hedef-cd"),
  btnCdTemizle: document.getElementById("btn-cd-temizle"),
  degerCdMesafe: document.getElementById("deger-cd-mesafe"),
  btnKagitGizle: document.getElementById("btn-kagit-gizle"),
  btnIzgara: document.getElementById("btn-izgara"),
  btnKameraSifirla: document.getElementById("btn-kamera-sifirla"),
  btnKlasorAc: document.getElementById("btn-klasor-ac"),
  klasorCubugu: document.getElementById("klasor-cubugu"),
  girdiKlasorYolu: document.getElementById("girdi-klasor-yolu"),
  btnKlasorYukle: document.getElementById("btn-klasor-yukle"),
  btnKlasorKapat: document.getElementById("btn-klasor-kapat"),
  calismaAlani: document.getElementById("calisma-alani"),
};

// --- Three.js Sahnesi ---
const sahne = new THREE.Scene();
const sahneArkaplan =
  getComputedStyle(document.documentElement).getPropertyValue("--renk-sahne-arkaplan").trim() ||
  "#14171c";
sahne.background = new THREE.Color(sahneArkaplan);

const kamera = new THREE.PerspectiveCamera(40, 1, 0.001, 200);
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
el.kapsayici.appendChild(renderer.domElement);

const kontroller = new OrbitControls(kamera, renderer.domElement);
kontroller.enableDamping = true;
kontroller.dampingFactor = 0.08;
kontroller.screenSpacePanning = true;

sahne.add(new THREE.AmbientLight(0xffffff, 0.9));
const anaIsik = new THREE.DirectionalLight(0xffffff, 1.15);
anaIsik.position.set(2, 4, 3);
sahne.add(anaIsik);
const dolguIsigi = new THREE.DirectionalLight(0xdbeafe, 0.55);
dolguIsigi.position.set(-3, 2, -2);
sahne.add(dolguIsigi);

let zeminIzgarasi = null;
let yukluKokNesne = null;
const isaretGrubu = new THREE.Group();
sahne.add(isaretGrubu);

const matGriMateryal = new THREE.MeshStandardMaterial({
  color: 0xb8c0cc,
  roughness: 0.55,
  metalness: 0.08,
  side: THREE.DoubleSide,
});

function kureOlustur(renkHex) {
  const geo = new THREE.SphereGeometry(1, 24, 24);
  const mat = new THREE.MeshBasicMaterial({
    color: renkHex,
    depthTest: false,
    transparent: true,
    opacity: 0.95,
  });
  const m = new THREE.Mesh(geo, mat);
  m.renderOrder = 12;
  m.visible = false;
  isaretGrubu.add(m);
  return m;
}

function cizgiOlustur(renkHex) {
  const geo = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(),
    new THREE.Vector3(),
  ]);
  const mat = new THREE.LineDashedMaterial({
    color: renkHex,
    dashSize: 0.015,
    gapSize: 0.01,
    depthTest: false,
    transparent: true,
    opacity: 0.95,
  });
  const cizgi = new THREE.Line(geo, mat);
  cizgi.renderOrder = 11;
  cizgi.visible = false;
  isaretGrubu.add(cizgi);
  return cizgi;
}

const kureA = kureOlustur(0xf97316);
const kureB = kureOlustur(0xf97316);
const cizgiAB = cizgiOlustur(0xf97316);
const kureC = kureOlustur(0x38bdf8);
const kureD = kureOlustur(0x38bdf8);
const cizgiCD = cizgiOlustur(0x38bdf8);

function etiketOlustur(sinif) {
  const div = document.createElement("div");
  div.className = `sahne-etiketi ${sinif}`;
  div.hidden = true;
  el.etiketKatmani.appendChild(div);
  return div;
}

const etiketA = etiketOlustur("etiket-ab");
const etiketB = etiketOlustur("etiket-ab");
const etiketAB = etiketOlustur("etiket-ab etiket-orta");
const etiketC = etiketOlustur("etiket-cd");
const etiketD = etiketOlustur("etiket-cd");
const etiketCD = etiketOlustur("etiket-cd etiket-orta");

function bildirimGoster(metin, tur = "basari") {
  el.bildirim.textContent = metin;
  el.bildirim.className = `bildirim-kutusu ${
    tur === "hata" ? "bildirim-hata" : "bildirim-basari"
  }`;
  el.bildirim.hidden = false;
}

function bildirimGizle() {
  el.bildirim.hidden = true;
}

function sayiBicimle(n) {
  return Number(n).toLocaleString("tr-TR");
}

function koordinatMetni(v) {
  if (!v) return "Seçilmedi";
  return `(${v.x.toFixed(3)}, ${v.y.toFixed(3)}, ${v.z.toFixed(3)})`;
}

function boyutGuncelle() {
  const w = el.kapsayici.clientWidth;
  const h = el.kapsayici.clientHeight;
  if (w === 0 || h === 0) return;
  kamera.aspect = w / h;
  kamera.updateProjectionMatrix();
  renderer.setSize(w, h);
}
new ResizeObserver(boyutGuncelle).observe(el.kapsayici);

function kamerayiKonumlandir(mod = "izometrik") {
  const m = durum.modelMerkezi;
  const r = Math.max(durum.modelYaricapi, 0.04);
  const uzaklik = r * 1.85;

  kamera.near = Math.max(r * 0.002, 0.0005);
  kamera.far = Math.max(r * 50, 20);
  kamera.updateProjectionMatrix();

  kontroller.target.copy(m);
  if (mod === "ust") {
    kamera.position.set(m.x, m.y + uzaklik * 1.35, m.z + 0.0001);
  } else if (mod === "on") {
    kamera.position.set(m.x, m.y + r * 0.2, m.z + uzaklik * 1.35);
  } else if (mod === "yan") {
    kamera.position.set(m.x + uzaklik * 1.35, m.y + r * 0.2, m.z);
  } else {
    kamera.position.set(m.x + uzaklik * 0.9, m.y + uzaklik * 0.85, m.z + uzaklik * 0.9);
  }
  kontroller.update();
}

function gorunumModuUygula(mod) {
  durum.gorunumModu = mod;
  for (const mesh of durum.yukluMeshler) {
    if (mod === "mat") {
      mesh.material = matGriMateryal;
      matGriMateryal.wireframe = false;
    } else if (mod === "tel") {
      mesh.material = matGriMateryal;
      matGriMateryal.wireframe = true;
    } else {
      mesh.material = mesh.userData.orijinalMateryal;
      if (Array.isArray(mesh.material)) {
        mesh.material.forEach((m) => (m.wireframe = false));
      } else if (mesh.material) {
        mesh.material.wireframe = false;
      }
    }
  }
  document.querySelectorAll("[data-gorunum]").forEach((btn) => {
    btn.classList.toggle("secili", btn.dataset.gorunum === mod);
  });
}

async function modeliSahneyeYukle(bilgi, kameraSifirla = true) {
  el.yuklemeKatmani.hidden = false;
  el.yuklemeKatmani.textContent = "3D parça modeli yükleniyor...";

  if (yukluKokNesne) {
    sahne.remove(yukluKokNesne);
    yukluKokNesne = null;
  }
  if (zeminIzgarasi) {
    sahne.remove(zeminIzgarasi);
    zeminIzgarasi = null;
  }
  durum.yukluMeshler = [];

  const objUrl =
    durum.kagitGizli && bilgi.zemin_temizlendi ? bilgi.temiz_obj_url : bilgi.ham_obj_url;

  const objYukleyici = new OBJLoader();
  if (bilgi.mtl_url) {
    const mtlYukleyici = new MTLLoader();
    mtlYukleyici.setResourcePath("/api/tarama/dosya/");
    const materyaller = await mtlYukleyici.loadAsync(bilgi.mtl_url);
    materyaller.preload();
    objYukleyici.setMaterials(materyaller);
  }

  const nesne = await objYukleyici.loadAsync(objUrl);
  nesne.traverse((cocuk) => {
    if (cocuk.isMesh) {
      const duzelt = (mat) => {
        if (!mat) return;
        if (mat.color) mat.color.setHex(0xffffff);
        if (mat.map) mat.map.colorSpace = THREE.SRGBColorSpace;
        mat.side = THREE.DoubleSide;
      };
      if (Array.isArray(cocuk.material)) cocuk.material.forEach(duzelt);
      else duzelt(cocuk.material);

      cocuk.userData.orijinalMateryal = cocuk.material;
      durum.yukluMeshler.push(cocuk);
    }
  });

  sahne.add(nesne);
  yukluKokNesne = nesne;

  const kutu = new THREE.Box3().setFromObject(nesne);
  const boyut = new THREE.Vector3();
  kutu.getCenter(durum.modelMerkezi);
  kutu.getSize(boyut);
  durum.modelYaricapi = Math.max(boyut.x, boyut.y, boyut.z) * 0.5;

  const izgaraBoyu = Math.max(durum.modelYaricapi * 3.6, 0.15);
  zeminIzgarasi = new THREE.GridHelper(izgaraBoyu, 20, 0x3b4252, 0x232832);
  zeminIzgarasi.position.set(
    durum.modelMerkezi.x,
    kutu.min.y - durum.modelYaricapi * 0.01,
    durum.modelMerkezi.z
  );
  zeminIzgarasi.visible = el.btnIzgara.classList.contains("secili");
  sahne.add(zeminIzgarasi);

  gorunumModuUygula(durum.gorunumModu);
  if (kameraSifirla) kamerayiKonumlandir("izometrik");
  el.yuklemeKatmani.hidden = true;
}

function hedefSec(hedef) {
  durum.aktifHedef = hedef;
  el.btnHedefA.classList.toggle("dugme-secili", hedef === "A");
  el.btnHedefB.classList.toggle("dugme-secili", hedef === "B");
  el.btnHedefCd.classList.toggle("dugme-kontrol-secili", hedef === "C" || hedef === "D");
  if (hedef === "C") el.btnHedefCd.textContent = "C Seçiliyor...";
  else if (hedef === "D") el.btnHedefCd.textContent = "D Seçiliyor...";
  else el.btnHedefCd.textContent = "C ↔ D Ölç";
}

function cizgiGuncelle(cizgi, p1, p2) {
  if (!p1 || !p2) {
    cizgi.visible = false;
    return;
  }
  const olcek = Math.max(durum.modelYaricapi, 0.04);
  cizgi.geometry.setFromPoints([p1, p2]);
  cizgi.material.dashSize = olcek * 0.03;
  cizgi.material.gapSize = olcek * 0.02;
  cizgi.computeLineDistances();
  cizgi.visible = true;
}

function belirsizlikleriCiz(liste) {
  el.belirsizlikListesi.innerHTML = "";
  if (!liste) return;
  for (const oge of liste) {
    const li = document.createElement("li");
    li.className = "belirsizlik-oge";
    const rozetSinif = oge.durum === "olculdu" ? "rozet-olculdu" : "rozet-tahmin";
    li.innerHTML = `
      <div class="belirsizlik-ust">
        <span>${oge.ad}</span>
        <span class="rozet ${rozetSinif}">${oge.etiket}</span>
      </div>
      <div class="belirsizlik-alt">
        <span>Mevcut değer:</span>
        <span class="belirsizlik-deger">${oge.deger}</span>
      </div>
    `;
    el.belirsizlikListesi.appendChild(li);
  }
}

function arayuzuGuncelle() {
  const r = Math.max(durum.modelYaricapi * 0.02, 0.0015);
  [
    [kureA, durum.noktaA],
    [kureB, durum.noktaB],
    [kureC, durum.noktaC],
    [kureD, durum.noktaD],
  ].forEach(([kure, nokta]) => {
    if (nokta) {
      kure.position.copy(nokta);
      kure.scale.setScalar(r);
      kure.visible = true;
    } else {
      kure.visible = false;
    }
  });

  cizgiGuncelle(cizgiAB, durum.noktaA, durum.noktaB);
  cizgiGuncelle(cizgiCD, durum.noktaC, durum.noktaD);

  el.degerNoktaA.textContent = koordinatMetni(durum.noktaA);
  el.degerNoktaB.textContent = koordinatMetni(durum.noktaB);

  const hamAB =
    durum.noktaA && durum.noktaB ? durum.noktaA.distanceTo(durum.noktaB) : null;
  el.degerHamMesafe.textContent =
    hamAB !== null ? `${hamAB.toFixed(5)} birim` : "-";

  const girilenMm = parseFloat(el.girdiGercekMm.value);
  el.btnOlcekKaydet.disabled = !(
    hamAB !== null &&
    hamAB > 1e-6 &&
    Number.isFinite(girilenMm) &&
    girilenMm > 0
  );

  if (durum.olcekKatsayisi && durum.olcekDurumu === "olculdu") {
    el.ustOlcekRozeti.className = "rozet rozet-olculdu";
    el.ustOlcekMetni.textContent = `Ölçüldü • 1 br = ${durum.olcekKatsayisi.toFixed(2)} mm`;
    el.abDurumRozeti.className = "rozet rozet-olculdu";
    el.abDurumRozeti.textContent = "Ölçüldü";
    el.bilgiDurum.textContent = "Kesin ölçekli";
    el.btnOlcekSifirla.hidden = false;
  } else if (durum.olcekKatsayisi && durum.olcekDurumu === "tahmin") {
    el.ustOlcekRozeti.className = "rozet rozet-tahmin";
    el.ustOlcekMetni.textContent = `Ön Ölçek (Tahmin) • 1 br ≈ ${durum.olcekKatsayisi.toFixed(2)} mm`;
    el.abDurumRozeti.className = "rozet rozet-tahmin";
    el.abDurumRozeti.textContent = "Tahmin (Doğrulayın)";
    el.bilgiDurum.textContent = "Ön ölçek (Tahmin)";
    el.btnOlcekSifirla.hidden = false;
  } else {
    el.ustOlcekRozeti.className = "rozet rozet-tahmin";
    el.ustOlcekMetni.textContent = "Ölçeklenmedi (Ham birim)";
    el.abDurumRozeti.className = "rozet rozet-tahmin";
    el.abDurumRozeti.textContent = "Ölçü bekleniyor";
    el.bilgiDurum.textContent = "Ölçek bekleniyor";
    el.btnOlcekSifirla.hidden = true;
  }

  if (durum.tarama) {
    const temizMi = durum.kagitGizli && durum.tarama.zemin_temizlendi;
    el.bilgiKose.textContent = sayiBicimle(
      temizMi ? durum.tarama.temiz_kose_sayisi : durum.tarama.ham_kose_sayisi
    );
    el.bilgiUcgen.textContent = sayiBicimle(
      temizMi ? durum.tarama.temiz_ucgen_sayisi : durum.tarama.ham_ucgen_sayisi
    );
    el.bilgiZemin.textContent = !durum.tarama.zemin_temizlendi
      ? "Yok"
      : durum.kagitGizli
      ? "Gizlendi"
      : "Gösteriliyor";
    el.btnKagitGizle.classList.toggle("secili", durum.kagitGizli);
    el.btnKagitGizle.textContent = durum.kagitGizli ? "Kâğıt Temizlendi" : "Kâğıt Görünür";
  }

  if (durum.noktaC && durum.noktaD) {
    const hamCD = durum.noktaC.distanceTo(durum.noktaD);
    el.degerCdMesafe.textContent = durum.olcekKatsayisi
      ? `~${(hamCD * durum.olcekKatsayisi).toFixed(2)} mm (tahmin)`
      : `${hamCD.toFixed(4)} birim`;
  } else if (durum.noktaC) {
    el.degerCdMesafe.textContent = "D noktasına tıklayın...";
  } else {
    el.degerCdMesafe.textContent = "Seçilmedi";
  }
}

const geciciVektor = new THREE.Vector3();
function etiketKonumla(div, nokta3d, metin) {
  if (!nokta3d) {
    div.hidden = true;
    return;
  }
  geciciVektor.copy(nokta3d).project(kamera);
  if (geciciVektor.z > 1) {
    div.hidden = true;
    return;
  }
  const w = el.kapsayici.clientWidth;
  const h = el.kapsayici.clientHeight;
  div.style.left = `${(geciciVektor.x * 0.5 + 0.5) * w}px`;
  div.style.top = `${(-geciciVektor.y * 0.5 + 0.5) * h}px`;
  div.textContent = metin;
  div.hidden = false;
}

const ortaAB = new THREE.Vector3();
const ortaCD = new THREE.Vector3();

function etiketleriCiz() {
  etiketKonumla(etiketA, durum.noktaA, "A");
  etiketKonumla(etiketB, durum.noktaB, "B");

  if (durum.noktaA && durum.noktaB) {
    ortaAB.addVectors(durum.noktaA, durum.noktaB).multiplyScalar(0.5);
    const ham = durum.noktaA.distanceTo(durum.noktaB);
    let metin = `A ↔ B (Bu uzunluğu ölçün)`;
    if (durum.olcekKatsayisi && durum.olcekDurumu === "olculdu") {
      metin = `A ↔ B: ${(ham * durum.olcekKatsayisi).toFixed(2)} mm`;
    } else if (durum.olcekKatsayisi && durum.olcekDurumu === "tahmin") {
      metin = `A ↔ B: ~${(ham * durum.olcekKatsayisi).toFixed(1)} mm (tahmin)`;
    }
    etiketKonumla(etiketAB, ortaAB, metin);
  } else {
    etiketAB.hidden = true;
  }

  etiketKonumla(etiketC, durum.noktaC, "C");
  etiketKonumla(etiketD, durum.noktaD, "D");

  if (durum.noktaC && durum.noktaD) {
    ortaCD.addVectors(durum.noktaC, durum.noktaD).multiplyScalar(0.5);
    const ham = durum.noktaC.distanceTo(durum.noktaD);
    const metin = durum.olcekKatsayisi
      ? `C ↔ D: ~${(ham * durum.olcekKatsayisi).toFixed(2)} mm`
      : `C ↔ D (${ham.toFixed(3)} br)`;
    etiketKonumla(etiketCD, ortaCD, metin);
  } else {
    etiketCD.hidden = true;
  }
}

// --- Yüzeye Tıklama (Elle Düzeltme ve C-D Kontrolü) ---
const raycaster = new THREE.Raycaster();
const fareNDC = new THREE.Vector2();
let basmaAni = null;

renderer.domElement.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  basmaAni = { x: e.clientX, y: e.clientY, t: performance.now() };
});

renderer.domElement.addEventListener("pointerup", (e) => {
  if (e.button !== 0 || !basmaAni) return;
  const mesafePx = Math.hypot(e.clientX - basmaAni.x, e.clientY - basmaAni.y);
  const gecenMs = performance.now() - basmaAni.t;
  basmaAni = null;

  if (mesafePx > 4 || gecenMs > 450) return;
  if (!durum.aktifHedef || durum.yukluMeshler.length === 0) return;

  const rect = renderer.domElement.getBoundingClientRect();
  fareNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  fareNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

  raycaster.setFromCamera(fareNDC, kamera);
  const kesisimler = raycaster.intersectObjects(durum.yukluMeshler, false);
  if (kesisimler.length === 0) return;

  const p = kesisimler[0].point.clone();
  bildirimGizle();

  if (durum.aktifHedef === "A") {
    durum.noktaA = p;
    durum.olcekKatsayisi = null;
    durum.olcekDurumu = null;
    hedefSec("B");
  } else if (durum.aktifHedef === "B") {
    durum.noktaB = p;
    durum.olcekKatsayisi = null;
    durum.olcekDurumu = null;
    hedefSec(null);
  } else if (durum.aktifHedef === "C") {
    durum.noktaC = p;
    durum.noktaD = null;
    hedefSec("D");
  } else if (durum.aktifHedef === "D") {
    durum.noktaD = p;
    hedefSec("C");
  }

  arayuzuGuncelle();
});

function otomatikAbUygula() {
  if (!durum.tarama?.onerilen_ab) return;
  const o = durum.tarama.onerilen_ab;
  durum.noktaA = new THREE.Vector3(...o.nokta_a);
  durum.noktaB = new THREE.Vector3(...o.nokta_b);
  el.girdiAciklama.value = o.aciklama;
  hedefSec(null);
}

function sunucuVerisiniUygula(bilgi) {
  durum.tarama = bilgi;
  el.aktifDosyaBilgisi.textContent = `${bilgi.klasor_yolu} / ${bilgi.obj_dosyasi}`;
  el.girdiKlasorYolu.value = bilgi.klasor_yolu;

  if (bilgi.olcek) {
    durum.noktaA = new THREE.Vector3(...bilgi.olcek.nokta_a);
    durum.noktaB = new THREE.Vector3(...bilgi.olcek.nokta_b);
    durum.olcekKatsayisi = bilgi.olcek.olcek_katsayisi;
    durum.olcekDurumu = bilgi.olcek.durum || "olculdu";
    el.girdiGercekMm.value = bilgi.olcek.gercek_mesafe_mm;
    el.girdiAciklama.value = bilgi.olcek.aciklama || "";
    hedefSec(null);
  } else {
    durum.olcekKatsayisi = null;
    durum.olcekDurumu = null;
    el.girdiGercekMm.value = "";
    otomatikAbUygula();
  }

  belirsizlikleriCiz(bilgi.belirsizlikler);
  arayuzuGuncelle();
}

async function baslangicYukle() {
  try {
    boyutGuncelle();
    const yanit = await fetch("/api/tarama");
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Tarama bilgisi alınamadı.");
    durum.tarama = veri;
    await modeliSahneyeYukle(veri, true);
    sunucuVerisiniUygula(veri);
  } catch (err) {
    el.yuklemeKatmani.textContent = `Hata: ${err.message}`;
    bildirimGoster(err.message, "hata");
  }
}

// --- Düğme Olayları ---
el.btnOtoAb.addEventListener("click", () => {
  otomatikAbUygula();
  if (!durum.tarama?.olcek) {
    durum.olcekKatsayisi = null;
    durum.olcekDurumu = null;
  }
  arayuzuGuncelle();
});

el.btnHedefA.addEventListener("click", () =>
  hedefSec(durum.aktifHedef === "A" ? null : "A")
);
el.btnHedefB.addEventListener("click", () =>
  hedefSec(durum.aktifHedef === "B" ? null : "B")
);

el.btnHedefCd.addEventListener("click", () => {
  if (durum.aktifHedef === "C" || durum.aktifHedef === "D") hedefSec(null);
  else hedefSec("C");
});

el.btnCdTemizle.addEventListener("click", () => {
  durum.noktaC = null;
  durum.noktaD = null;
  if (durum.aktifHedef === "C" || durum.aktifHedef === "D") hedefSec(null);
  arayuzuGuncelle();
});

el.girdiGercekMm.addEventListener("input", arayuzuGuncelle);

el.btnOlcekKaydet.addEventListener("click", async () => {
  if (!durum.noktaA || !durum.noktaB) return;
  const gercekMm = parseFloat(el.girdiGercekMm.value);
  if (!Number.isFinite(gercekMm) || gercekMm <= 0) {
    bildirimGoster("Lütfen sıfırdan büyük bir milimetre değeri girin.", "hata");
    return;
  }

  el.btnOlcekKaydet.disabled = true;
  try {
    const yanit = await fetch("/api/olcek", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        nokta_a: [durum.noktaA.x, durum.noktaA.y, durum.noktaA.z],
        nokta_b: [durum.noktaB.x, durum.noktaB.y, durum.noktaB.z],
        gercek_mesafe_mm: gercekMm,
        aciklama: el.girdiAciklama.value,
      }),
    });
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Ölçek kaydedilemedi.");
    sunucuVerisiniUygula(veri);
    bildirimGoster(`Kesin ölçek kaydedildi: A ↔ B = ${gercekMm.toFixed(2)} mm.`, "basari");
  } catch (err) {
    bildirimGoster(err.message, "hata");
    arayuzuGuncelle();
  }
});

el.btnKareliHesapla.addEventListener("click", async () => {
  const kareMm = parseFloat(el.girdiKareMm.value);
  if (!Number.isFinite(kareMm) || kareMm <= 0) {
    bildirimGoster("Geçerli bir kare kenarı (mm) girin.", "hata");
    return;
  }
  el.btnKareliHesapla.disabled = true;
  el.btnKareliHesapla.textContent = "Analiz ediliyor...";
  try {
    const yanit = await fetch("/api/olcek/kareli-kagit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kare_mm: kareMm }),
    });
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Kareli altlık analizi başarısız.");
    sunucuVerisiniUygula(veri);
    bildirimGoster(
      `Kareli altlıktan (${kareMm} mm) ön ölçek tahmin edildi: A ↔ B ≈ ${veri.olcek.gercek_mesafe_mm} mm. Kesinlik için kumpasla doğrulayın.`,
      "basari"
    );
  } catch (err) {
    bildirimGoster(err.message, "hata");
  } finally {
    el.btnKareliHesapla.disabled = false;
    el.btnKareliHesapla.textContent = "Altlıktan Bul";
  }
});

el.btnOlcekSifirla.addEventListener("click", async () => {
  try {
    const yanit = await fetch("/api/olcek", { method: "DELETE" });
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Ölçek sıfırlanamadı.");
    durum.noktaC = null;
    durum.noktaD = null;
    sunucuVerisiniUygula(veri);
    bildirimGoster("Ölçek sıfırlandı; sistem otomatik A ↔ B önerisine döndü.", "basari");
  } catch (err) {
    bildirimGoster(err.message, "hata");
  }
});

el.btnKagitGizle.addEventListener("click", async () => {
  if (!durum.tarama) return;
  durum.kagitGizli = !durum.kagitGizli;
  await modeliSahneyeYukle(durum.tarama, true);
  arayuzuGuncelle();
});

document.querySelectorAll("[data-kamera]").forEach((btn) => {
  btn.addEventListener("click", () => kamerayiKonumlandir(btn.dataset.kamera));
});
el.btnKameraSifirla.addEventListener("click", () => kamerayiKonumlandir("izometrik"));

document.querySelectorAll("[data-gorunum]").forEach((btn) => {
  btn.addEventListener("click", () => gorunumModuUygula(btn.dataset.gorunum));
});

el.btnIzgara.addEventListener("click", () => {
  const yeni = !el.btnIzgara.classList.contains("secili");
  el.btnIzgara.classList.toggle("secili", yeni);
  if (zeminIzgarasi) zeminIzgarasi.visible = yeni;
});

function klasorCubuguAcKapat(acik) {
  el.klasorCubugu.hidden = !acik;
  el.calismaAlani.classList.toggle("klasor-acik", acik);
  boyutGuncelle();
}

el.btnKlasorAc.addEventListener("click", () => klasorCubuguAcKapat(el.klasorCubugu.hidden));
el.btnKlasorKapat.addEventListener("click", () => klasorCubuguAcKapat(false));

el.btnKlasorYukle.addEventListener("click", async () => {
  const yol = el.girdiKlasorYolu.value.trim();
  if (!yol) return;
  try {
    const yanit = await fetch("/api/tarama/klasor", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ klasor_yolu: yol }),
    });
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Klasör yüklenemedi.");
    durum.noktaC = null;
    durum.noktaD = null;
    klasorCubuguAcKapat(false);
    await modeliSahneyeYukle(veri, true);
    sunucuVerisiniUygula(veri);
    bildirimGoster(`Tarama analiz edildi ve yüklendi: ${veri.obj_dosyasi}`, "basari");
  } catch (err) {
    bildirimGoster(err.message, "hata");
  }
});

function dongu() {
  requestAnimationFrame(dongu);
  kontroller.update();
  renderer.render(sahne, kamera);
  etiketleriCiz();
}

baslangicYukle();
dongu();
