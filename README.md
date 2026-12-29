# Parça Stüdyosu

Küçük fiziksel objelerin fotoğraflarından **yerel dokulu 3B tarama** üreten, **yapay zekâ destekli 3B kumpas planıyla** gerçek tarama ağını hiçbir yüzey detayını kaybetmeden milimetrik olarak kalibre eden ve 3B yazıcıda basılmadan önce **malzeme çekme / geçme toleransı** uygulayarak **su geçirmez katı STL, dokulu OBJ ve bölgesel deneme parçası** dışa aktaran macOS uygulaması.

---

## Temel Özellikler

- **Yerel 3B Tarama ve Otomatik Zemin Temizleme:** Fotoğraflardan Apple Object Capture (`PhotogrammetrySession`) ile yüksek detaylı dokulu 3B ağ üretir; RANSAC düzlem analiziyle altlık yüzeyini otomatik temizler ve modeli masa düzlemine göre dik hizalar. Kareli altlık kullanıldıysa 90° dik simetrili 2B FFT ile ön ölçek çıkarır.
- **Çok Açılı Fotoğraf Rehberli Yüzey Onarımı ve Kâğıt Çapağı Tıraşlama:** Altlık yüzeyinin gölgesiz RGB dağılımından kenar çapaklarını soyar; 22 halkalı vektörel çift taraflı normal filtreleme ve smoothstep difüzyonlu düzlem ütüleme ile parlak/koyu yüzeylerdeki fotogrametri dalgalanmalarını pah ve kaburgaları bozmadan düzler; hem kalibrasyon hem dışa aktarma ekranında gerçek renk dokusunu korur.
- **İki Rollü AI ve Deterministik 3B Özellik Kilitleme + Sahne İçi 3B Dijital Kumpas:** İlk AI rolü fotoğraflardan parçanın kimliğini ve zorunlu mühendislik ölçülerini çıkarır; ikinci rol bu ölçüleri ağ üzerinde matematiksel olarak doğrulanmış geometrik özelliklere (dış zarf, silindirik çıkıntı çap/boy, yarık iç açıklığı/derinliği, delik) kilitler. Three.js sahnesi içinde taksimatlı çelik cetveli, dış/iç çeneleri, derinlik çubuğu ve canlı LCD ekranı olan gerçekçi 3B dijital kumpas modeliyle adım adım ölçü aldırır.
- **Su Geçirmez Yüksek Detaylı Baskı STL ve Tolerans Katmanı:** Kalibre edilmiş gerçek 3B ağın açık taban halkalarını düzlemsel üçgenlemeyle kapatarak dilimleyiciye hazır katı STL üretir; gerçek kumpas ölçülerini bozmadan yalnızca baskı çıktısına filament çekme payı (`XY / Z %`) ve yarık/delik/pim geçme boşluğu (`mm`) uygular.
- **3B Kesim Kutulu Bölgesel Deneme Parçası:** Tüm objeyi basmadan önce yalnızca kritik bir yarık, delik veya geçme bölgesini 6 düzlemli üçgen kırpma ile kesip birkaç dakikalık hızlı uyum testi STL'i olarak dışa aktarır.
- **Baskı Günlüğü, Sürüm Geçmişi ve Tam Arşiv:** Deneme baskısı uyum notları, adlandırılmış sürüm geri yükleme ve taşınabilir proje `ZIP` paketi.
- **Bağımsız macOS Masaüstü Uygulaması:** Yerel `AppKit + WKWebView` penceresi, özel uygulama simgesi ve gömülü Python çalışma zamanıyla tek tıkla kurulabilir `.app` / `.dmg` paketi.

---

## Mimari ve Teknoloji Yığını

| Katman | Teknoloji | Görev |
|---|---|---|
| Masaüstü Kabuğu | Swift (`AppKit`, `WKWebView`) | Yerel macOS penceresi, menü, dosya seçme/kaydetme ve yaşam döngüsü yönetimi |
| 3B Tarama Motoru | Swift (`RealityKit` / Object Capture) | Apple Silicon GPU üzerinde yerel fotogrametri |
| Geometri ve Ağ Kalibrasyonu | Python 3.12, FastAPI, NumPy, SciPy | RANSAC zemin temizleme, 3B yüzey kumpas yakalama, pürüzsüz ağ kalibrasyonu ve su geçirmez STL üretimi |
| Yapay Zekâ | Google Gemini API (`google-genai`) | Çok modlu bölgesel kumpas ölçüm planlama ve belirsizlik denetimi |
| 3B Arayüz | Vanilla JS (ES Modules), Three.js | Stüdyo aydınlatmalı dokulu 3B görüntüleyici, sahne içi 3B kumpas çeneleri ve kesim önizlemesi |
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
- Fotoğraflar, 3B taramalar, kalibre ağlar ve proje verileri yalnızca kullanıcının bilgisayarında tutulur; yalnızca AI kumpas planlaması istendiğinde özet görüntüler ve geometri bağlamı Gemini API'ye gönderilir.
- API anahtarları kaynak kodda yer almaz; yerel `.env` dosyası `chmod 600` ile korunur ve `.gitignore` tarafından hariç tutulur.
