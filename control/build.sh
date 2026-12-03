#!/usr/bin/env bash
# Compila y prueba Jarvis Control, y la instala en ~/Applications.
# OJO: al volver a compilarla cambia su firma y macOS pide activar Accesibilidad otra vez (es una protección).
set -euo pipefail
cd "$(dirname "$0")"
NAME="Jarvis Control"
DEST="$HOME/Applications/$NAME.app"
WORK="$(mktemp -d)"
APP="$WORK/$NAME.app"
trap 'rm -rf "$WORK"' EXIT

echo "Probando las reglas de seguridad…"
xcrun swiftc -swift-version 5 -parse-as-library Core.swift Tests.swift -o "$WORK/tests"
"$WORK/tests" > "$WORK/tests.log" || { grep -E "FALLÓ|RESULTADO" "$WORK/tests.log"; echo "No se instaló nada."; exit 1; }
tail -1 "$WORK/tests.log"

echo "Compilando…"
mkdir -p "$APP/Contents/MacOS"
xcrun swiftc -O -swift-version 5 -parse-as-library Core.swift Mac.swift App.swift -o "$APP/Contents/MacOS/JarvisControl"
cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>mx.jarvis.control</string>
  <key>CFBundleName</key><string>Jarvis Control</string>
  <key>CFBundleDisplayName</key><string>Jarvis Control</string>
  <key>CFBundleExecutable</key><string>JarvisControl</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>LSUIElement</key><true/>
</dict></plist>
EOF
# "runtime" impide que otro programa meta código dentro de la app para usar su permiso
codesign --force --sign - --options runtime --identifier mx.jarvis.control "$APP"
codesign --verify --strict "$APP"

mkdir -p "$HOME/Applications"
if pgrep -xq JarvisControl; then
  echo "Jarvis Control está abierta. Ciérrala desde su menú (Salir) y vuelve a correr este comando. No se instaló nada."
  exit 1
fi
rm -rf "$DEST"
mv "$APP" "$DEST"
echo "✓ Instalada en: $DEST"
