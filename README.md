# Exclusão mútua com Apache ZooKeeper

Trabalho final de Sistemas Distribuídos I. Três processos independentes disputam um contador em arquivo, e o ZooKeeper garante que só um mexe nele por vez.

**Vídeo:** (inserir link)

## Requisitos

Linux com Java 11+ e Python 3. Usei Ubuntu 22.04, OpenJDK 11, ZooKeeper 3.9.7 e kazoo 2.11.0.

## Instalação

```bash
scripts/install_zookeeper.sh
export PATH=/opt/zookeeper/bin:$PATH
```

O script baixa o ZooKeeper do archive.apache.org, confere o SHA-512, instala em `/opt/zookeeper`, usa a pasta de dados `/var/lib/zookeeper`, copia o `conf/zoo.cfg` e cria o `.venv` com o kazoo. Para desinstalar: `scripts/install_zookeeper.sh --remove`.

## Etapa 1: servidor e zkCli

```bash
zkServer.sh version
zkServer.sh start
zkServer.sh status
zkCli.sh -server localhost:2181
```

No zkCli: `create /teste "ola"`, `ls /`, `get /teste`, `stat /teste`, `delete /teste`.

## Como o lock funciona

Cada cliente (`src/lock_client.py`) segue a receita clássica do ZooKeeper, usando só a API básica do kazoo:

1. Cria um znode **efêmero e sequencial** em `/locks/recurso/lock-`.
2. Lista os filhos e ordena pelo número de sequência.
3. Se o seu é o menor, entra na seção crítica.
4. Se não, coloca um watch só no znode imediatamente anterior e espera.
5. Quando é notificado, volta ao passo 2.
6. Ao terminar, apaga o próprio znode.

```
/locks/recurso
  lock-0000000000  C1  tem o lock
  lock-0000000001  C2  observa ...0000
  lock-0000000002  C3  observa ...0001
```

Cada um observa só o anterior para que, quando o lock é liberado, apenas um cliente acorde. Como o znode é efêmero, se o cliente morrer o servidor apaga o znode quando a sessão expira e a fila anda. Com Ctrl+C o cliente libera na hora; com `kill -9` a liberação acontece depois do timeout da sessão (4 s por padrão).

A espera usa `zk.handler.event_object()` do kazoo, que só é acionado pelo watch do ZooKeeper. Depois de acordar, o cliente consulta a fila de novo, então quem decide a vez é sempre o ZooKeeper. Não há mutex, semáforo nem flock.

## Testes

Com o servidor rodando:

```bash
scripts/test1.sh      # um cliente
scripts/test2.sh      # três clientes ao mesmo tempo
scripts/race_demo.sh  # os mesmos três, sem lock (contraprova)
```

Cada script zera o estado e termina com `src/verify.py`, que checa se houve sobreposição de seções críticas, se o contador final bate com o número de execuções e se a ordem de entrada seguiu a ordem dos znodes. Os dois primeiros devem passar; a contraprova deve falhar com o contador em 1.

Para rodar um cliente avulso:

```bash
source .venv/bin/activate
python src/lock_client.py --id C1 --cs-time 5
```

Outras flags: `--server`, `--session-timeout`, `--no-lock`, `--data-dir`.

## Onde cada exigência está

| Exigência | Onde |
|---|---|
| Instalação, versão, start, zkCli, create/get/delete | `scripts/install_zookeeper.sh` e comandos da Etapa 1 |
| Conectar, solicitar, aguardar, executar, liberar | `connect`, `request_lock`, `wait_for_turn`, `critical_section`, `release_lock` em `src/lock_client.py` |
| Znodes efêmeros e sequenciais | `create(..., ephemeral=True, sequence=True)` |
| Teste 1 | `scripts/test1.sh` |
| Teste 2 | `scripts/test2.sh` |
| Prova de exclusão mútua | `src/verify.py` |

## Limitações

O servidor roda sozinho (standalone); se ele cair, ninguém coordena nada. Num ambiente real o certo seria um ensemble de 3 ou 5 servidores. Também vale lembrar que um cliente que trava sem perder a conexão segura o lock para sempre.
