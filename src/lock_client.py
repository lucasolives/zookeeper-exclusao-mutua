#!/usr/bin/env python3
"""Cliente de exclusão mútua distribuída usando o Apache ZooKeeper.

Implementa a receita clássica de lock do ZooKeeper usando apenas a API
de baixo nível do kazoo (create, get_children, exists com watch, delete).
Nenhuma receita pronta (kazoo.recipe) e nenhum mecanismo local de
sincronização (mutex, semáforo, flock) é usado para a exclusão mútua.

Algoritmo:
  1. Garantir que o caminho pai /locks/recurso existe.
  2. Criar /locks/recurso/lock- como znode EFÊMERO e SEQUENCIAL.
  3. Listar os filhos e ordenar pelo número de sequência.
  4. Se o meu znode for o menor, o lock é meu.
  5. Se não, colocar watch apenas no antecessor imediato e esperar.
  6. Ao ser notificado, voltar ao passo 3.
  7. Liberar apagando o meu znode e encerrar a sessão.
"""

import argparse
import os
import signal
import sys
import time
from datetime import datetime

from kazoo.client import KazooClient, KazooState

LOCK_PATH = "/locks/recurso"
LOCK_PREFIX = "lock-"

# Cores ANSI para diferenciar os clientes no mesmo terminal
COLORS = ["\033[96m", "\033[93m", "\033[95m", "\033[92m", "\033[94m", "\033[91m"]
RESET = "\033[0m"


class Interrupted(Exception):
    """Levantada pelos handlers de SIGINT e SIGTERM."""


def now_ms():
    """Horário atual em milissegundos desde a época Unix."""
    return int(time.time() * 1000)


def fmt_ms(ms):
    """Formata um horário em ms como HH:MM:SS.mmm."""
    return datetime.fromtimestamp(ms / 1000).strftime("%H:%M:%S.") + f"{ms % 1000:03d}"


def sequence_number(name):
    """Extrai o número de sequência do nome do znode (lock-0000000007 -> 7)."""
    return int(name[len(LOCK_PREFIX):])


