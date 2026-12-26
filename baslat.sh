#!/bin/zsh
set -e
cd "$(dirname "$0")"

# Sanal ortam yoksa oluştur
if [ ! -d ".venv" ]; then
  echo "Python sanal ortamı hazırlanıyor..."
  /opt/homebrew/bin/python3.12 -m venv .venv
  .venv/bin/pip install -r backend/requirements.txt
fi

# Yerel Three.js dosyaları yoksa indir (depoyu şişirmemek için .gitignore içindedir)
if [ ! -f "frontend/vendor/three/build/three.module.js" ]; then
  echo "Three.js yerel dosyaları indiriliyor..."
  mkdir -p frontend/vendor/three
  curl -fSL https://registry.npmjs.org/three/-/three-0.170.0.tgz -o /tmp/parca_three.tgz
  tar -xzf /tmp/parca_three.tgz -C frontend/vendor/three --strip-components=1 package/build package/examples/jsm
  rm -f /tmp/parca_three.tgz
fi

echo "Parça Stüdyosu başlatılıyor: http://127.0.0.1:8000"
exec .venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
