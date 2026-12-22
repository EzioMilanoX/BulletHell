"""Determinismo vigiado: a regra "nada de RNG global nem relógio real nos sistemas" (CLAUDE.md,
seção Replay) deixa de ser só texto.

* A marca `deterministico` (plugin da engine, `ouroboros.testing`, ligado no conftest.py) faz
  cada `World.step` de um teste marcado levantar `NondeterminismError` se algum sistema ler o
  relógio (`time.*`) ou o sorteio global (`random.*`, `numpy.random.*`).
* O plugin troca o atributo do módulo: quem fizesse `from time import perf_counter` passaria.
  Por isso também há uma conferência estática: nenhum módulo do jogo importa relógio/sorteio
  (fora `replays.py`, que dá nome ao arquivo da run fora da partida) nem chama `hash()` -- o
  `hash()` de texto muda a cada processo (PYTHONHASHSEED).
* `N_SEQUENCIAS` runs com entradas sorteadas (por um `random.Random(semente)` do próprio teste),
  em configurações sorteadas, gravadas e reproduzidas pela `ReplayScene`: a reprodução tem de
  bater quadro a quadro e nos hashes de estado.

Cada run vai até 1 min (o do plano); a que perde antes (entrada sorteada morre bastante) acaba
antes -- as 20 juntas levam uns 15 s. As probabilidades das teclas são chute.
"""
import ast
import random
import time
from pathlib import Path

import numpy as np
import pytest

from helpers import make_app

from ouroboros.testing import NondeterminismError

from bullethell import scenes
from bullethell.composition import build_headless
from bullethell.game_systems import PlayerControlSystem
from bullethell.scenes import PLAYING, REPLAY_ACTIONS, REPLAYING

N_SEQUENCIAS = 20
DURACAO_S = 60
PACOTE = Path(scenes.__file__).parent

# save com tudo liberado: o start_game não troca a seleção sorteada por uma liberada
SAVE_TUDO = {"highest_cleared_diff": len(scenes.DIFFS), "sins_rush_cleared": True,
             "omega_unlocked": True,
             "unlocked_skills": [s[0] for s in scenes.SKILLS],
             "unlocked_mutators": [m[0] for m in scenes.MUTATORS],
             "skill_plus_unlocked": [s[0] for s in scenes.SKILLS],
             "weapon_plus_unlocked": [w[0] for w in scenes.WEAPONS]}

# chance de cada tecla estar segurada quando é sorteada de novo (chute)
CHANCE = {"move_up": 0.3, "move_down": 0.3, "move_left": 0.35, "move_right": 0.35,
          "fire": 0.8, "skill": 0.1, "toggle_plus": 0.02, "toggle_skill_plus": 0.02}
CHANCE_ARMA = 0.01      # weapon_1..weapon_10
RESORTEIO = 1 / 8       # chance, por quadro, de cada tecla ser sorteada de novo (chute)


# ---------------------------------------------------------------------------
# o vigia está ligado
# ---------------------------------------------------------------------------

@pytest.mark.deterministico
@pytest.mark.parametrize("trapaca", [time.time, time.perf_counter, random.random,
                                     np.random.rand], ids=lambda f: f.__name__)
def test_vigia_pega_sistema_que_le_relogio_ou_sorteio(monkeypatch, trapaca):
    """Um sistema do jogo trapaceando dentro do `World.step` derruba o teste marcado. A função
    é procurada pelo nome no módulo na hora (o vigia troca o atributo do módulo)."""
    modulo = {"time": time, "perf_counter": time, "random": random, "rand": np.random}
    nome = trapaca.__name__
    origem = modulo[nome]
    original = PlayerControlSystem.update

    def update_trapaceiro(self, world, dt):
        getattr(origem, nome)()
        return original(self, world, dt)

    monkeypatch.setattr(PlayerControlSystem, "update", update_trapaceiro)
    world, inp = build_headless()
    inp.poll()
    with pytest.raises(NondeterminismError):
        world.step(1 / 60)


def test_sem_a_marca_o_relogio_passa(monkeypatch):
    """O vigia só liga nos testes marcados (fora deles o jogo continua livre)."""
    original = PlayerControlSystem.update

    def update_com_relogio(self, world, dt):
        time.perf_counter()
        return original(self, world, dt)

    monkeypatch.setattr(PlayerControlSystem, "update", update_com_relogio)
    world, inp = build_headless()
    inp.poll()
    world.step(1 / 60)


# ---------------------------------------------------------------------------
# conferência estática: o que o vigia não vê
# ---------------------------------------------------------------------------

PROIBIDOS = {"time", "random", "datetime", "secrets", "uuid"}
PERMITIDOS = {"replays.py": {"datetime"}}      # nome do arquivo da run, fora do World.step


