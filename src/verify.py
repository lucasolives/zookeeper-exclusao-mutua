#!/usr/bin/env python3
"""Verifica, a partir do log compartilhado, se a exclusão mútua foi respeitada.

Checagens:
  1. Nenhum par de intervalos [entrada, saída] da seção crítica se sobrepõe.
  2. O contador final é igual ao número de execuções registradas.
  3. A ordem de entrada segue a ordem crescente dos números de sequência
     dos znodes (a ordem das solicitações define quem acessa o recurso).
     Não se aplica a execuções sem lock (modo SEM_LOCK).

Código de saída: 0 se todas as checagens aplicáveis passarem, 1 caso contrário.
"""

import argparse
import os
import sys
from datetime import datetime

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
RESET = "\033[0m"


def fmt_ms(ms):
    return datetime.fromtimestamp(ms / 1000).strftime("%H:%M:%S.") + f"{ms % 1000:03d}"


def parse_line(line):
    """Converte 'chave=valor chave=valor ... | texto' em dicionário."""
    fields = line.split("|", 1)[0].split()
    record = dict(field.split("=", 1) for field in fields)
    record["entrada"] = int(record["entrada"])
    record["saida"] = int(record["saida"])
    return record


def result(ok, text):
    tag = f"{GREEN}APROVADO{RESET}" if ok else f"{RED}REPROVADO{RESET}"
    print(f"  [{tag}] {text}")
    return ok


def main():
    parser = argparse.ArgumentParser(description="Verificação de exclusão mútua")
    parser.add_argument("--data-dir", default="data",
                        help="pasta do contador e do log (padrão: data)")
    args = parser.parse_args()

    log_file = os.path.join(args.data_dir, "critical_section.log")
    counter_file = os.path.join(args.data_dir, "counter.txt")

    if not os.path.exists(log_file):
        print(f"{RED}Log não encontrado: {log_file}{RESET}")
        return 1

    with open(log_file) as f:
        records = [parse_line(line) for line in f if line.strip()]
    with open(counter_file) as f:
        counter = int(f.read().strip() or 0)

    records.sort(key=lambda r: r["entrada"])

    print("\nExecuções da seção crítica (ordenadas pelo horário de entrada):\n")
    print(f"  {'#':>2}  {'cliente':<8} {'pid':>7}  {'znode':<16} {'entrada':<12}  "
          f"{'saída':<12}  {'lido':>4} {'gravado':>7}  modo")
    for i, r in enumerate(records, 1):
        print(f"  {i:>2}  {r['cliente']:<8} {r['pid']:>7}  {r['znode']:<16} "
              f"{fmt_ms(r['entrada']):<12}  {fmt_ms(r['saida']):<12}  "
              f"{r['lido']:>4} {r['gravado']:>7}  {r['modo']}")

    print("\nResultado:\n")
    all_ok = True

    # 1. Sobreposição de intervalos
    overlaps = []
    for prev, cur in zip(records, records[1:]):
        if cur["entrada"] < prev["saida"]:
            overlaps.append((prev, cur))
    ok = result(not overlaps, "1. Nenhuma sobreposição de seções críticas")
    for prev, cur in overlaps:
        print(f"       {cur['cliente']} entrou às {fmt_ms(cur['entrada'])} antes de "
              f"{prev['cliente']} sair às {fmt_ms(prev['saida'])}")
    all_ok &= ok

    # 2. Contador final
    ok = result(counter == len(records),
                f"2. Contador final ({counter}) igual ao número de execuções ({len(records)})")
    all_ok &= ok

    # 3. Ordem das solicitações
    if any(r["modo"] == "SEM_LOCK" or r["znode"] == "-" for r in records):
        print(f"  [{YELLOW}NÃO SE APLICA{RESET}] 3. Ordem dos znodes "
              f"(execução sem lock, não há znodes)")
    else:
        seqs = [int(r["znode"].split("-")[1]) for r in records]
        ok = result(seqs == sorted(seqs),
                    "3. Acesso na ordem dos znodes sequenciais "
                    f"({' -> '.join(r['znode'] for r in records)})")
        all_ok &= ok

    status = f"{GREEN}EXCLUSÃO MÚTUA RESPEITADA{RESET}" if all_ok \
        else f"{RED}EXCLUSÃO MÚTUA VIOLADA{RESET}"
    print(f"\n{status}\n")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
