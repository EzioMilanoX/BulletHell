"""Existe corredor? Cada padrão de `gallery_catalog`, sozinho (o mesmo mundo da galeria de
padrões: `pattern_world`), por `DURACAO_S` segundos headless. A cada quadro as balas viram uma
grade de células de `CELULA` px: livre é onde a hitbox do jogador + `FOLGA` px não encosta em
nenhuma bala que machuca. Por cima disso anda o conjunto de posições alcançáveis por um jogador
perfeito -- conhece o padrão, começa onde quiser, anda a `PLAYER_SPEED` e segura cada direção
(8 + parado) por `BLOCO` quadros, o que proíbe a fuga que pede reverter a direção em 2 quadros.
Se esse conjunto esvazia, nem o jogador perfeito sobrevive: o padrão fecha a arena.

As regras de contato do `PlayerHitSystem` valem: bala "só andando" (Yin) não atrapalha quem
está parado, bala "só parado" (Yang) não atrapalha quem anda, a fantasma nunca, e o phaser só na
metade sólida. O teste é otimista com o jogador (só falha quando não há saída nenhuma):
* lasers, névoa, lacaios e o corpo do chefe ficam de fora (não são balas);
* sem dash/foco: a velocidade é a base.

Todos os números daqui são chute (vieram do plano, não de jogo): 15 s, grade de 4 px, folga de
2 px, direção segura por 3 quadros. Sem scipy (não é dependência): tudo em numpy.
"""
import math

import numpy as np
import pytest

from ouroboros.interfaces.null.null_input_provider import NullInputProvider

from bullethell.game_systems import PLAYER_HIT_R, PLAYER_SPEED
from bullethell.loaders import load_all
from bullethell.scenes import gallery_catalog, isolate_pattern, pattern_world
from bullethell.schemas import (CONTACT_ALWAYS, CONTACT_IF_MOVING, CONTACT_IF_STILL, SCREEN_H,
                               SCREEN_W)

DURACAO_S = 15       # chute
CELULA = 4.0         # px por célula da grade (chute)
FOLGA = 2.0          # px além da hitbox (chute)
BLOCO = 3            # quadros com a mesma direção (chute): reverter em 2 não vale
DIFICULDADE = "normal"
BORDA = 9.0          # o jogador fica a 9 px das bordas (o clamp do jogador em game_systems)
DT = 1 / 60

# centros das células = posições possíveis do jogador
XS = np.arange(BORDA, SCREEN_W - BORDA + 1e-6, CELULA)
YS = np.arange(BORDA, SCREEN_H - BORDA + 1e-6, CELULA)
W, H = len(XS), len(YS)

# padrões que hoje fecham a arena (achado, não calibrado aqui): xfail estrito, para o teste
# avisar quando um deles deixar de fechar. Vazio = nenhum fecha.
FECHAM_A_ARENA: dict = {}


