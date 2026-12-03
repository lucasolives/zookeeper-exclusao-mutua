#!/usr/bin/env bash
# Zera o estado entre execuções: contador, log compartilhado e znodes de lock.
#
# Variáveis: ZK_HOME (padrão /opt/zookeeper), SERVER (padrão localhost:2181)

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ZK_HOME="${ZK_HOME:-/opt/zookeeper}"
SERVER="${SERVER:-localhost:2181}"

rm -rf "${REPO_DIR}/data"
mkdir -p "${REPO_DIR}/data"
echo 0 > "${REPO_DIR}/data/counter.txt"
echo "Contador zerado e log apagado (${REPO_DIR}/data)."

# Remove /locks e todos os znodes abaixo dele, se existirem
# (timeout evita que o zkCli fique tentando reconectar se o servidor estiver parado)
saida="$(timeout 15 "${ZK_HOME}/bin/zkCli.sh" -server "${SERVER}" deleteall /locks 2>&1)" \
    && status=0 || status=$?
if grep -q "Node does not exist" <<< "${saida}"; then
    echo "Nenhum znode antigo em /locks."
elif [[ ${status} -eq 124 ]] || grep -qE "ConnectionLoss|Connection refused|KeeperErrorCode" <<< "${saida}"; then
    echo "Aviso: não foi possível limpar /locks (o servidor está rodando?)."
else
    echo "Znodes antigos em /locks removidos."
fi
