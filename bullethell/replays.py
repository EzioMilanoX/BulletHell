"""
Replays em arquivo: guardar, listar e conferir.

O formato é o da engine (`ouroboros.bootstrap.replay.Replay`: JSON com os arrays em base64,
escrita atômica pelo `SaveFile`, versão do jogo junto). Aqui fica só o que é do jogo:

* o `meta` de cada replay -- a configuração da partida (chefe, arma, habilidade, mutadores,
  modo, dificuldade), o hash do conteúdo (`data/*.json`) e, no fim, o resultado;
* onde os arquivos moram (`replays/` ao lado do save): `ultimas/` (as últimas 50 runs) e
  `melhores/` (a vitória mais rápida de cada modo + chefe + dificuldade);
* a conferência headless (`python main_ecs.py --verify-replay arquivo`): reproduz sem janela nem
  limite de FPS, pela MESMA `ReplayScene` do jogo, e diz o quadro exato em que o estado divergiu.

Replay de outra versão do jogo ou de outro conteúdo abre como "histórico, não confere": as regras
mudaram, então divergir é esperado e não é bug.

Nada aqui roda dentro do `World.step`: guardar acontece no fim da run (`GameApp._finish_run`),
listar e conferir fora da partida.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from ouroboros.bootstrap.replay import Replay, ReplayError

from bullethell import __version__
from bullethell.loaders import DATA_DIR

KEEP_LAST = 50          # quantas runs ficam em `ultimas/`
MIN_FRAMES = 60         # run de menos de 1 s não vale guardar
LAST_DIR = "ultimas"
BEST_DIR = "melhores"


def content_hash(data_dir: Path = DATA_DIR) -> str:
    """CRC32 dos `data/*.json` (nome + bytes, fim de linha normalizado: o checkout do git no
    Windows troca LF por CRLF e o hash tem de ser o mesmo nos dois sistemas)."""
    h = 0
    for p in sorted(Path(data_dir).glob("*.json")):
        h = zlib.crc32(p.name.encode("utf-8"), h)
        h = zlib.crc32(p.read_bytes().replace(b"\r\n", b"\n"), h)
    return f"{h:08x}"


def run_meta(cfg: dict, content: str) -> dict:
    """O `meta` gravado no começo da run: o bastante para remontar o World."""
    return {"boss": cfg["boss"], "weapon": cfg["weapon"], "skill": cfg["skill"],
            "muts": sorted(cfg["muts"]), "mode": cfg["mode"], "diff": cfg["diff"],
            "content": content}


def cfg_from_meta(meta: dict) -> Optional[dict]:
    """A configuração de `build_world` a partir do `meta` (None se faltar algo)."""
    try:
        return {"boss": str(meta["boss"]), "weapon": str(meta["weapon"]),
                "skill": str(meta["skill"]), "muts": frozenset(str(m) for m in meta.get("muts", ())),
                "mode": str(meta["mode"]), "diff": str(meta["diff"])}
    except (KeyError, TypeError):
        return None


def is_historical(replay: Replay, content: str) -> bool:
    """Gravado em outra versão do jogo ou com outros dados: reproduzir não confere."""
    return replay.game_version != __version__ or replay.meta.get("content") != content


# --------------------------------------------------------------------- guardar


def _stem(meta: dict) -> str:
    return f"{meta.get('mode', '?')}_{meta.get('boss', '?')}_{meta.get('diff', '?')}"


def _beats(replay: Replay, best_path: Path, content: str) -> bool:
    """O replay novo merece o lugar do melhor guardado? Vitória mais curta ganha; um melhor de
    outra versão (histórico) ou ilegível sempre cede o lugar."""
    if not best_path.exists():
        return True
    try:
        old = Replay.load(best_path)
    except ReplayError:
        return True
    if is_historical(old, content):
        return True
    return replay.duration < old.duration


def save_run(replay: Replay, base: Path, content: str,
             when: Optional[datetime] = None) -> List[Path]:
    """Guarda a run em `base/ultimas/` (gira para ficar com as últimas `KEEP_LAST`) e, se for
    uma vitória sem modo de desenvolvedor mais rápida que a guardada, em `base/melhores/`.
    Devolve os caminhos gravados. Falha de disco não derruba o jogo: devolve o que deu."""
    if replay.frame_count < MIN_FRAMES:
        return []
    meta = replay.meta
    written: List[Path] = []
    try:
        last = Path(base) / LAST_DIR
        last.mkdir(parents=True, exist_ok=True)
        stamp = (when or datetime.now()).strftime("%Y%m%d-%H%M%S")
        path = last / f"{stamp}_{_stem(meta)}.json"
        k = 1
        while path.exists():
            path = last / f"{stamp}-{k}_{_stem(meta)}.json"
            k += 1
        if replay.save(path):
            written.append(path)
        for old in sorted(last.glob("*.json"))[:-KEEP_LAST]:
            old.unlink(missing_ok=True)
        if meta.get("outcome") == "win" and not meta.get("dev"):
            best_dir = Path(base) / BEST_DIR
            best_dir.mkdir(parents=True, exist_ok=True)
            best = best_dir / f"{_stem(meta)}.json"
            if _beats(replay, best, content) and replay.save(best):
                written.append(best)
    except OSError:
        pass
    return written


# --------------------------------------------------------------------- listar


@dataclass(frozen=True)
class ReplayEntry:
    path: Path
    replay: Replay
    best: bool          # True = de `melhores/`; False = de `ultimas/`


def list_replays(base: Path) -> List[ReplayEntry]:
    """Os melhores (por nome) e depois as últimas runs (a mais nova primeiro). Arquivo ilegível
    fica de fora em silêncio."""
    out: List[ReplayEntry] = []
    for sub, best, newest_first in ((BEST_DIR, True, False), (LAST_DIR, False, True)):
        folder = Path(base) / sub
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.json"), reverse=newest_first):
            try:
                out.append(ReplayEntry(p, Replay.load(p), best))
            except ReplayError:
                continue
    return out


# --------------------------------------------------------------------- conferir


@dataclass(frozen=True)
class VerifyResult:
    frames: int                     # quadros reproduzidos
    total: int                      # quadros gravados
    desync_frame: Optional[int]     # primeiro quadro com hash diferente (None = conferiu)
    historical: bool                # outra versão/conteúdo: divergir é esperado

    @property
    def ok(self) -> bool:
        return self.desync_frame is None and self.frames == self.total


def verify(replay: Replay, data=None) -> VerifyResult:
    """Reproduz o replay headless (NullRenderer, sem áudio, sem limite de FPS) pela mesma
    `ReplayScene` do jogo e confere os hashes gravados. Levanta `ReplayError` se o `meta` não
    der para remontar a partida."""
    from ouroboros.bootstrap.game_loop import GameLoop
    from ouroboros.core.memory.memory_manager import MemoryManager
    from ouroboros.core.world import World
    from ouroboros.interfaces.null.null_input_provider import NullInputProvider
    from ouroboros.interfaces.null.null_renderer import NullRenderer

    from bullethell.loaders import load_all
    from bullethell.scenes import REPLAYING, GameApp, MainMenuScene
    from bullethell.schemas import SCREEN_H, SCREEN_W

    renderer = NullRenderer()
    renderer.initialize(SCREEN_W, SCREEN_H, "verify-replay")
    inp = NullInputProvider()
    app = GameApp(renderer, inp, None, data if data is not None else load_all(), save_data={})
    app.game_loop = GameLoop(World(MemoryManager(entity_capacity=1)), renderer, inp, None)
    app.game_loop.reset_scenes(MainMenuScene(app))
    if not app._start_replay(replay):
        raise ReplayError("o meta do replay não remonta a partida (chefe/arma/modo desconhecidos)")
    guard = replay.frame_count + 10
    while app.state == REPLAYING and guard > 0:
        app.tick(1 / 60)            # dt ignorado: a ReplayScene usa o gravado
        guard -= 1
    ri = app._replay_input
    frames = min(ri.frame, replay.frame_count)
    return VerifyResult(frames, replay.frame_count, ri.desync_frame, app._replay_historical)


def verify_file(path) -> int:
    """`--verify-replay`: 0 = conferiu até o fim; 1 = dessincronizou (o quadro sai no texto);
    2 = arquivo ilegível ou partida que não remonta."""
    try:
        replay = Replay.load(path)
        res = verify(replay)
    except ReplayError as erro:
        print(f"replay inválido: {erro}")
        return 2
    m = replay.meta
    print(f"{Path(path).name}: {m.get('mode')} / {m.get('boss')} / {m.get('diff')} / "
          f"{m.get('weapon')} -- v{replay.game_version or '?'}, {replay.frame_count} quadros "
          f"({replay.duration:.1f} s)")
    if res.historical:
        print("aviso: gravado em outra versão do jogo ou com outros dados -- divergir é esperado")
    if res.ok:
        print(f"ok: {res.frames} quadros reproduzidos, {len(replay.hash_frames)} hashes conferem")
        return 0
    if res.desync_frame is not None:
        print(f"DESSINCRONIZOU no quadro {res.desync_frame} "
              f"({res.desync_frame / 60:.2f} s de jogo)")
    else:
        print(f"parou no quadro {res.frames} de {res.total}")
    return 1