def _problemas(arquivo: Path) -> list:
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    livres = PERMITIDOS.get(arquivo.name, set())
    achados = []
    for no in ast.walk(arvore):
        modulos = []
        if isinstance(no, ast.Import):
            modulos = [a.name for a in no.names]
        elif isinstance(no, ast.ImportFrom) and no.module:
            modulos = [no.module]
        for m in modulos:
            raiz = m.split(".")[0]
            if (raiz in PROIBIDOS and raiz not in livres) or m == "numpy.random":
                achados.append(f"{arquivo.name}:{no.lineno} importa {m}")
        if isinstance(no, ast.Attribute) and no.attr == "random" and \
                isinstance(no.value, ast.Name) and no.value.id in ("np", "numpy"):
            achados.append(f"{arquivo.name}:{no.lineno} usa {no.value.id}.random")
        if isinstance(no, ast.Call) and isinstance(no.func, ast.Name) and no.func.id == "hash":
            achados.append(f"{arquivo.name}:{no.lineno} chama hash() (muda a cada processo)")
    return achados


def test_jogo_nao_importa_relogio_nem_sorteio():
    arquivos = sorted(PACOTE.glob("*.py"))
    assert any(a.name == "game_systems.py" for a in arquivos)
    achados = [p for a in arquivos for p in _problemas(a)]
    assert not achados, "\n".join(achados)


def test_conferencia_estatica_pega_os_jeitos_de_escapar(tmp_path):
    fonte = tmp_path / "game_systems.py"
    fonte.write_text("from time import perf_counter\nimport numpy as np\n"
                     "x = np.random.rand()\ny = hash('a')\nimport random as r\n",
                     encoding="utf-8")
    assert len(_problemas(fonte)) == 4


# ---------------------------------------------------------------------------
# runs sorteadas: grava e reproduz
# ---------------------------------------------------------------------------

def _config(rng: random.Random) -> dict:
    muts = {m[0] for m in scenes.MUTATORS if rng.random() < 0.15}
    return {"mode": rng.choice(scenes.MODES)[0], "diff": rng.choice(scenes.DIFFS)[0],
            "boss": rng.choice(scenes.BOSSES)[0], "skill": rng.choice(scenes.SKILLS)[0],
            "weapon": rng.choice(scenes.WEAPONS)[0], "muts": muts,
            "skill_plus": rng.random() < 0.3, "weapon_plus": rng.random() < 0.3}


def _sortear_teclas(rng: random.Random, inp, primeira: bool) -> None:
    for acao in REPLAY_ACTIONS:
        if primeira or rng.random() < RESORTEIO:
            inp.set_action_held(acao, rng.random() < CHANCE.get(acao, CHANCE_ARMA))


def _foto(world) -> tuple:
    """O que se compara quadro a quadro (barato; o hash completo é a cada 60 quadros)."""
    bp = world.get_pool("boss")
    hp = float(np.sum(bp.active_view()["hp"][: bp.count])) if bp.count else -1.0
    tp = world.get_pool("transform")
    pl = world.get_pool("player")
    pos = (-1.0, -1.0)
    if pl.count:
        row = tp.dense_row_of(int(pl.active_entity_indices()[0]))
        pos = (float(tp.active_view()["position_x"][row]),
               float(tp.active_view()["position_y"][row]))
    return hp, world.get_pool("enemy_bullet").count, pos


@pytest.mark.deterministico
@pytest.mark.parametrize("semente", range(N_SEQUENCIAS))
def test_run_sorteada_reproduz_igual(data, semente):
    rng = random.Random(semente)
    app, inp = make_app(data, save=dict(SAVE_TUDO))
    cfg = _config(rng)
    app.sel.update(cfg)
    app.start_game()
    assert app.state == PLAYING

    original = []
    for f in range(int(DURACAO_S * 60)):
        _sortear_teclas(rng, inp, f == 0)
        inp.poll()
        app.tick(1 / 60)
        original.append(_foto(app.world))
        if app.state != PLAYING:            # morreu ou venceu: a run já foi fechada
            break
    if app.state == PLAYING:
        app._finish_run("abandon")
    assert len(app.replay) == len(original)

    assert app._start_replay()
    reproduzido = []
    guarda = len(original) + 10
    while app.state == REPLAYING and guarda > 0:
        app.tick(1 / 60)
        guarda -= 1
        if app.state == REPLAYING:
            reproduzido.append(_foto(app.world))
    ri = app._replay_input
    assert ri.desync_frame is None, \
        f"semente {semente} ({cfg}) dessincronizou no quadro {ri.desync_frame}"
    assert reproduzido == original, f"semente {semente} ({cfg})"
