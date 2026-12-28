/**
 * Ortak yardımcılar: sunucu istekleri, HTML kaçışı, tarih/süre biçimleri.
 */

export async function istek(yol, secenekler = {}) {
  const ayar = { ...secenekler };
  if (ayar.json !== undefined) {
    ayar.method = ayar.method || "POST";
    ayar.headers = { "Content-Type": "application/json", ...(ayar.headers || {}) };
    ayar.body = JSON.stringify(ayar.json);
    delete ayar.json;
  }
  const yanit = await fetch(yol, ayar);
  let veri = null;
  try {
    veri = await yanit.json();
  } catch {
    veri = null;
  }
  if (!yanit.ok) {
    const detay = veri && veri.detail;
    let mesaj = `Sunucu hatası (${yanit.status})`;
    if (typeof detay === "string") mesaj = detay;
    else if (Array.isArray(detay)) mesaj = detay.map((d) => d.msg).join("; ");
    throw new Error(mesaj);
  }
  return veri;
}

export function kacis(metin) {
  return String(metin ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );
}

export function tarihMetni(iso) {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("tr-TR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function sureMetni(sn) {
  if (sn == null || !Number.isFinite(sn)) return "-";
  const s = Math.round(sn);
  if (s < 60) return `${s} sn`;
  if (s < 3600) return `${Math.floor(s / 60)} dk ${s % 60} sn`;
  return `${Math.floor(s / 3600)} sa ${Math.floor((s % 3600) / 60)} dk`;
}

export const DURUM_ROZETLERI = {
  fotograf_bekliyor: "rozet-notr",
  tarama_bekliyor: "rozet-notr",
  taraniyor: "rozet-vurgu",
  tarandi: "rozet-notr",
  on_olcek: "rozet-tahmin",
  olceklendi: "rozet-olculdu",
  tarama_hatasi: "rozet-tahmin",
};

export function bildirimYaz(kutu, metin, tur = "basari") {
  if (!metin) {
    kutu.hidden = true;
    return;
  }
  const sinif =
    { hata: "bildirim-hata", uyari: "bildirim-uyari", bilgi: "bildirim-bilgi" }[tur] || "bildirim-basari";
  kutu.textContent = metin;
  kutu.className = `bildirim-kutusu ${sinif}`;
  kutu.hidden = false;
}
