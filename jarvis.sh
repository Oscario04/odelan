#!/usr/bin/env bash
# Inicia Jarvis.
#   ./jarvis.sh        → servidor + panel web (detener: Ctrl+C)
#   ./jarvis.sh voz    → además activa la voz ("Odelan") y la ventana flotante
set -euo pipefail
cd "$(dirname "$0")"

[ -f .env ] || cp .env.example .env

# Si el arranque automático está activo, no lanzar una segunda copia (habría dos Jarvis escuchando).
if [ -z "${XPC_SERVICE_NAME:-}" ] || [[ "${XPC_SERVICE_NAME}" != com.jarvis.* ]]; then
  if launchctl print "gui/$(id -u)/com.jarvis.server" >/dev/null 2>&1; then
    echo "Jarvis ya está corriendo solo (arranque automático). Panel: http://127.0.0.1:8765"
    echo "Para administrarlo: ./autostart.sh estado | desactivar"
    exit 0
  fi
fi
mkdir -p data/logs

if ! curl -s --max-time 1 http://localhost:11434/api/version >/dev/null; then
  echo "Iniciando Ollama…"
  # Modelo siempre cargado (responde sin "despertar") y contexto de 8k tokens.
  OLLAMA_KEEP_ALIVE=-1 OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 nohup ollama serve > data/logs/ollama.log 2>&1 &
  for _ in $(seq 1 30); do curl -s --max-time 1 http://localhost:11434/api/version >/dev/null && break; sleep 0.5; done
fi

PORT=$(grep -E '^JARVIS_PORT=' .env | cut -d= -f2 || true)
PORT=${PORT:-8765}

if [ "${1:-}" = "voz" ]; then
  if ! curl -s --max-time 1 "http://127.0.0.1:${PORT}/api/status" >/dev/null; then
    uv run jarvis > data/logs/jarvis.log 2>&1 &
    SERVER_PID=$!
    trap 'kill $SERVER_PID 2>/dev/null' EXIT
    for _ in $(seq 1 40); do curl -s --max-time 1 "http://127.0.0.1:${PORT}/api/status" >/dev/null && break; sleep 0.5; done
  fi
  echo "Panel: http://127.0.0.1:${PORT}   ·   Diga \"Odelan\"   ·   Ctrl+C para detener"
  uv run --extra voz jarvis-voz
else
  echo "Jarvis listo en http://127.0.0.1:${PORT}"
  exec uv run jarvis
fi
