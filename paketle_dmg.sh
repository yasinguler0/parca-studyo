#!/bin/zsh
# Parça Stüdyosu — Tam Bağımsız macOS Uygulaması (.app) ve Kurulum Paketi (.dmg) Üretici
# Seçenek 2: Python 3.12 + build123d (nanocct OpenCascade) + scipy + numpy + FastAPI +
#            Apple Object Capture (parca-tarama) + Yerel macOS Penceresi (ParcaStudyoApp)
#            tek bir taşınabilir .app ve sürükle-bırak .dmg paketi içinde birleştirilir.

set -euo pipefail
cd "$(dirname "$0")"
KOK="$(pwd)"

UYG_ADI="Parça Stüdyosu"
DMG_ADI="ParcaStudyo.dmg"
BUILD_DIR="$KOK/build"
DIST_DIR="$KOK/dist"
APP_DIR="$DIST_DIR/$UYG_ADI.app"

echo "=== [1/7] Ön Hazırlık ve Klasör Temizliği ==="
rm -rf "$BUILD_DIR" "$DIST_DIR"
mkdir -p "$BUILD_DIR" "$DIST_DIR"

if [ ! -f "frontend/vendor/three/build/three.module.js" ]; then
  echo "Three.js yerel dosyaları indiriliyor..."
  mkdir -p frontend/vendor/three
  curl -fSL https://registry.npmjs.org/three/-/three-0.170.0.tgz -o /tmp/parca_three.tgz
  tar -xzf /tmp/parca_three.tgz -C frontend/vendor/three --strip-components=1 package/build package/examples/jsm
  rm -f /tmp/parca_three.tgz
fi

echo "=== [2/7] Uygulama Simgesi (AppIcon.icns) Üretiliyor ==="
.venv/bin/python macos_app/ikon_uret.py "$BUILD_DIR/AppIcon.iconset"
/usr/bin/iconutil -c icns "$BUILD_DIR/AppIcon.iconset" -o "$BUILD_DIR/AppIcon.icns"

echo "=== [3/7] Yerel Swift İkilileri Derleniyor (parca-tarama + ParcaStudyoApp) ==="
swift build -c release --package-path scanner --disable-sandbox
swift build -c release --package-path macos_app --disable-sandbox

echo "=== [4/7] Tam Bağımsız Python + build123d (nanocct) Sunucusu Paketleniyor (PyInstaller) ==="
.venv/bin/pyinstaller \
  --noconfirm \
  --clean \
  --onedir \
  --name "parca-sunucu" \
  --distpath "$BUILD_DIR/py_dist" \
  --workpath "$BUILD_DIR/py_work" \
  --specpath "$BUILD_DIR" \
  --collect-all build123d \
  --collect-all nanocct \
  --collect-all bd_materials \
  --collect-all ocp_gordon \
  --collect-all ocpsvg \
  --collect-all lib3mf \
  --collect-all threejs_materials \
  --collect-all certifi \
  --collect-submodules uvicorn \
  --collect-submodules fastapi \
  --collect-submodules google.genai \
  --collect-submodules multipart \
  --collect-submodules python_multipart \
  --collect-submodules scipy.spatial \
  --exclude-module tkinter \
  sunucu_baslat.py

echo "=== [5/7] macOS Uygulama Paketi ($UYG_ADI.app) Oluşturuluyor ==="
mkdir -p "$APP_DIR/Contents/MacOS"
mkdir -p "$APP_DIR/Contents/Resources/bin"

cp "macos_app/.build/release/ParcaStudyoApp" "$APP_DIR/Contents/MacOS/ParcaStudyoApp"
chmod +x "$APP_DIR/Contents/MacOS/ParcaStudyoApp"

cp "$BUILD_DIR/AppIcon.icns" "$APP_DIR/Contents/Resources/AppIcon.icns"
cp "scanner/.build/release/parca-tarama" "$APP_DIR/Contents/Resources/bin/parca-tarama"
chmod +x "$APP_DIR/Contents/Resources/bin/parca-tarama"

cp -R "frontend" "$APP_DIR/Contents/Resources/frontend"
cp -R "$BUILD_DIR/py_dist/parca-sunucu" "$APP_DIR/Contents/Resources/sunucu"
chmod +x "$APP_DIR/Contents/Resources/sunucu/parca-sunucu"

printf "APPL????" > "$APP_DIR/Contents/PkgInfo"

cat > "$APP_DIR/Contents/Info.plist" << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>tr</string>
  <key>CFBundleDisplayName</key>
  <string>Parça Stüdyosu</string>
  <key>CFBundleExecutable</key>
  <string>ParcaStudyoApp</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.parcastudyo.desktop</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>Parça Stüdyosu</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundleVersion</key>
  <string>100</string>
  <key>LSMinimumSystemVersion</key>
  <string>13.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
EOF

echo "=== [6/7] Apple Silicon Yerel Kod İmzası (Ad-Hoc Codesign) ve Doğrulama ==="
/usr/bin/codesign --force --deep --sign - "$APP_DIR"
/usr/bin/codesign --verify --deep --strict "$APP_DIR"

echo "Gömülü CAD motoru (parca-sunucu --calistir-kod) kendi kendine test ediliyor..."
"$APP_DIR/Contents/Resources/sunucu/parca-sunucu" --calistir-kod "
from build123d import Box, Cylinder
from scipy.spatial import cKDTree
import google.genai
p = Box(20, 10, 5) - Cylinder(2, 5)
assert round(p.volume, 1) > 900
print('GOMULU_CAD_TESTI_BASARILI hacim=', round(p.volume, 2))
"

echo "=== [7/7] Sürükle-Bırak Kurulum Diski ($DMG_ADI) Oluşturuluyor ==="
DMG_SAHNE="$BUILD_DIR/dmg_icerik"
mkdir -p "$DMG_SAHNE"
cp -R "$APP_DIR" "$DMG_SAHNE/"
ln -s /Applications "$DMG_SAHNE/Applications"

/usr/bin/hdiutil create \
  -volname "Parça Stüdyosu" \
  -srcfolder "$DMG_SAHNE" \
  -ov \
  -format UDZO \
  "$DIST_DIR/$DMG_ADI"

echo ""
echo "=========================================================="
echo "TAMAMLANDI!"
echo "Uygulama : $APP_DIR"
echo "DMG Dosya: $DIST_DIR/$DMG_ADI"
du -sh "$APP_DIR" "$DIST_DIR/$DMG_ADI"
echo "=========================================================="
