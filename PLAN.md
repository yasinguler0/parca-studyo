# Parça Stüdyosu — Mimari ve Geliştirme Planı

## Amaç
Küçük fiziksel objelerin fotoğraflarından yerel dokulu 3B tarama çıkaran, yapay zekâ desteğiyle gerçek 3B ağ üzerinde ölçülecek kritik bölgeleri **sahne içi 3B kumpas çeneleriyle** işaretleyip adım adım ölçü aldıran ve yüksek detaylı 3B ağı milimetrik olarak kalibre ederek tolerans telafili, su geçirmez katı STL üreten macOS uygulaması.

## Temel İlkeler
- **Ağ ve doku koruma:** Yüksek üçgen sayılı dokulu fotogrametri ağı kaba ilkel şekillerle değiştirilmez; gerçek yüzey geometrisi ve renk dokusu korunarak kalibre edilir.
- **Birleşik 3B ölçek ve kumpas akışı:** Önce ana referans ölçeği (`A ↔ B`) doğrulanır; ardından AI kaç bölgeden kaç kumpas ölçüsü alınacağını belirler, ilk tur tamamlandığında kalan tahmini bölgeleri yeniden denetler.
- **Şeffaf ölçü durumu:** Tüm kumpas ölçüleri **Tahmin (kırmızı)**, **Ölçüldü (yeşil)** veya **Baskıyla denenecek (sarı)** olarak takip edilir.
- **Ayrıştırılmış tolerans katmanı:** Gerçek kumpas ölçüleri korunur; filament çekme ve yarık/delik/pim geçme payları yalnızca baskı STL çıktısı üretilirken uygulanır.

## Tamamlanan Aşamalar
1. **Yerel 3B Tarama Motoru:** Apple Object Capture (`scanner/`) komut satırı aracı ve bellek/süre doğrulaması.
2. **3B Görüntüleyici ve Geometri Analizi:** Three.js 3B sahne, RANSAC zemin temizleme, otomatik dik `A ↔ B` seçimi ve 2B FFT kareli altlık ön ölçekleme.
3. **Proje Yönetimi ve Serbest 3B Cetvel:** Çoklu proje depolama, fotoğraf yükleme, arayüzden arka plan tarama ve çoklu 3B Cetvel.
4. **AI Destekli 3B Kumpas Planlama ve Ağ Kalibrasyonu:** Birleşik OBB koordinat çerçevesi, sahne içi 3B paralel kumpas çeneleri (`dis_cene`, `ic_cene`, `derinlik_cubugu`), canlı dijital kumpas animasyonu, pürüzsüz çok noktalı ağ kalibrasyonu ve otomatik belirsizlik denetimi.
5. **Yüksek Detaylı Baskı Hazırlığı, Bölgesel Deneme Kesimi ve macOS Paketleme:** Açık taban halkalarını kapatan su geçirmez katı STL üretimi, malzeme çekme/geçme toleransı, 3B kesim kutulu bölgesel deneme parçası, baskı günlüğü, sürüm geçmişi ve bağımsız `.app` / `.dmg` paketi.
