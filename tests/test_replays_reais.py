"""Replays de runs reais como teste de regressão (ver tests/replays/README.md).

Cada `tests/replays/*.json` é uma run gravada por quem joga. O teste reproduz headless pela
mesma `ReplayScene` do jogo e confere os hashes do estado até o último quadro. Se uma mudança
quebrar um destes, ela mudou o comportamento do jogo: ou é bug, ou é intencional e o replay
precisa ser regravado (e o motivo vai no commit). No CI roda em Linux e Windows: diferença de
ponto flutuante entre sistemas aparece aqui, e aí é um achado da engine.

Sem nenhum replay na pasta o teste dos arquivos pula; a conferência em si (`conferir`) é testada
com uma run gravada na hora, para o caminho estar pronto quando as runs chegarem.
"""
from pathlib import Path

import pytest

from helpers import make_app

from ouroboros.bootstrap.replay import Replay

from bullethell.replays import content_hash, verify
from bullethell.scenes import PLAYING

PASTA = Path(__file__).parent / "replays"
ARQUIVOS = sorted(PASTA.glob("*.json"))


def conferir(arquivo: Path, data) -> None:
    """Falha com o motivo se o replay de referência não serve ou não confere até o fim."""
    replay = Replay.load(arquivo)
    meta = replay.meta
    assert not meta.get("dev"), \
        f"{arquivo.name} foi gravado com o modo de desenvolvedor (trapaça dessincroniza): regravar"
    res = verify(replay, data)
    if res.desync_frame is not None:
        mudou = []
        if res.historical:
            mudou.append(f"gravado na v{replay.game_version or '?'} com o conteúdo "
                         f"{meta.get('content')} (hoje {content_hash()})")
        pytest.fail(f"{arquivo.name} dessincronizou no quadro {res.desync_frame} "
                    f"({res.desync_frame / 60:.1f} s). O comportamento mudou: bug, ou "
                    f"regravar com o motivo no commit. {'; '.join(mudou)}")
    assert res.frames == res.total, \
        f"{arquivo.name} parou no quadro {res.frames} de {res.total}"


@pytest.mark.skipif(not ARQUIVOS, reason="nenhum replay de referência em tests/replays/ ainda")
@pytest.mark.deterministico         # e nenhum sistema lê relógio ou sorteio global no caminho
@pytest.mark.parametrize("arquivo", ARQUIVOS, ids=[p.stem for p in ARQUIVOS])
def test_replay_real_confere_ate_o_fim(arquivo, data):
    conferir(arquivo, data)


def _gravar(data, frames: int = 180, dev: bool = False) -> Replay:
    app, inp = make_app(data)
    app.sel.update(mode="classic", diff="normal", boss="classic", skill="dash", weapon="spread")
    app.start_game()
    app._run_dev = dev
    for f in range(frames):
        inp.set_action_held("fire", True)
        inp.set_action_held("move_left", (f // 40) % 2 == 0)
        inp.set_action_held("move_right", (f // 40) % 2 == 1)
        inp.set_action_held("skill", f % 90 == 0)
        inp.poll()
        app.tick(1 / 60)
        assert app.state == PLAYING
    app._finish_run("abandon")
    return app.replay.replay()


def test_conferir_aceita_run_gravada_como_no_readme(data, tmp_path):
    arquivo = tmp_path / "classico_normal_spread.json"
    assert _gravar(data).save(arquivo)
    conferir(arquivo, data)


def test_conferir_recusa_run_com_modo_de_desenvolvedor(data, tmp_path):
    arquivo = tmp_path / "trapaca.json"
    assert _gravar(data, dev=True).save(arquivo)
    with pytest.raises(AssertionError, match="modo de desenvolvedor"):
        conferir(arquivo, data)


def test_conferir_diz_o_quadro_quando_o_comportamento_muda(data, tmp_path):
    original = _gravar(data)
    bits = original.bits.copy()
    bits[90:] = 0                       # "o jogo mudou" a partir do quadro 90
    arquivo = tmp_path / "mudou.json"
    assert Replay(original.actions, bits, original.dts, seed=0,
                  game_version=original.game_version, meta=original.meta,
                  hash_frames=original.hash_frames,
                  hash_values=original.hash_values).save(arquivo)
    with pytest.raises(pytest.fail.Exception, match="dessincronizou no quadro 120"):
        conferir(arquivo, data)