class LockClient:
    def __init__(self, client_id, server, cs_time, session_timeout, data_dir):
        self.client_id = client_id
        self.server = server
        self.cs_time = cs_time
        self.session_timeout = session_timeout
        self.data_dir = data_dir
        self.pid = os.getpid()
        self.zk = None
        self.my_znode = None  # caminho completo do meu znode
        self.closing = False  # True durante o encerramento normal da sessão
        self.color = COLORS[sum(map(ord, client_id)) % len(COLORS)]

    # Saída no terminal

    def log(self, event, detail=""):
        line = f"[{fmt_ms(now_ms())}] [{self.client_id} pid={self.pid}] {event}"
        if detail:
            line += f" {detail}"
        print(f"{self.color}{line}{RESET}", flush=True)

    # Passo 0: conexão

    def connect(self):
        """Conecta ao servidor ZooKeeper e abre uma sessão."""
        self.zk = KazooClient(hosts=self.server, timeout=self.session_timeout)
        self.zk.add_listener(self._on_state_change)
        self.zk.start(timeout=10)
        session_id = self.zk.client_id[0] if self.zk.client_id else 0
        self.log("CONECTADO", f"servidor={self.server} sessão=0x{session_id:x} "
                              f"timeout_sessão={self.session_timeout}s")

    def _on_state_change(self, state):
        # Roda na thread do kazoo. Apenas informa; não decide nada sobre o lock.
        if self.closing:
            return  # fechar a sessão de propósito também gera LOST
        if state == KazooState.SUSPENDED:
            self.log("AVISO", "conexão suspensa com o ZooKeeper")
        elif state == KazooState.LOST:
            self.log("AVISO", "sessão perdida: o znode efêmero foi removido pelo servidor")

    # Passos 1 e 2: solicitar o lock

    def request_lock(self):
        """Cria o znode efêmero e sequencial que representa o pedido de acesso."""
        self.zk.ensure_path(LOCK_PATH)
        self.my_znode = self.zk.create(
            f"{LOCK_PATH}/{LOCK_PREFIX}",
            value=f"{self.client_id} pid={self.pid}".encode(),
            ephemeral=True,   # some sozinho se a sessão do cliente acabar
            sequence=True,    # o servidor acrescenta um número crescente ao nome
        )
        self.log("SOLICITOU", f"znode criado: {self.my_znode}")

    # Passos 3 a 6: esperar a vez

    def wait_for_turn(self):
        """Bloqueia até o meu znode ser o de menor número de sequência."""
        my_name = self.my_znode.rsplit("/", 1)[1]
        while True:
            # Passo 3: lista os pedidos e ordena pelo número de sequência
            children = self.zk.get_children(LOCK_PATH)
            children.sort(key=sequence_number)
            queue = ", ".join(children)
            if my_name not in children:
                # Só acontece se a sessão expirou e o servidor apagou o znode
                raise RuntimeError(f"{my_name} não existe mais (sessão expirada)")

            # Passo 4: se o meu é o menor, o lock é meu
            if children[0] == my_name:
                self.log("ADQUIRIU", f"{my_name} é o menor da fila [{queue}]")
                return

            # Passo 5: observa apenas o antecessor imediato (evita efeito manada)
            predecessor = children[children.index(my_name) - 1]
            event = self.zk.handler.event_object()
            stat = self.zk.exists(f"{LOCK_PATH}/{predecessor}",
                                  watch=lambda _watched_event: event.set())
            if stat is None:
                # O antecessor sumiu entre o get_children e o exists: reavalia
                continue

            self.log("AGUARDANDO", f"observando antecessor {predecessor} fila [{queue}]")

            # O evento só é sinalizado pelo watch do ZooKeeper. A espera em
            # fatias de 0,5 s permite atender Ctrl+C/SIGTERM prontamente.
            while not event.is_set():
                event.wait(0.5)

            # Passo 6: fui notificado; volta ao passo 3 sem assumir que ganhou
            self.log("NOTIFICADO", f"{predecessor} foi removido, verificando a fila")

    # Seção crítica

    def critical_section(self, mode):
        """Lê o contador, espera, grava o valor incrementado e registra no log."""
        os.makedirs(self.data_dir, exist_ok=True)
        counter_file = os.path.join(self.data_dir, "counter.txt")
        log_file = os.path.join(self.data_dir, "critical_section.log")

        start = now_ms()
        try:
            with open(counter_file) as f:
                value = int(f.read().strip() or 0)
        except FileNotFoundError:
            value = 0
        self.log("SEÇÃO CRÍTICA", f"entrou; contador lido = {value}; "
                                  f"trabalhando por {self.cs_time}s")

        time.sleep(self.cs_time)  # simula trabalho e torna a concorrência visível

        new_value = value + 1
        with open(counter_file, "w") as f:
            f.write(f"{new_value}\n")
        end = now_ms()

        znode = self.my_znode.rsplit("/", 1)[1] if self.my_znode else "-"
        with open(log_file, "a") as f:
            f.write(
                f"entrada={start} saida={end} cliente={self.client_id} pid={self.pid} "
                f"znode={znode} lido={value} gravado={new_value} modo={mode} "
                f"| {fmt_ms(start)} -> {fmt_ms(end)}\n"
            )
        self.log("SEÇÃO CRÍTICA", f"saiu; contador gravado = {new_value}")

    # Passo 7: liberar

    def release_lock(self, reason=""):
        """Apaga o meu znode (libera o lock) e encerra a sessão."""
        if self.zk is None:
            return
        if self.my_znode is not None:
            try:
                self.zk.delete(self.my_znode)
            except Exception:
                pass  # já removido (por exemplo, sessão expirada)
            self.log("LIBEROU", f"{self.my_znode} apagado {reason}".strip())
            self.my_znode = None
        self.closing = True
        self.zk.stop()
        self.zk.close()
        self.zk = None


def handle_signal(signum, _frame):
    raise Interrupted(signal.Signals(signum).name)


def main():
    parser = argparse.ArgumentParser(description="Cliente de lock distribuído com ZooKeeper")
    parser.add_argument("--id", required=True, help="identificador do cliente (ex.: C1)")
    parser.add_argument("--server", default="localhost:2181",
                        help="endereço do ZooKeeper (padrão: localhost:2181)")
    parser.add_argument("--cs-time", type=float, default=2.0,
                        help="segundos dentro da seção crítica (padrão: 2.0)")
    parser.add_argument("--session-timeout", type=float, default=4.0,
                        help="timeout da sessão em segundos (padrão: 4.0)")
    parser.add_argument("--no-lock", action="store_true",
                        help="contraprova: executa a seção crítica SEM o lock")
    parser.add_argument("--data-dir", default="data",
                        help="pasta do contador e do log compartilhado (padrão: data)")
    args = parser.parse_args()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    client = LockClient(args.id, args.server, args.cs_time,
                        args.session_timeout, args.data_dir)

    try:
        if args.no_lock:
            client.log("INÍCIO", "modo SEM LOCK (contraprova): nenhuma coordenação")
            client.critical_section(mode="SEM_LOCK")
        else:
            client.connect()
            client.request_lock()
            client.wait_for_turn()
            client.critical_section(mode="COM_LOCK")
            client.release_lock()
        client.log("FIM")
        return 0
    except Interrupted as sig:
        # Ignora novos sinais enquanto libera o lock
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        client.log("INTERROMPIDO", f"recebeu {sig}")
        client.release_lock("(interrompido)")
        return 130
    finally:
        # Garante a liberação mesmo em caso de erro inesperado
        client.release_lock("(erro)")


if __name__ == "__main__":
    sys.exit(main())
