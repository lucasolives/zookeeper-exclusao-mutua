#!/usr/bin/env bash
# Contraprova: os mesmos três clientes executam a seção crítica SEM o lock.
# Esperado: seções críticas sobrepostas e contador final menor que 3.
#
# Variáveis: CS_TIME (padrão 2)

set -uo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${REPO_DIR}/.venv/bin/python"
CS_TIME="${CS_TIME:-2}"

cd "${REPO_DIR}"
echo "=== Contraprova: 3 clientes SEM lock ==="
scripts/reset_state.sh
echo

pids=()
for id in C1 C2 C3; do
    "${PYTHON}" src/lock_client.py --id "${id}" --cs-time "${CS_TIME}" --no-lock &
    pids+=("$!")
    sleep 0.2
done
wait "${pids[@]}"

"${PYTHON}" src/verify.py
