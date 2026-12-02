# Guia de cross hotbar — FFXIV

Guia visual de barras para controle (Xbox) em **White Mage, Scholar, Summoner, Paladin e Dancer**, pensado para quem usa o [WrathCombo](https://github.com/PunishXIV/WrathCombo) nos modos *Simple*, mas com barras que continuam jogáveis com o plugin desligado.

**Site:** https://mpabegg.github.io/ffxiv-xhb-guia/

## O que tem

- **Barras desenhadas como no controle:** barra principal (segurar LT/RT), toque duplo (LT×2/RT×2) e Hold compartilhado (LT→RT/RT→LT).
- **Barra do plugin (Set 5):** com o WrathCombo ligado (modo simples ou modo combo), a barra principal troca para o Set 5. Nos healers e no SMN ele é a própria barra principal com o botão de cura do plugin no A.
- **Modo combo (WHM, SCH, SMN):** o plugin faz só os GCDs repetitivos e escolhe a cura; burst e cooldowns ficam com você. Inclui o passo a passo para passar ao manual.
- **Menu de barras normais:** macros para trocar de job e ligar/desligar o modo plugin com o mouse.
- **Seletor de nível sincronizado (50–100):** botões ainda não aprendidos somem e as ações mostram a versão daquele nível.
- **Plugin ligado ou desligado:** o que apertar com o WrathCombo ou a rotação manual completa (abertura, prioridades de dano e de cura, burst, mitigação).
- **Níveis mais baixos:** rotação simplificada por faixa de nível.
- **Guia para iniciantes** nos healers.
- **Configuração:** ajustes no jogo e no WrathCombo.

## Aplicar as barras no jogo

No site, cada job tem a seção **Aplicar no jogo (macros)**: blocos de macro `/chotbar` prontos (no formato oficial `/chotbar set`, até 15 linhas cada) com botão **Copiar**, ajustados ao nível escolhido no topo. O Set 3 compartilhado fica na aba Configuração.

A pasta `macros/` tem os mesmos macros do nível 100 em texto (um arquivo por job, um para o Set 3 e `Menu.txt` com os macros do menu de barras normais). Gere de novo com `python3 make_macros.py`.

## Editar e gerar localmente

Só precisa de Python 3 (biblioteca padrão).

```sh
python3 normalize_guides.py   # corrige o botão de cada ação a partir do layout
python3 build.py              # gera guia-xhb.html (arquivo único, funciona offline)
```

- `data/layout.json`: barras, níveis e versões de cada ação.
- `data/guides/<JOB>.json`: textos de cada job.
- `data/setup.json`: aba Configuração.
- `template/`: HTML, CSS e JS da página.

A cada push na `main`, o GitHub Actions valida os guias, gera a página e publica no GitHub Pages.

## Créditos

- Lógica das rotações e prioridades: [WrathCombo](https://github.com/PunishXIV/WrathCombo).
- Dados e ícones das ações: [XIVBARS](https://github.com/bdejesus/xiv-bars).
- Níveis das ações: guia oficial de jobs do FFXIV.

Projeto de fã, sem vínculo com a Square Enix.
FINAL FANTASY XIV © SQUARE ENIX CO., LTD. All Rights Reserved.
