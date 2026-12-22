"""
Vídeo a partir de um replay: `python main_ecs.py --render-video replay.json saida.mp4`.

Reproduz o replay pela mesma `ReplayScene` do jogo, num PygameRenderer sem janela (driver SDL
"dummy"), e manda cada quadro cru para o FFmpeg por pipe. O tempo é o do replay (60 quadros por
segundo de jogo), não o do relógio: o vídeo sai a 60 FPS cravados mesmo com milhares de balas,
só demora mais para renderizar.

Recorte e título (para o trailer): `--inicio`/`--fim` em segundos de jogo e `--titulo "texto"`,
que aparece só nos últimos `TITLE_SECONDS` do trecho. O FFmpeg precisa estar no PATH (ou em
`--ffmpeg caminho`); nada disso entra no .exe do jogo.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

FPS = 60
TITLE_SECONDS = 4.0


def render_video(replay_path, out_path, *, start: float = 0.0, end: Optional[float] = None,
                 title: str = "", ffmpeg: str = "ffmpeg") -> int:
    """Renderiza o replay em `out_path`. Devolve 0 (ok), 1 (o FFmpeg falhou) ou 2 (replay
    inválido, FFmpeg ausente)."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame
    from ouroboros.adapters.pygame_backend.pygame_renderer import PygameRenderer
    from ouroboros.bootstrap.game_loop import GameLoop
    from ouroboros.bootstrap.replay import Replay, ReplayError
    from ouroboros.core.memory.memory_manager import MemoryManager
    from ouroboros.core.world import World
    from ouroboros.interfaces.null.null_input_provider import NullInputProvider

    from bullethell.loaders import load_all
    from bullethell.scenes import REPLAYING, GameApp, MainMenuScene
    from bullethell.schemas import SCREEN_H, SCREEN_W

    exe = shutil.which(ffmpeg) or (ffmpeg if Path(ffmpeg).is_file() else None)
    if exe is None:
        print(f"FFmpeg não encontrado ({ffmpeg}); instale ou passe --ffmpeg caminho")
        return 2
    try:
        replay = Replay.load(replay_path)
    except ReplayError as erro:
        print(f"replay inválido: {erro}")
        return 2

    renderer = PygameRenderer()
    renderer.initialize(SCREEN_W, SCREEN_H, "render-video")
    inp = NullInputProvider()
    app = GameApp(renderer, inp, None, load_all(), save_data={})
    app.game_loop = GameLoop(World(MemoryManager(entity_capacity=1)), renderer, inp, None)
    app.game_loop.reset_scenes(MainMenuScene(app))
    if not app._start_replay(replay):
        print("o meta do replay não remonta a partida")
        return 2

    first = max(0, int(round(start * FPS)))
    last = replay.frame_count if end is None else min(replay.frame_count, int(round(end * FPS)))
    title_from = last - int(TITLE_SECONDS * FPS)

    frame = 0

    def overlay(r) -> None:            # título só no fim do trecho
        if title and frame >= title_from:
            a = min(255, int((frame - title_from) * 255 / (0.5 * FPS)))
            r.draw_ui_rect(0, SCREEN_H / 2 - 60, SCREEN_W, 120, (8, 8, 14, min(200, a)))
            r.draw_text(SCREEN_W / 2, SCREEN_H / 2, title, 56, (245, 197, 24, a), anchor="center")

    app.game_loop.set_on_draw_ui(overlay)
    cmd = [exe, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{SCREEN_W}x{SCREEN_H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        while app.state == REPLAYING and frame < last:
            app.tick(1 / FPS)              # dt ignorado: a ReplayScene usa o gravado
            frame += 1
            if frame > first:
                proc.stdin.write(pygame.image.tobytes(pygame.display.get_surface(), "RGB"))
    except BrokenPipeError:
        pass
    finally:
        proc.stdin.close()
        code = proc.wait()
        renderer.shutdown()
    written = max(0, frame - first)
    if code != 0:
        print(f"o FFmpeg saiu com {code}")
        return 1
    print(f"{out_path}: {written} quadros ({written / FPS:.1f} s) a {FPS} FPS")
    return 0
