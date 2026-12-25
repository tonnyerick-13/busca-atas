#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

# Caminho rapido: se .venv e o hash de requirements.txt estiverem prontos, abre direto
if [[ -x "./.venv/bin/python" && -x "./.venv/bin/streamlit" ]]; then
  if "./.venv/bin/python" "scripts/setup_inicial.py" --verificar >/dev/null 2>&1; then
    echo "Iniciando o Busca Atas... (pressione Ctrl+C para encerrar)"
    exec "./.venv/bin/streamlit" run app.py --server.address 127.0.0.1
  fi
fi

# Procura Python 3.11+
if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERRO] Python 3.11+ não encontrado. Instale python3 e tente novamente."
  exit 1
fi

if ! python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >/dev/null 2>&1; then
  echo "[ERRO] É necessário Python 3.11 ou superior."
  exit 1
fi

set +e
python3 "scripts/setup_inicial.py"
SETUP_RC=$?
set -e

if [[ "$SETUP_RC" -eq 2 ]]; then
  exit 0
fi
if [[ "$SETUP_RC" -ne 0 ]]; then
  echo "[ERRO] A configuração inicial não foi concluída."
  exit 1
fi

echo
echo "Iniciando o Busca Atas... (pressione Ctrl+C para encerrar)"
exec "./.venv/bin/streamlit" run app.py --server.address 127.0.0.1
