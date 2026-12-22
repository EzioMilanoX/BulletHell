"""O que a cena faz por cima da simulação sem mexer nela: o registro de dano por padrão
(`mortes.jsonl` + tools/mortes_por_padrao.py), o graze que se ouve, a hitbox no foco, o
JOGAR AGORA da primeira abertura e a galeria de padrões do modo de desenvolvedor."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from helpers import make_app, press, step

from bullethell.composition import build_headless

from bullethell.scenes import (GALLERY_ITEM, GRAZE_SFX_GAP, MENU_GALLERY, MENU_MAIN, PLAYING,
                               PatternGalleryScene, WizardScene, MENU_TEST, gallery_catalog)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mortes_por_padrao  # noqa: E402


class _Audio:
    """IAudioEngine mínimo: aceita o banco de sfx e anota o que tocou."""

    def __init__(self):
        self.tocados = []

    def play_one_shot(self, sound_id, volume=1.0):
        self.tocados.append((sound_id, volume))

    def __getattr__(self, nome):
        return lambda *a, **k: None


def _jogar_ate_apanhar(app, inp, max_frames=3000):
    app.sel.update(mode="classic", diff="abissal", boss="classic", skill="none", weapon="padrao")
    app.save["sins_rush_cleared"] = True      # abissal liberado
    app.start_game()
    for _ in range(max_frames):
        inp.poll()
        app.tick(1 / 60)
        if app._hit_log or app.state != PLAYING:
            break


# ------------------------------------------------------------------ morte por padrão

def test_dano_anota_chefe_fase_padrao_dificuldade_e_arma(data, tmp_path):
    app, inp = make_app(data)
    app.files_dir = tmp_path
    _jogar_ate_apanhar(app, inp)
    assert app._hit_log, "parado no abissal, alguma bala acerta"
    ev = app._hit_log[0]
    assert ev["tipo"] == "dano" and ev["chefe"] == "classic" and ev["fase"] >= 1
    assert ev["dif"] == "abissal" and ev["arma"] == "padrao" and ev["perdeu"] >= 1
    assert ev["padroes"] and all("/" in p for p in ev["padroes"])
    assert app._pattern_time, "segundos de tela por padrão"

    app._finish_run("abandon")
    linhas = [json.loads(x) for x in
              (tmp_path / "mortes.jsonl").read_text(encoding="utf-8").splitlines()]
    assert linhas[-1]["tipo"] == "run" and linhas[-1]["danos"] == len(linhas) - 1
    assert linhas[-1]["resultado"] == "abandon"
    assert sum(linhas[-1]["tempo_por_padrao"].values()) > 0


def test_ranking_por_segundo_de_tela():
    linhas = [
        json.dumps({"tipo": "dano", "padroes": ["a/x"], "perdeu": 1, "chefe": "a", "fase": 1}),
        json.dumps({"tipo": "dano", "padroes": ["a/x", "a/y"], "perdeu": 1}),
        json.dumps({"tipo": "run", "dev": False, "tempo_por_padrao": {"a/x": 30, "a/y": 60}}),
        json.dumps({"tipo": "dano", "padroes": ["a/y"], "perdeu": 5}),
        json.dumps({"tipo": "run", "dev": True, "tempo_por_padrao": {"a/y": 1}}),
    ]
    rows = mortes_por_padrao.ranking(linhas)
    assert [r[0] for r in rows] == ["a/x", "a/y"]
    assert rows[0][1] == 1.5 and rows[0][3] == 3.0       # 1.5 dano em 30 s = 3/min
    assert rows[1][1] == 0.5, "a run com dev mode fica de fora"


def test_sem_pasta_nao_grava_nada(data):
    app, inp = make_app(data)
    _jogar_ate_apanhar(app, inp, max_frames=200)
    app._finish_run("abandon")                # files_dir None: não levanta


# ------------------------------------------------------------------ graze e hitbox

def test_graze_toca_estalo_com_intervalo_minimo(data):
    audio = _Audio()
    app, inp = make_app(data)
    app._audio = audio
    app.start_game()
    pl = app.world.get_pool("player").active_view()
    quadros = int(GRAZE_SFX_GAP * 60)         # dentro do intervalo mínimo
    for k in range(quadros):                  # um graze por quadro
        pl["graze"][0] += 1
        app._graze_feedback(app.world, 1 / 60)
    assert [s for s, _ in audio.tocados].count("graze") == 1
    for _ in range(2):                        # passa o intervalo
        app._graze_feedback(app.world, 1 / 60)
    pl["graze"][0] += 1
    app._graze_feedback(app.world, 1 / 60)
    grazes = [v for s, v in audio.tocados if s == "graze"]
    assert len(grazes) == 2
    assert all(v < 0.45 for v in grazes), "abaixo dos sfx de jogo"
    assert app.graze_flash_t > 0.0


def test_graze_esta_no_banco_de_sfx():
    banco = json.loads((Path(__file__).resolve().parents[1] / "bullethell" / "data" /
                        "sfx.json").read_text(encoding="utf-8"))
    assert banco["graze"]["duration"] <= 0.05


def test_hitbox_aparece_com_o_foco_segurado(data):
    app, inp = make_app(data, save={"unlocked_skills": ["none", "dash", "focus"]})
    app.sel.update(skill="focus")
    app.start_game()
    assert app._last_cfg["skill"] == "focus"
    assert not app._focus_active()
    inp.set_action_held("skill", True)
    inp.poll()
    app.tick(1 / 60)
    assert app._focus_active()
    app.world.get_pool("player").active_view()["focus_en"][0] = 0.0
    assert not app._focus_active(), "sem energia o foco não está ativo"


def test_sem_foco_nao_ha_hitbox_forcada(data):
    app, inp = make_app(data)
    app.start_game()
    inp.set_action_held("skill", True)
    inp.poll()
    app.tick(1 / 60)
    assert not app._focus_active()


# ------------------------------------------------------------------ jogar agora

def test_jogar_agora_so_na_primeira_abertura(data):
    app, inp = make_app(data)
    assert app._main_items()[0][0] == "play", "sem a flag (testes, save antigo)"
    app.quick_play = True
    assert app._main_items()[0][0] == "quick"
    press(app, inp, "confirm")
    assert app.state == PLAYING
    assert app._last_cfg == {"boss": "classic", "weapon": "padrao", "skill": "none",
                             "muts": frozenset(), "mode": "classic", "diff": "facil"}
    app._finish_run("abandon")
    assert app._main_items()[0][0] == "play", "some depois da primeira run"


def test_jogar_agora_usa_normal_quando_liberado(data):
    app, _ = make_app(data, save={"highest_cleared_diff": 2})
    assert app._quick_diff() == "normal"


# ------------------------------------------------------------------ galeria

def test_galeria_cobre_todos_os_padroes_dos_chefes(data):
    cat = gallery_catalog(data)
    usados = {int(e[0]) for b in data.bosses.values() for ph in b.phases for e in ph.emitters}
    assert {c[0] for c in cat} == usados
    assert len(cat) >= 60


def test_galeria_abre_da_secao_de_teste_e_isola_o_padrao(data):
    app, inp = make_app(data)
    app.dev_mode = True
    app.game_loop.push_scene(WizardScene(app, start_step=MENU_TEST))
    app.tick(1 / 60)
    assert GALLERY_ITEM[0] == "GALERIA DE PADRÕES"
    press(app, inp, "confirm")
    assert app.state == MENU_GALLERY
    gal = app.game_loop.current_scene
    assert isinstance(gal, PatternGalleryScene)
    for _ in range(2):
        for _ in range(150):                  # o anel clássico dispara a cada 1,6 s
            app.tick(1 / 60)
        ep = app.world.get_pool("emitter")
        assert {int(x) for x in ep.active_view()["pattern_id"][: ep.count]} == {gal.current[0]}
        assert app.world.get_pool("enemy_bullet").count > 0
        assert int(app.world.get_pool("player").active_view()["lives"][0]) >= 0
        press(app, inp, "gallery_next")
    assert gal.index == 2
    press(app, inp, "gallery_prev")
    assert gal.index == 1
    press(app, inp, "back")
    assert app.state == MENU_TEST


def test_galeria_leva_o_chefe_ate_a_fase_do_padrao(data):
    app, _ = make_app(data)
    cat = gallery_catalog(data)
    k = next(i for i, c in enumerate(cat) if c[3] >= 2)
    app.game_loop.push_scene(PatternGalleryScene(app, k))
    bv = app.world.get_pool("boss").active_view()
    assert int(bv["phase_idx"][0]) == cat[k][3]
    assert app.state != MENU_MAIN


# ------------------------------------------------------------------ leitura das balas

@pytest.mark.parametrize("boss", ["classic", "swarm", "truth", "sin", "purity", "icon", "twin_yin"])
def test_bala_desenhada_do_tamanho_do_raio_de_colisao(boss):
    """O círculo de cada bala inimiga (8 px × escala, ver PygameRenderer.draw_batch) tem o
    diâmetro do raio de colisão do JSON: o que se vê é o que acerta. Base para o núcleo da
    "leitura das balas" -- nunca um tamanho desenhado à mão."""
    world, inp = build_headless(boss_name=boss, difficulty="abissal")
    eb = world.get_pool("enemy_bullet")
    tp = world.get_pool("transform")
    vistas = 0
    for _ in range(240):
        step(world, inp)
        if not eb.count:
            continue
        rows = tp.dense_rows_of(eb.active_entity_indices())
        tv = tp.active_view()
        diam = 8.0 * tv["scale_x"][rows]
        raio = eb.active_view()["radius"][: eb.count]
        assert np.allclose(diam, 2.0 * raio, atol=1e-3), boss
        vistas += eb.count
    assert vistas > 0
