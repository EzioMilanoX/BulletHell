"""Replays em arquivo (bullethell/replays.py): o meta que remonta a partida, guardar as últimas
runs e o melhor de cada chefe, a lista em REGISTROS › REPLAYS, a conferência headless do
`--verify-replay` e o "histórico, não confere" de outra versão."""
import pytest

from helpers import make_app, press

from ouroboros.bootstrap.replay import Replay

from bullethell import replays as rp
from bullethell.scenes import (GAMEOVER, MENU_RECORDS, MENU_REPLAYS, PLAYING, REPLAYING, WIN,
                               MainMenuScene, ReplayListScene)


def _drive(inp, f: int) -> None:
    inp.set_action_held("fire", True)
    inp.set_action_held("move_right", (f // 30) % 2 == 0)
    inp.set_action_held("move_left", (f // 30) % 2 == 1)
    inp.set_action_held("move_up", (f % 50) < 10)
    inp.set_action_held("weapon_3", f == 70)       # troca de arma no meio
    inp.set_action_held("weapon_1", f == 150)


def _record(app, inp, frames: int = 240, outcome: str = "lose"):
    app.sel.update(mode="classic", diff="facil", boss="classic", skill="none", weapon="padrao")
    app.start_game()
    assert app.state == PLAYING
    for f in range(frames):
        _drive(inp, f)
        inp.poll()
        app.tick(1 / 60)
        assert app.state == PLAYING
    for a in ("fire", "move_right", "move_left", "move_up", "weapon_3", "weapon_1"):
        inp.set_action_held(a, False)
    inp.poll()
    app._finish_run(outcome)
    return app.replay.replay()


def test_meta_remonta_a_partida_e_leva_o_resultado(data):
    app, inp = make_app(data)
    replay = _record(app, inp, outcome="abandon")
    m = replay.meta
    assert (m["mode"], m["boss"], m["diff"], m["weapon"], m["skill"], m["muts"]) == \
        ("classic", "classic", "facil", "padrao", "none", [])
    assert m["content"] == rp.content_hash() and m["outcome"] == "abandon"
    assert rp.cfg_from_meta(m)["muts"] == frozenset()
    assert rp.cfg_from_meta({"boss": "x"}) is None


def test_troca_de_arma_entra_no_replay_e_confere(data, tmp_path):
    """Antes as teclas 1-0 não eram gravadas: uma run com troca de arma dessincronizava."""
    app, inp = make_app(data)
    replay = _record(app, inp)
    assert replay.bits.any()
    path = tmp_path / "run.json"
    assert replay.save(path)
    res = rp.verify(Replay.load(path), data)
    assert res.ok and res.frames == 240 and not res.historical


def test_verify_aponta_o_quadro_da_divergencia(data):
    app, inp = make_app(data)
    replay = _record(app, inp)
    bits = replay.bits.copy()
    bits[100:] = 0                       # outra run a partir do quadro 100
    adulterado = Replay(replay.actions, bits, replay.dts, seed=0,
                        game_version=replay.game_version, meta=replay.meta,
                        hash_frames=replay.hash_frames, hash_values=replay.hash_values)
    res = rp.verify(adulterado, data)
    assert not res.ok
    assert res.desync_frame == 120       # o primeiro hash depois do quadro 100 (a cada 60)


def test_verify_file_codigos_de_saida(data, tmp_path, capsys):
    app, inp = make_app(data)
    replay = _record(app, inp)
    ok = tmp_path / "ok.json"
    replay.save(ok)
    assert rp.verify_file(ok) == 0
    vals = replay.hash_values.copy()
    vals[1] ^= 1                         # o hash do quadro 60 não bate mais
    bad = Replay(replay.actions, replay.bits, replay.dts, game_version=replay.game_version,
                 meta=replay.meta, hash_frames=replay.hash_frames, hash_values=vals)
    bad.save(tmp_path / "bad.json")
    assert rp.verify_file(tmp_path / "bad.json") == 1
    assert "quadro 60" in capsys.readouterr().out
    (tmp_path / "lixo.json").write_text("{}", encoding="utf-8")
    assert rp.verify_file(tmp_path / "lixo.json") == 2


def test_outra_versao_abre_como_historico(data):
    app, inp = make_app(data)
    replay = _record(app, inp)
    velho = Replay(replay.actions, replay.bits, replay.dts, game_version="1.0.0",
                   meta=dict(replay.meta, content="00000000"))
    assert rp.is_historical(velho, rp.content_hash())
    assert rp.verify(velho, data).historical


def test_content_hash_ignora_fim_de_linha(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "x.json").write_bytes(b'{\n "k": 1\n}\n')
    (b / "x.json").write_bytes(b'{\r\n "k": 1\r\n}\r\n')
    assert rp.content_hash(a) == rp.content_hash(b)
    (b / "x.json").write_bytes(b'{"k": 2}')
    assert rp.content_hash(a) != rp.content_hash(b)


def test_fim_de_run_grava_ultimas_e_o_melhor(data, tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "KEEP_LAST", 2)
    app, inp = make_app(data)
    app.files_dir = tmp_path
    for _ in range(3):
        _record(app, inp, frames=90)
    ultimas = sorted((tmp_path / "replays" / "ultimas").glob("*.json"))
    assert len(ultimas) == 2, "gira: só as últimas KEEP_LAST"
    assert not (tmp_path / "replays" / "melhores").exists(), "derrota não é melhor"

    _record(app, inp, frames=200, outcome="win")
    best = tmp_path / "replays" / "melhores" / "classic_classic_facil.json"
    assert Replay.load(best).frame_count == 200
    _record(app, inp, frames=300, outcome="win")          # mais lenta: não troca
    assert Replay.load(best).frame_count == 200
    _record(app, inp, frames=120, outcome="win")          # mais rápida: troca
    assert Replay.load(best).frame_count == 120


def test_run_curta_demais_nao_grava(data, tmp_path):
    app, inp = make_app(data)
    app.files_dir = tmp_path
    _record(app, inp, frames=rp.MIN_FRAMES - 1)
    assert not (tmp_path / "replays").exists()


def test_vitoria_com_dev_mode_nao_vira_melhor(data, tmp_path):
    app, inp = make_app(data)
    app.files_dir = tmp_path
    app.dev_mode = True
    _record(app, inp, frames=90, outcome="win")
    assert not (tmp_path / "replays" / "melhores").exists()
    assert list((tmp_path / "replays" / "ultimas").glob("*.json"))


def test_registros_lista_e_reproduz_um_replay(data, tmp_path):
    app, inp = make_app(data)
    app.files_dir = tmp_path
    _record(app, inp, frames=120)
    app.game_loop.reset_scenes(MainMenuScene(app))
    press(app, inp, "move_down")
    press(app, inp, "move_down")
    press(app, inp, "confirm")
    assert app.state == MENU_RECORDS
    press(app, inp, "confirm")
    assert app.state == MENU_REPLAYS
    lista = app.game_loop.current_scene
    assert isinstance(lista, ReplayListScene) and len(lista.entries) == 1
    press(app, inp, "confirm")
    assert app.state == REPLAYING and app._replay_from_file
    guard = 0
    while app.state == REPLAYING and guard < 200:
        app.tick(1 / 60)
        guard += 1
    assert app.state in (WIN, GAMEOVER)
    assert not app._replay_input.desynced
    press(app, inp, "back")
    assert app.state == MENU_REPLAYS, "ESC no fim de um replay da lista volta para a lista"


def test_lista_sem_pasta_fica_vazia(data):
    app, inp = make_app(data)
    app.game_loop.push_scene(ReplayListScene(app))
    press(app, inp, "confirm")                 # nada para abrir: não quebra
    assert app.state == MENU_REPLAYS
    press(app, inp, "back")
    assert app.state != MENU_REPLAYS


@pytest.mark.parametrize("arquivo", ["{}", "não é json", '{"format": "outro"}'])
def test_lista_ignora_arquivo_ilegivel(tmp_path, arquivo):
    pasta = tmp_path / "ultimas"
    pasta.mkdir()
    (pasta / "x.json").write_text(arquivo, encoding="utf-8")
    assert rp.list_replays(tmp_path) == []
