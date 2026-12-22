# Rascunho da página no itch.io (não publicado)

Rascunho local para a ideia "Página no itch.io pelo CI". Nada aqui foi publicado nem configurado:
falta escolher o nome (ideia "Um nome"), gravar os GIFs, criar a página e o segredo do butler.

## Texto da página

**BULLET HELL** *(nome provisório)*: um bullet hell gratuito para Windows, com milhares de balas
na tela a 60 FPS.

- 26 chefes: os clássicos, os 8 Pecados e o Decálogo (10 chefes dos Mandamentos e um final).
- 10 armas e 8 habilidades, com variantes **+** liberadas por maestria.
- 5 dificuldades (Fácil a Abissal), mutadores de run e 5 modos: Clássico, Boss Rush, SINS Rush,
  Wave Survival e Decálogo Rush.
- Replay de cada run, guardado ao lado do save; a vitória mais rápida de cada chefe fica
  separada.
- Por baixo: a OuroborosEngine, uma engine ECS em Python em que cada bala é uma entidade de
  verdade.

**Controles:** WASD move, ESPAÇO atira, SHIFT usa a habilidade, 1-0 trocam de arma.

**Como abrir no Windows:** o executável não tem assinatura digital, então o Windows SmartScreen
avisa "O Windows protegeu o computador". Clique em **Mais informações** e depois em **Executar
assim mesmo**. O jogo não instala nada; o save e os replays ficam na mesma pasta do `.exe`.

**Guia completo das mecânicas:** o `docs.html` que vem no zip (abra no navegador).

Mídia: 3 GIFs de chefes dos Mandamentos (dá para gerar com `--render-video` a partir de um
replay e converter com o FFmpeg) e uma captura do menu.

## Passo do CI (para colar no `release.yml` quando a página existir)

Depende de um segredo `BUTLER_API_KEY` no repositório (gerado na conta do itch.io; não criado
aqui), posto no `env:` do job (`BUTLER_API_KEY: ${{ secrets.BUTLER_API_KEY }}`): o `if` de um
passo não enxerga o `env` do próprio passo, e assim o passo é pulado enquanto o segredo não
existir. Vai depois do passo que gera o zip; `USUARIO/JOGO` é o endereço da página.

```yaml
      - name: Publica no itch.io (butler)
        if: ${{ env.BUTLER_API_KEY != '' }}
        shell: pwsh
        run: |
          Invoke-WebRequest https://broth.itch.zone/butler/windows-amd64/LATEST/archive/default -OutFile butler.zip
          Expand-Archive butler.zip -DestinationPath butler
          ./butler/butler.exe push dist/<zip-da-release>.zip USUARIO/JOGO:windows --userversion ${{ github.ref_name }}
```