def _deslocar(m: np.ndarray, dx: int, dy: int) -> np.ndarray:
    """`m` deslocada (dx, dy) células; o que sai da grade some, o que entra é falso."""
    out = np.zeros_like(m)
    h, w = m.shape
    y0, y1 = max(0, dy), min(h, h + dy)
    x0, x1 = max(0, dx), min(w, w + dx)
    if y0 < y1 and x0 < x1:
        out[y0:y1, x0:x1] = m[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    return out


_DISCOS: dict = {}


def _disco(r: float) -> tuple:
    """Deslocamentos de célula (oy, ox) que podem cair a menos de `r` de um ponto da célula 0."""
    k = int(math.ceil(r / CELULA)) + 1
    if k not in _DISCOS:
        oy, ox = np.mgrid[-k:k + 1, -k:k + 1]
        _DISCOS[k] = (oy.ravel(), ox.ravel())
    return _DISCOS[k]


def mascara_livre(bx, by, br) -> np.ndarray:
    """Grade H×W: True onde o centro do jogador não encosta (hitbox + folga) em nenhuma bala.
    `bx`, `by`, `br`: posição e raio das balas que machucam."""
    ocupado = np.zeros((H, W), dtype=bool)
    if len(bx) == 0:
        return ~ocupado
    bx = np.asarray(bx, dtype=np.float64)
    by = np.asarray(by, dtype=np.float64)
    alcance = np.asarray(br, dtype=np.float64) + PLAYER_HIT_R + FOLGA
    oy, ox = _disco(float(alcance.max()))
    cx = np.floor((bx - BORDA) / CELULA).astype(np.int64)[:, None] + ox[None, :]
    cy = np.floor((by - BORDA) / CELULA).astype(np.int64)[:, None] + oy[None, :]
    dentro = (cx >= 0) & (cx < W) & (cy >= 0) & (cy < H)
    px = BORDA + cx * CELULA
    py = BORDA + cy * CELULA
    perto = ((px - bx[:, None]) ** 2 + (py - by[:, None]) ** 2) <= (alcance ** 2)[:, None]
    m = dentro & perto
    ocupado[cy[m], cx[m]] = True
    return ~ocupado


def balas_que_machucam(world, andando: bool) -> tuple:
    """(x, y, raio) das balas que acertam quem está andando (ou parado) agora."""
    eb = world.get_pool("enemy_bullet")
    n = eb.count
    if not n:
        vazio = np.zeros(0)
        return vazio, vazio, vazio
    ev = eb.active_view()
    contato = ev["contact"][:n]
    machuca = (contato == CONTACT_ALWAYS) | \
        (contato == (CONTACT_IF_MOVING if andando else CONTACT_IF_STILL))
    periodo = ev["phase_p"][:n]
    phaser = periodo > 0.0
    if phaser.any():
        solido = np.mod(ev["phase_t"][:n], np.where(phaser, periodo, 1.0)) < periodo * 0.5
        machuca &= ~phaser | solido
    tp = world.get_pool("transform")
    tv = tp.active_view()
    rows = tp.dense_rows_of(eb.active_entity_indices()[:n][machuca])
    return tv["position_x"][rows], tv["position_y"][rows], ev["radius"][:n][machuca]


def mascaras(world) -> tuple:
    """(livre para quem anda, livre para quem está parado) neste quadro."""
    andando = mascara_livre(*balas_que_machucam(world, True))
    eb = world.get_pool("enemy_bullet")
    contato = eb.active_view()["contact"][: eb.count]
    if not np.isin(contato, (CONTACT_IF_MOVING, CONTACT_IF_STILL)).any():
        return andando, andando
    return andando, mascara_livre(*balas_que_machucam(world, False))


_PASSO = PLAYER_SPEED * DT / CELULA     # células por quadro
DIRECOES = [(0, 0)] + [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx, dy) != (0, 0)]


def _desloc(d: tuple, k: int) -> tuple:
    s = 0.7071 if d[0] and d[1] else 1.0         # diagonal normalizada (PlayerControlSystem)
    return int(round(d[0] * _PASSO * s * k)), int(round(d[1] * _PASSO * s * k))


class Corredor:
    """Onde um jogador perfeito pode estar, quadro a quadro. `passo(livre)` a cada quadro
    (`livre_parado`, se as balas do quadro tratam diferente quem está parado); `fechou` vira o
    quadro em que nenhuma posição sobrou."""

    def __init__(self) -> None:
        self.alcancavel = np.ones((H, W), dtype=bool)
        self._bloco: list = []
        self.quadro = 0
        self.fechou = None

    def passo(self, livre: np.ndarray, livre_parado=None) -> None:
        self.quadro += 1
        if self.fechou is not None:
            return
        self._bloco.append((livre, livre if livre_parado is None else livre_parado))
        if len(self._bloco) < BLOCO:
            return
        novo = np.zeros_like(self.alcancavel)
        for d in DIRECOES:
            m = self.alcancavel.copy()
            parado = d == (0, 0)
            for k, (livre_k, parado_k) in enumerate(self._bloco, start=1):
                ox, oy = _desloc(d, k)
                # partiu de p, está livre em p + k·v·d
                m &= _deslocar(parado_k if parado else livre_k, -ox, -oy)
            ox, oy = _desloc(d, BLOCO)
            novo |= _deslocar(m, ox, oy)
        self._bloco = []
        self.alcancavel = novo
        if not novo.any():
            self.fechou = self.quadro


# ---------------------------------------------------------------------------
# o método, em arenas de mentira
# ---------------------------------------------------------------------------

def _rodar(quadros_de_balas) -> Corredor:
    c = Corredor()
    for bx, by, br in quadros_de_balas:
        c.passo(mascara_livre(bx, by, br))
    return c


def _parede(y: float, buraco_x=None, largura: float = 60.0) -> tuple:
    """Uma fileira de balas de 4 px de raio na altura `y`, de borda a borda, com um buraco
    de `largura` px centrado em `buraco_x` (None = sem buraco)."""
    xs = np.arange(0.0, SCREEN_W + 1, 8.0)
    if buraco_x is not None:
        xs = xs[np.abs(xs - buraco_x) > largura / 2]
    return xs, np.full(len(xs), y), np.full(len(xs), 4.0)


def _juntar(*grupos) -> tuple:
    return tuple(np.concatenate([g[i] for g in grupos]) for i in range(3))


def test_arena_vazia_sempre_tem_saida():
    c = _rodar([(np.zeros(0), np.zeros(0), np.zeros(0))] * 30)
    assert c.fechou is None and c.alcancavel.all()


