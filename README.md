# Parça Stüdyosu

Küçük fiziksel objelerin fotoğraflarından **yerel 3B tarama** üreten, **yapay zekâ destekli katmanlı parametrik CAD** modeline dönüştüren ve 3B yazıcıda basılmadan önce **malzeme çekme / geçme toleransı** ayarlayarak **STL, STEP ve bölgesel deneme parçası** dışa aktarmayı sağlayan yerel macOS uygulaması.

---

## Temel Özellikler

- **Yerel 3B Tarama ve Otomatik Zemin Temizleme:** Fotoğraflardan Apple Object Capture (`PhotogrammetrySession`) ile 3B ağ üretir; RANSAC düzlem analiziyle altlık yüzeyini otomatik temizler. Kareli altlık kullanıldıysa 90° dik simetrili 2B FFT ile otomatik ön ölçek çıkarır.
- **3B Görüntüleyici, Ölçekleme ve 3B Cetvel:** Three.js tabanlı 3B sahne üzerinde referans ölçekleme ve çoklu nokta arası mesafe ölçümü.
- **AI Destekli Katmanlı Parametrik CAD:** Çok modlu Gemini modeli; gerçek fotoğrafları, 4 açılı teknik görünümleri, 2.5B yükseklik haritası oyuk/kademe analizini ve obje açıklamasını birleştirerek bağımsız parametreli `build123d` (OpenCascade) katmanları üretir.
- **Adım Adım Ölçüm ve Bozmadan Revizyon:** Tahmini (kırmızı) ölçüler kullanıcı tarafından ölçüldükçe kesin (yeşil) olarak kilitlenir; kilitli katmanları ve kesin ölçüleri bozmadan yeni özellik katmanı eklenebilir veya tek katman revize edilebilir.
- **CAD – Tarama Sapma Kontrolü:** `scipy.spatial.cKDTree` ile üretilen CAD modeli ve 3B tarama arasındaki yüzey farkını (mm) hesaplar.
- **3B Baskı Toleransı ve Bölgesel Deneme Parçası:** Gerçek ölçüleri bozmadan yalnızca dışa aktarma aşamasında filament çekme payı (`XY / Z %`) ve delik/pim geçme boşluğu (`mm`) uygular; 3B kesim kutusuyla objenin yalnızca kritik bir bölgesini hızlı uyum testi için kesip STL/STEP olarak dışa aktarır.
- **Baskı Günlüğü, Sürüm Geçmişi ve Tam Arşiv:** Deneme baskısı uyum notları, adlandırılmış sürüm geri yükleme ve taşınabilir proje `ZIP` paketi.
- **Bağımsız macOS Masaüstü Uygulaması:** Yerel `AppKit + WKWebView` penceresi, özel uygulama simgesi ve gömülü Python/CAD çalışma zamanıyla tek tıkla kurulabilir `.app` / `.dmg` paketi.

---

## Mimari ve Teknoloji Yığını

| Katman | Teknoloji | Görev |
|---|---|---|
| Masaüstü Kabuğu | Swift (`AppKit`, `WKWebView`) | Yerel macOS penceresi, menü, dosya seçme/kaydetme ve yaşam döngüsü yönetimi |
| 3B Tarama Motoru | Swift (`RealityKit` / Object Capture) | Apple Silicon GPU üzerinde yerel fotogrametri |
| Sunucu ve Geometri | Python 3.12, FastAPI, NumPy, SciPy | Proje yönetimi, RANSAC zemin temizleme, 2B FFT ölçekleme ve sapma analizi |
| Parametrik CAD | `build123d` (`nanocct` / OpenCascade) | Katmanlı katı modelleme, tolerans telafisi, bölgesel kesim, STL/STEP dışa aktarma |
| Yapay Zekâ | Google Gemini API (`google-genai`) | Çok modlu geometri analizi, parametre önerisi ve katmanlı revizyon |
| Arayüz | Vanilla JS (ES Modules), Three.js | Yan yana 3B tarama/CAD karşılaştırması ve etkileşimli kesim önizlemesi |
| Paketleme | PyInstaller, `codesign`, `hdiutil` | Harici bağımlılık gerektirmeyen `.app` ve `.dmg` dağıtımı |

---

## Kurulum ve Çalıştırma

### 1. macOS Uygulaması (`.dmg`)
1. `dist/ParcaStudyo.dmg` dosyasını açıp **`Parça Stüdyosu.app`** uygulamasını **Applications** klasörüne sürükleyin.
2. Uygulama içindeki **`⚙ AI Ayarları`** penceresinden Gemini API anahtarınızı kaydedin.
3. Proje verileri ve ayarlar `~/Library/Application Support/ParcaStudyo/` klasöründe yerel olarak saklanır.

### 2. Geliştirici Modu
```zsh
./baslat.sh
```
Sunucu `http://127.0.0.1:8000` adresinde başlar.

### 3. Bağımsız `.app` ve `.dmg` Derleme
```zsh
./paketle_dmg.sh
```

---

## Gizlilik ve Güvenlik
- Fotoğraflar, 3B taramalar, CAD modelleri ve proje verileri yalnızca kullanıcının bilgisayarında tutulur; yalnızca AI analizi istendiğinde özet görüntüler ve geometri bağlamı Gemini API'ye gönderilir.
- API anahtarları kaynak kodda yer almaz; yerel `.env` dosyası `chmod 600` ile korunur ve `.gitignore` tarafından hariç tutulur.
