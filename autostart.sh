#!/usr/bin/env bash
# Arranque automático de Jarvis al iniciar sesión en la Mac (LaunchAgents de macOS).
#   ./autostart.sh activar     → servidor + voz arrancan solos al iniciar sesión (y ahora mismo)
#   ./autostart.sh desactivar  → los quita (Jarvis deja de arrancar solo)
#   ./autostart.sh estado      → muestra si están corriendo
# Solo toca com.jarvis.server y com.jarvis.voz; no afecta otros programas.
set -euo pipefail
cd "$(dirname "$0")"
JARVIS="$(pwd)"
AGENTS="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"
LOGS="$JARVIS/data/logs"
PATH_ENV="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

plist() {  # nombre, comando
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jarvis.$1</string>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>-c</string><string>$2</string></array>
  <key>WorkingDirectory</key><string>$JARVIS</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATH_ENV</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>15</integer>
  <key>LimitLoadToSessionType</key><string>Aqua</string>
  <key>ProcessType</key><string>Interactive</string>
  <key>StandardOutPath</key><string>$LOGS/$1.log</string>
  <key>StandardErrorPath</key><string>$LOGS/$1.log</string>
</dict>
</plist>
EOF
}

case "${1:-estado}" in
  activar)
    mkdir -p "$AGENTS" "$LOGS"
    [ -f .env ] || cp .env.example .env
    plist server "cd '$JARVIS' && exec ./jarvis.sh" > "$AGENTS/com.jarvis.server.plist"
    plist voz "cd '$JARVIS' && exec uv run --extra voz jarvis-voz" > "$AGENTS/com.jarvis.voz.plist"
    for n in server voz; do
      launchctl bootout "$DOMAIN/com.jarvis.$n" 2>/dev/null || true
      launchctl bootstrap "$DOMAIN" "$AGENTS/com.jarvis.$n.plist"
    done
    echo "✓ Jarvis arrancará solo al iniciar sesión. Ya está arrancando."
    echo "  Registros: $LOGS/server.log y $LOGS/voz.log"
    ;;
  desactivar)
    for n in voz server; do
      launchctl bootout "$DOMAIN/com.jarvis.$n" 2>/dev/null || true
      rm -f "$AGENTS/com.jarvis.$n.plist"
    done
    pkill -f "ollama serve" 2>/dev/null || true
    echo "✓ Arranque automático desactivado y Jarvis detenido."
    ;;
  estado)
    for n in server voz; do
      if launchctl print "$DOMAIN/com.jarvis.$n" >/dev/null 2>&1; then
        state=$(launchctl print "$DOMAIN/com.jarvis.$n" | awk -F'= ' '/^\tstate/{print $2; exit}')
        echo "com.jarvis.$n: activo ($state)"
      else
        echo "com.jarvis.$n: no instalado"
      fi
    done
    ;;
  *) echo "Uso: $0 activar | desactivar | estado"; exit 1 ;;
esac
