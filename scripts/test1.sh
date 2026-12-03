#!/usr/bin/env bash
# Teste 1: acesso individual.
# Um único cliente adquire o lock, executa a seção crítica e libera.
#
# Variáveis: SERVER (padrão localhost:2181), CS_TIME (padrão 2)

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${REPO_DIR}/.venv/bin/python"
SERVER="${SERVER:-localhost:2181}"
CS_TIME="${CS_TIME:-2}"

cd "${REPO_DIR}"
echo "=== Teste 1: acesso individual ==="
scripts/reset_state.sh
echo

"${PYTHON}" src/lock_client.py --id C1 --server "${SERVER}" --cs-time "${CS_TIME}"

"${PYTHON}" src/verify.py
