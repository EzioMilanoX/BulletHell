"""Ranking dos padrões que mais tiram vida por segundo de tela.

Lê o `mortes.jsonl` que o jogo grava ao lado do save (uma linha por dano + uma de resumo por
run, ver `GameApp._write_hit_log`) e imprime, por padrão: danos, segundos de tela e danos por
minuto. Um dano com 2 padrões ativos conta meio para cada. Runs com o modo de desenvolvedor
ficam de fora (use --com-dev para incluir).

    python tools/mortes_por_padrao.py [mortes.jsonl] [--min-segundos 20] [--com-dev]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path


def ranking(lines, min_seconds: float = 0.0, with_dev: bool = False) -> list:
    """[(padrão, danos, segundos, danos por minuto, chefes)] do pior para o melhor."""
    hits = defaultdict(float)
    seconds = defaultdict(float)
    bosses = defaultdict(set)
    pending = []                       # danos da run ainda sem o resumo
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("tipo") == "dano":
            pending.append(ev)
        elif ev.get("tipo") == "run":
            if with_dev or not ev.get("dev"):
                for name, s in ev.get("tempo_por_padrao", {}).items():
                    seconds[name] += float(s)
                for d in pending:
                    pats = d.get("padroes") or ["(sem padrão)"]
                    for name in pats:
                        hits[name] += float(d.get("perdeu", 1)) / len(pats)
                        bosses[name].add(f"{d.get('chefe', '?')} f{d.get('fase', '?')}")
            pending = []
    out = []
    for name in set(hits) | set(seconds):
        s = seconds.get(name, 0.0)
        if s < min_seconds:
            continue
        per_min = hits[name] / s * 60.0 if s > 0 else float("inf")
        out.append((name, hits[name], s, per_min, sorted(bosses[name])))
    out.sort(key=lambda r: (-r[3], -r[1]))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("arquivo", nargs="?", default="mortes.jsonl")
    ap.add_argument("--min-segundos", type=float, default=20.0,
                    help="ignora padrões com menos tempo de tela que isto (pouco dado)")
    ap.add_argument("--com-dev", action="store_true", help="inclui runs com o modo de desenvolvedor")
    args = ap.parse_args(argv)
    path = Path(args.arquivo)
    if not path.is_file():
        print(f"{path} não existe: jogue algumas runs (o jogo grava ao lado do save)")
        return 1
    rows = ranking(path.read_text(encoding="utf-8").splitlines(), args.min_segundos, args.com_dev)
    if not rows:
        print("nenhum padrão com tempo de tela suficiente ainda")
        return 0
    print(f"{'padrão':34} {'danos':>6} {'tela (s)':>9} {'danos/min':>10}  onde")
    for name, h, s, pm, where in rows:
        print(f"{name:34} {h:6.1f} {s:9.1f} {pm:10.2f}  {', '.join(where[:3])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
