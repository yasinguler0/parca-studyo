# Parça Stüdyosu — Mimari ve Geliştirme Planı

## Amaç
Küçük fiziksel objelerin fotoğraflarından yerel 3B tarama çıkaran, yapay zekâ desteğiyle objenin yapısını **katmanlı (özellik bazlı)** parametrik CAD olarak kuran, adım adım ölçü aldıran ve 3B yazıcıda basılmadan önce tolerans telafisi ile STL/STEP çıktısı üreten macOS uygulaması.

## Temel İlkeler
- Yerel veri sahipliği: fotoğraflar, taramalar ve CAD dosyaları kullanıcının bilgisayarında saklanır.
- Katmanlı CAD mimarisi: model sıralı özellik katmanlarından oluşur; kilitli katmanlar ve ölçülmüş parametreler sonraki revizyonlarda korunur.
- Şeffaf ölçü durumu: tüm değerler **Tahmin (kırmızı)**, **Ölçüldü (yeşil)** veya **Baskıyla denenecek (sarı)** olarak takip edilir.
- Ayrıştırılmış tolerans katmanı: gerçek ölçüler korunur; filament çekme ve geçme payları yalnızca dışa aktarma aşamasında uygulanır.

## Tamamlanan Aşamalar
1. **Yerel 3B Tarama Motoru:** Apple Object Capture (`scanner/`) komut satırı aracı ve bellek/süre doğrulaması.
2. **3B Görüntüleyici ve Geometri Analizi:** Three.js 3B sahne, RANSAC zemin temizleme, otomatik `A ↔ B` seçimi ve 2B FFT kareli altlık ön ölçekleme.
3. **Proje Yönetimi ve 3B Cetvel:** Çoklu proje depolama, fotoğraf yükleme, arayüzden arka plan tarama ve çoklu 3B Cetvel.
4. **AI Parametrik CAD Taslak:** Gemini API + bağımsız parametreli `build123d` üretimi ve yan yana 3B karşılaştırma.
5. **Katmanlı Bozmadan Revizyon ve Ölçüm Döngüsü:** Özellik ağacı revizyonu, `scipy` KD-Tree CAD–Tarama sapma kontrolü, adım adım ölçüm rehberi, obje açıklaması bağlamı ve ölçüm ekipmanı profili.
6. **3B Baskı Hazırlığı, Dışa Aktarma ve macOS Paketleme:** Malzeme çekme/geçme toleransı, 3B kesim kutulu bölgesel deneme parçası, baskı günlüğü, sürüm geçmişi, STL/STEP/ZIP dışa aktarma ve tam bağımsız `.app` / `.dmg` paketi.
