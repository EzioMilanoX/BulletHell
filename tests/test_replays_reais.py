"""Replays de runs reais como teste de regressão (ver tests/replays/README.md).

Cada `tests/replays/*.json` é uma run gravada por quem joga. O teste reproduz headless pela
mesma `ReplayScene` do jogo e confere os hashes do estado até o último quadro. Se uma mudança
quebrar um destes, ela mudou o comportamento do jogo: ou é bug, ou é intencional e o replay
precisa ser regravado (e o motivo vai no commit). No CI roda em Linux e Windows: diferença de
ponto flutuante entre sistemas aparece aqui, e aí é um achado da engine.
"""
from pathlib import Path

import pytest

from ouroboros.bootstrap.replay import Replay

from bullethell.replays import verify

PASTA = Path(__file__).parent / "replays"
ARQUIVOS = sorted(PASTA.glob("*.json"))


@pytest.mark.skipif(not ARQUIVOS, reason="nenhum replay de referência em tests/replays/ ainda")
@pytest.mark.parametrize("arquivo", ARQUIVOS, ids=[p.stem for p in ARQUIVOS])
def test_replay_real_confere_ate_o_fim(arquivo, data):
    replay = Replay.load(arquivo)
    res = verify(replay, data)
    assert res.desync_frame is None, \
        f"{arquivo.name} dessincronizou no quadro {res.desync_frame} ({res.desync_frame / 60:.1f} s)"
    assert res.frames == res.total
