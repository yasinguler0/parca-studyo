#!/bin/zsh
set -e
cd "$(dirname "$0")"

# 1) Python sanal ortamı ve paketler
if [ ! -d ".venv" ]; then
  echo "Python sanal ortamı hazırlanıyor..."
  /opt/homebrew/bin/python3.12 -m venv .venv
fi
if ! .venv/bin/python -c "import fastapi, uvicorn, multipart, numpy, PIL, build123d, google.genai, dotenv" 2>/dev/null; then
  .venv/bin/pip install -q -r backend/requirements.txt || echo "Uyarı: Python paketleri kontrol edilemedi (internet bağlantısını kontrol edin)."
fi

# 2) Yerel Three.js dosyaları (depoyu şişirmemek için .gitignore içindedir)
if [ ! -f "frontend/vendor/three/build/three.module.js" ]; then
  echo "Three.js yerel dosyaları indiriliyor..."
  mkdir -p frontend/vendor/three
  curl -fSL https://registry.npmjs.org/three/-/three-0.170.0.tgz -o /tmp/parca_three.tgz
  tar -xzf /tmp/parca_three.tgz -C frontend/vendor/three --strip-components=1 package/build package/examples/jsm
  rm -f /tmp/parca_three.tgz
fi

# 3) Swift tarama programı (Apple Object Capture)
if [ ! -x "scanner/.build/release/parca-tarama" ]; then
  echo "Tarama programı derleniyor (ilk seferde yaklaşık 1 dakika)..."
  swift build -c release --package-path scanner --disable-sandbox
fi

echo "Parça Stüdyosu başlatılıyor: http://127.0.0.1:8000"
exec .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
