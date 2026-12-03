#!/usr/bin/env bash
# Instala o Apache ZooKeeper em modo standalone no Linux.
#
# Uso:
#   scripts/install_zookeeper.sh            instala
#   scripts/install_zookeeper.sh --remove   para o servidor e remove a instalação
#
# Variáveis que podem ser alteradas pelo ambiente:
#   ZK_VERSION  versão do ZooKeeper (padrão 3.9.7)
#   ZK_DATA     pasta de dados do servidor (padrão /var/lib/zookeeper)

set -euo pipefail

ZK_VERSION="${ZK_VERSION:-3.9.7}"
ZK_NAME="apache-zookeeper-${ZK_VERSION}-bin"
ZK_URL="https://archive.apache.org/dist/zookeeper/zookeeper-${ZK_VERSION}/${ZK_NAME}.tar.gz"
ZK_DIR="/opt/${ZK_NAME}"
ZK_LINK="/opt/zookeeper"
ZK_DATA="${ZK_DATA:-/var/lib/zookeeper}"

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
USUARIO="$(id -un)"
GRUPO="$(id -gn)"

remover() {
    echo "Isto vai parar o servidor e apagar:"
    echo "  /opt/apache-zookeeper-*"
    echo "  ${ZK_LINK}"
    echo "  ${ZK_DATA}"
    read -r -p "Confirma? (s/N) " resposta
    if [[ "${resposta}" != "s" && "${resposta}" != "S" ]]; then
        echo "Cancelado."
        exit 0
    fi

    if [[ -x "${ZK_LINK}/bin/zkServer.sh" ]]; then
        if "${ZK_LINK}/bin/zkServer.sh" status >/dev/null 2>&1; then
            echo "==> Parando o servidor"
            "${ZK_LINK}/bin/zkServer.sh" stop
        fi
    fi

    echo "==> Removendo arquivos"
    sudo rm -rf /opt/apache-zookeeper-*
    sudo rm -f "${ZK_LINK}"
    sudo rm -rf "${ZK_DATA}"
    echo "Remoção concluída."
}

instalar() {
    echo "==> 1/6 Verificando o Java"
    if ! command -v java >/dev/null 2>&1; then
        echo "Java não encontrado. Instalando OpenJDK 11."
        sudo apt update
        sudo apt install -y openjdk-11-jre-headless
    fi
    java -version

    echo "==> 2/6 Baixando o ZooKeeper ${ZK_VERSION} e conferindo o SHA-512"
    if [[ -d "${ZK_DIR}" ]]; then
        echo "${ZK_DIR} já existe, download ignorado."
    else
        tmp="$(mktemp -d)"
        trap 'rm -rf "${tmp}"' EXIT
        (
            cd "${tmp}"
            wget -q --show-progress "${ZK_URL}"
            wget -q "${ZK_URL}.sha512"
            sha512sum -c "${ZK_NAME}.tar.gz.sha512"
        )
        echo "==> 3/6 Extraindo em /opt"
        sudo tar -xzf "${tmp}/${ZK_NAME}.tar.gz" -C /opt
    fi
    sudo ln -sfn "${ZK_DIR}" "${ZK_LINK}"
    sudo chown -R "${USUARIO}:${GRUPO}" "${ZK_DIR}"

    echo "==> 4/6 Criando a pasta de dados ${ZK_DATA}"
    sudo mkdir -p "${ZK_DATA}"
    sudo chown -R "${USUARIO}:${GRUPO}" "${ZK_DATA}"

    echo "==> 5/6 Copiando conf/zoo.cfg"
    cp "${REPO_DIR}/conf/zoo.cfg" "${ZK_LINK}/conf/zoo.cfg"

    echo "==> 6/6 Criando o ambiente Python (.venv) com kazoo"
    if [[ ! -d "${REPO_DIR}/.venv" ]]; then
        python3 -m venv "${REPO_DIR}/.venv"
    fi
    "${REPO_DIR}/.venv/bin/pip" install -q -r "${REPO_DIR}/requirements.txt"

    echo
    echo "Instalação concluída. Próximos passos:"
    echo "  export PATH=${ZK_LINK}/bin:\$PATH"
    echo "  zkServer.sh start"
    echo "  source .venv/bin/activate"
}

case "${1:-}" in
    --remove) remover ;;
    "") instalar ;;
    *) echo "Uso: $0 [--remove]"; exit 1 ;;
esac