def test_mascara_respeita_hitbox_mais_folga():
    bx, by = np.array([SCREEN_W / 2]), np.array([SCREEN_H / 2])
    livre = mascara_livre(bx, by, np.array([5.0]))
    d = np.hypot(XS[None, :] - bx[0], YS[:, None] - by[0])
    assert not livre[d <= 5.0 + PLAYER_HIT_R + FOLGA - 1e-6].any()
    assert livre[d > 5.0 + PLAYER_HIT_R + FOLGA + 1e-6].all()


def test_paredes_descendo_por_toda_a_tela_fecham():
    """Duas paredes sem buraco descendo sem parar: nenhum lugar fica livre de uma delas."""
    quadros = []
    for f in range(120):
        y = (f * 8.0) % (SCREEN_H + 40)
        quadros.append(_juntar(_parede(y), _parede((y + SCREEN_H / 2) % (SCREEN_H + 40))))
    assert _rodar(quadros).fechou is not None


def _cortina(f: int, buraco_da_parede) -> tuple:
    """Paredes a cada 60 px descendo 6 px por quadro (cobrem a tela toda o tempo todo); a
    parede `j` tem o buraco em `buraco_da_parede(j)`."""
    grupos = []
    for j in range(-1, int(SCREEN_H / 60) + 2):
        y = j * 60.0 + (f * 6.0) % 60.0
        grupos.append(_parede(y, buraco_x=buraco_da_parede(j - (f * 6) // 60)))
    return _juntar(*grupos)


def test_paredes_com_buraco_no_mesmo_lugar_tem_corredor():
    c = _rodar([_cortina(f, lambda j: 300.0) for f in range(240)])
    assert c.fechou is None


def test_buraco_que_pede_mais_velocidade_que_a_nave_fecha():
    """O buraco de cada parede fica do lado oposto ao da anterior: só daria para passar
    andando mais rápido que `PLAYER_SPEED`."""
    c = _rodar([_cortina(f, lambda j: 100.0 if j % 2 else SCREEN_W - 100.0)
                for f in range(240)])
    assert c.fechou is not None


def test_fuga_que_pede_reverter_em_dois_quadros_nao_vale():
    """Só uma célula livre por quadro, alternando entre duas vizinhas: só sobrevive quem
    ziguezagueia (reverte a cada quadro). Se a célula livre anda sempre para o mesmo lado, na
    velocidade da nave, dá para seguir."""
    def rodar(coluna_do_quadro):
        c = Corredor()
        for f in range(30):
            livre = np.zeros((H, W), dtype=bool)
            livre[H // 2, coluna_do_quadro(f)] = True
            c.passo(livre)
        return c

    assert rodar(lambda f: W // 2 + f % 2).fechou is not None
    assert rodar(lambda f: W // 4 + f).fechou is None


def test_bala_so_andando_obriga_a_parar_e_so_parado_a_andar():
    """Tudo coberto de bala "só andando": parado passa. Tudo coberto de "só parado": andando
    passa. As duas juntas: não passa."""
    cheio = np.zeros((H, W), dtype=bool)
    vazio = np.ones((H, W), dtype=bool)
    for livre, parado, fecha in ((cheio, vazio, False), (vazio, cheio, False),
                                 (cheio, cheio, True)):
        c = Corredor()
        for _ in range(12):
            c.passo(livre, parado)
        assert (c.fechou is not None) == fecha


# ---------------------------------------------------------------------------
# os padrões do jogo
# ---------------------------------------------------------------------------

_DATA = load_all()
CATALOGO = gallery_catalog(_DATA)


def _caso(entry):
    marcas = []
    if entry[1] in FECHAM_A_ARENA:
        marcas.append(pytest.mark.xfail(reason=FECHAM_A_ARENA[entry[1]], strict=True))
    return pytest.param(entry, id=entry[1], marks=marcas)


def test_catalogo_cobre_os_padroes_dos_chefes():
    assert len(CATALOGO) > 30
    assert set(FECHAM_A_ARENA) <= {e[1] for e in CATALOGO}


@pytest.mark.parametrize("entry", [_caso(e) for e in CATALOGO])
def test_padrao_deixa_corredor(entry):
    inp = NullInputProvider()
    world = pattern_world(_DATA, inp, entry, DIFICULDADE)
    corredor = Corredor()
    for _ in range(DURACAO_S * 60):
        isolate_pattern(world, entry[0])
        inp.poll()
        world.step(DT)
        corredor.passo(*mascaras(world))
        if corredor.fechou is not None:
            break
    assert corredor.fechou is None, (
        f"{entry[1]} ({entry[2]}, fase {entry[3]}) fecha a arena no quadro {corredor.fechou} "
        f"({corredor.fechou / 60:.2f} s): nem um jogador perfeito passa")
