# Parça Stüdyosu (Aşama 2 — 3D Görüntüleyici, Nokta Seçme, Ölçekleme)

Bu klasör uygulamanın web arayüzünü (Three.js) ve yerel sunucusunu (Python + FastAPI) içerir.
Uygulama adı geçicidir ve tek noktadan değiştirilebilir.

## Klasör Yapısı
- `backend/main.py`: FastAPI sunucusu. Aktif tarama klasöründeki `.obj`, `.mtl` ve doku dosyalarını sunar; köşe/üçgen sayısını ve ham kutu zarfını hesaplar; iki noktalı ölçek bilgisini `olcek.json` dosyasına kaydeder.
- `frontend/theme.css`: **Tek tema dosyası.** Tüm renkler, yazı tipleri, yuvarlatmalar ve boşluklar burada değişken olarak tanımlıdır.
- `frontend/style.css` ve `frontend/index.html`: Koyu tema, turuncu vurgu, solda adımlar, ortada 3D görünüm, sağda ölçek kalibrasyon paneli.
- `frontend/app.js`: Three.js 3D görüntüleyici, model yüzeyinde A–B nokta seçimi, kesikli ölçü çizgisi, milimetre ölçekleme ve C–D kontrol ölçümü.
- `frontend/vendor/three/`: Yerel Three.js kütüphanesi (internet kesilse bile görüntüleyici çalışır).
- `data/aktif_tarama/`: Varsayılan olarak Aşama 1'de üretilen 47 fotoğraflık gerçek tarama sonucunun kopyasını barındırır.

## Çalıştırma
Terminal'de şu iki satırı yazın:
```zsh
cd ~/.gemini/antigravity/scratch/parca-studyo
./baslat.sh
```
Ardından tarayıcınızda şu adresi açın:
`http://127.0.0.1:8000`

Durdurmak için Terminal penceresinde `Ctrl + C` tuşlarına basın.
