# CLAUDE.md — BulletHell

Guia para o Claude Code neste projeto. Idioma: PT-BR.

## O que é
Bullet hell sobre a **OuroborosEngine** (repo irmão `../OuroborosEngine`): balas são
entidades ECS em pools SoA de NumPy, milhares a 60 FPS. Foi a prova de carga da engine
(blueprint SYS-10). Desde a v2.0.0 só existe o port ECS; o jogo legado (`main.py`/
`entities.py`) está na tag `legacy-final` — as referências `main.py:NNN` nos comentários
apontam para ela, não para um arquivo atual.

## Rodar / testar
```bash
pip install -r requirements.txt
python main_ecs.py                 # ponto de entrada (ou run.bat); --play --boss X pula o menu
pytest                             # headless, ~70 s
ruff check .                       # só pyflakes ("F"), ver ruff.toml
```
A engine entra no `sys.path` sozinha (`bullethell/__init__.py`) a partir do repo irmão. O CI,
o release e o build do `.exe` instalam a engine do GitHub pela tag de `requirements-engine.txt`
(o mesmo jeito dos outros jogos): se o jogo passar a usar algo novo da engine, ele só vai para
o CI depois do release da engine, trocando a tag ali.

## Mapa
- `main_ecs.py` — argumentos, save (`save_ecs.json` ao lado do exe, atômico pelo `SaveFile`),
  boot (GameLoop + SceneStack).
- `bullethell/composition.py` — monta o World (pools, arquétipos, sistemas).
- `bullethell/game_systems.py` — os `ISystem` do jogo, vetorizados.
- `bullethell/scenes.py` — menus, gameplay, fim de run, **replay** (`REPLAY_ACTIONS`,
  `REPLAY_HASH_POOLS`), lista de replays, galeria de padrões (`pattern_world`/`isolate_pattern`,
  também usados por `tests/test_corredor.py`), dev mode.
- `bullethell/replays.py` — replays em arquivo (`replays/ultimas`, `replays/melhores`), meta,
  hash do conteúdo e `--verify-replay`; `bullethell/video.py` — `--render-video` (FFmpeg).
- `bullethell/data/*.json` — bosses, padrões, armas, skills, ondas, sfx, input.
- `docs.html` — documentação de mecânicas (abrir no navegador).

## Replay
Gravação e reprodução são da engine (`ouroboros.bootstrap.replay`). O jogo grava os bits de
`REPLAY_ACTIONS` + dt por quadro (`GameApp.replay`, um `ReplayRecorder`) e confere o hash
de `REPLAY_HASH_POOLS` a cada 60 quadros. Regras para não quebrar replays:
- **Nada de RNG global nem relógio real nos sistemas**: toda "aleatoriedade" é hash
  determinístico por contador (é por isso que a semente gravada é 0).
- `REPLAY_ACTIONS`: só acrescentar no fim (a ordem é o formato).
- Ação nova lida no gameplay precisa entrar em `REPLAY_ACTIONS`, senão o replay não a vê.
- Estado mudado fora do input (godmode, cheats) dessincroniza — e o replay avisa.
- `tests/replays/*.json` são runs reais conferidas até o fim por `test_replays_reais.py`:
  quebrou = o comportamento mudou (bug, ou regravar com o motivo no commit).
- `test_determinismo.py` vigia a regra do RNG/relógio: a marca `deterministico` (plugin da
  engine, ligado no `tests/conftest.py`) faz relógio ou sorteio global dentro do `World.step`
  derrubar o teste, e uma conferência estática barra `import time/random/datetime` e `hash()`
  em `bullethell/` (só `replays.py` usa `datetime`, para nomear o arquivo fora da partida).
- `test_corredor.py`: cada padrão da galeria tem de deixar saída para um jogador perfeito; um
  padrão que passar a fechar a arena é achado para o Enzo decidir (lista `FECHAM_A_ARENA`),
  não algo a calibrar no teste.

## Regras de trabalho
- Mudança de comportamento compartilhado (render, input, áudio, replay, save) começa na
  engine; depois rode `../OuroborosEngine/tools/testar_jogos.ps1`.
- Versão em `bullethell/__init__.py`; o CHANGELOG tem seção `## vX.Y.Z` por release
  (`release.yml` confere) e "Ainda sem versão" para o que entrou depois.
- Só commitar/push quando o Enzo pedir.
