#!/usr/bin/env bash
# Teste 2: acesso concorrente.
# Três clientes independentes pedem o lock com 0,2 s de diferença entre eles.
#
# Variáveis: SERVER (padrão localhost:2181), CS_TIME (padrão 2)

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${REPO_DIR}/.venv/bin/python"
SERVER="${SERVER:-localhost:2181}"
CS_TIME="${CS_TIME:-2}"

cd "${REPO_DIR}"
echo "=== Teste 2: acesso concorrente (3 clientes) ==="
scripts/reset_state.sh
echo

pids=()
# Repassa Ctrl+C aos clientes para que liberem seus znodes
trap 'kill -TERM "${pids[@]}" 2>/dev/null' INT TERM

for id in C1 C2 C3; do
    "${PYTHON}" src/lock_client.py --id "${id}" --server "${SERVER}" --cs-time "${CS_TIME}" &
    pids+=("$!")
    sleep 0.2
done

wait "${pids[@]}" || echo "Aviso: algum cliente terminou com erro."

"${PYTHON}" src/verify.py
