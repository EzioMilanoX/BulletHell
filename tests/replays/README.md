# Replays de referência

Runs reais, gravadas por quem joga, que `tests/test_replays_reais.py` reproduz headless e confere
hash a hash até o último quadro. Qualquer mudança de comportamento quebra o teste: ou é bug, ou é
intencional e o replay é regravado (com o motivo no commit). No CI roda em Linux e Windows.

## Como gravar

1. Jogue normalmente pelo jogo (`python main_ecs.py` ou o `.exe`), **sem o modo de
   desenvolvedor** (trapaça dessincroniza).
2. Cada run termina em `replays/ultimas/` ao lado do save (a mais nova tem o maior nome); as
   vitórias mais rápidas ficam em `replays/melhores/`.
3. Confira antes de copiar:

   ```bash
   python main_ecs.py --verify-replay replays/ultimas/<arquivo>.json
   ```

   Tem de sair com `ok` (código 0).
4. Copie para esta pasta com um nome que diga o que é, por exemplo
   `pecados_soberba_dificil_laser.json`.

Meta: 5 a 10 replays, um por grupo de chefe (clássicos, pecados, mandamentos), em mais de uma
dificuldade e arma, com troca de arma no meio de pelo menos um. Runs de 1 a 3 minutos bastam:
o teste reproduz todos a cada `pytest`.
