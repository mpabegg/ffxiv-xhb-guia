#!/usr/bin/env python3
"""Gera guia-xhb.html (arquivo único e offline) a partir de data/.

Uso:
    python3 build.py          # usa data/guides/{JOB}.json
    python3 build.py --mock   # também aplica data/guides/_*.json (testes)
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
ICONS = DATA / "icons"
GUIDES = DATA / "guides"
TEMPLATE = ROOT / "template"
OUTPUT = ROOT / "guia-xhb.html"

FACE = ("Y", "B", "A", "X")
DPAD = {"U": "↑", "R": "→", "D": "↓", "L": "←"}
DPAD_NAME = {"↑": "cima", "→": "direita", "↓": "baixo", "←": "esquerda"}
# posição no losango -> sufixo do slot
DPAD_LAYOUT = (("top", "U"), ("left", "L"), ("right", "R"), ("bottom", "D"))
FACE_LAYOUT = (("top", "Y"), ("left", "X"), ("right", "B"), ("bottom", "A"))

ROLES = {
    "healer": "Healer",
    "caster": "DPS mágico",
    "tank": "Tank",
    "ranged": "DPS à distância",
}
SETS = {
    "principal": ("Barra principal", "Segure LT ou RT · Set 1", ("LT", "RT")),
    "duplo": ("Toque duplo", "Toque duas vezes e segure · Set 2", ("LT×2", "RT×2")),
    "plugin": ("Barra do plugin", "Segure LT ou RT · Set 5", ("LT", "RT")),
}
SET_NUMBERS = {"principal": 1, "duplo": 2, "plugin": 5}  # Cross Hotbar Sets do jogo
# o que está nas mãos em cada modo, na ordem de preferência (o Hold vem por último)
MODE_SETS = {"on": ("plugin", "duplo"), "off": ("principal", "duplo")}
MODE_NAMES = {"on": "com o plugin", "off": "sem o plugin"}
SHARED_TRIGGERS = ("LT→RT", "RT→LT")

warnings: list[str] = []


def warn(message: str) -> None:
    if message not in warnings:
        warnings.append(message)


# ---------------------------------------------------------------- utilidades

def esc(value) -> str:
    return html.escape(text(value), quote=True)


def text(value) -> str:
    if value is None or isinstance(value, (dict, list)):
        return ""
    return str(value).strip()


def obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def arr(value) -> list:
    return value if isinstance(value, list) else []


def dicts(value) -> list[dict]:
    return [item for item in arr(value) if isinstance(item, dict)]


def paragraphs(value, cls: str = "") -> str:
    """Texto corrido; linhas em branco separam parágrafos."""
    attr = f' class="{cls}"' if cls else ""
    return "".join(f"<p{attr}>{esc(part)}</p>"
                   for part in re.split(r"\n\s*\n", text(value)) if part.strip())


def strings(value) -> list[str]:
    return [s for s in (text(item) for item in arr(value)) if s]


def norm(name: str) -> str:
    return " ".join(name.replace("’", "'").casefold().split())


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit(f"ERRO: arquivo não encontrado: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        sys.exit(f"ERRO: JSON inválido em {path}: {error}")


# ---------------------------------------------------------------- chips

_TRIGGER = r"(?:LT\s*(?:→|->)\s*RT|RT\s*(?:→|->)\s*LT|LT\s*[×xX]\s*2|RT\s*[×xX]\s*2|LT|RT)"
_BUTTON = re.compile(rf"^({_TRIGGER})(?:\s*\+\s*([XYBAxyba↑→↓←]))?$")


def parse_button(raw: str):
    """'LT×2+A' -> ('LT×2', 'A'); só gatilho -> ('LT', None); senão None."""
    match = _BUTTON.match(raw.strip())
    if not match:
        return None
    trigger = re.sub(r"\s+", "", match.group(1)).replace("->", "→")
    trigger = re.sub(r"[xX]2$", "×2", trigger)
    key = match.group(2)
    return trigger, key.upper() if key else None


def glyph(key: str) -> str:
    if key in FACE:
        return f'<span class="glyph face face-{key.lower()}">{key}</span>'
    return f'<span class="glyph dpad">{key}</span>'


def chip_one(trigger: str, key: str | None) -> str:
    hold = " hold" if "→" in trigger else ""
    double = " double" if "×" in trigger else ""
    side = "rt" if trigger.startswith("RT") else "lt"
    label = trigger.replace("×2", " duas vezes").replace("→", " e depois ")
    if key:
        label += " + " + (key if key in FACE else "D-pad " + DPAD_NAME[key])
    inner = f'<span class="trig {side}{hold}{double}">{trigger}</span>'
    if key:
        inner += glyph(key)
    return (f'<span class="chip" role="img" aria-label="{esc(label)}">'
            f"{inner}</span>")


def chip(raw) -> str:
    raw = text(raw)
    if not raw:
        return ""
    parsed = parse_button(raw)
    if parsed:
        return chip_one(*parsed)
    # vários botões: "LT→RT / RT→LT", "LT+X / RT+X"
    parts = [p for p in re.split(r"\s*(?:/|,|\bou\b)\s*", raw) if p]
    parsed_parts = [parse_button(p) for p in parts]
    if len(parts) > 1 and all(parsed_parts):
        joined = '<span class="chip-sep">/</span>'.join(
            chip_one(*p) for p in parsed_parts)
        return f'<span class="chip-group">{joined}</span>'
    return f'<span class="chip raw">{esc(raw)}</span>'


# ---------------------------------------------------------------- níveis

MAX_LEVEL = 100


def level_of(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def versions_of(action: dict) -> list[dict]:
    return sorted(dicts(action.get("versions")), key=lambda v: level_of(v.get("lvl")))


def at_level(action: dict, level: int) -> dict:
    """A ação como ela aparece com o nível sincronizado em `level`.

    Devolve uma cópia com name/icon da versão daquele nível e os campos
    locked, old, since (nível em que essa versão entra) e status.
    """
    final = text(action.get("name"))
    versions = versions_of(action)
    learned = level_of(action.get("lvl"))
    locked = learned > level
    reached = [v for v in versions if level_of(v.get("lvl")) <= level]
    if reached:
        version = reached[-1]
    elif versions:
        version = versions[0]
    else:
        version = {"name": final, "icon": action.get("icon"), "lvl": learned}
    name = text(version.get("name")) or final
    old = name != final
    final_level = next((level_of(v.get("lvl")) for v in versions
                        if text(v.get("name")) == final), learned)
    becomes = f"vira {final} no {final_level}" if old else ""
    status = ""
    if locked:
        status = f"Ainda não aprendido: Lv {learned}"
        if becomes:
            status += f" · {becomes}"
    elif old:
        status = f"Versão antiga · {becomes}"
    view = dict(action, name=name, icon=version.get("icon") or action.get("icon"),
                locked=locked, old=old, status=status,
                since=level_of(version.get("lvl")) or learned)
    if old:
        view["desc"] = ""  # a descrição do layout é a da versão final
    if locked:
        view["anchor"] = ""
    return view


def job_slots(job: dict, mode: str = "off") -> list[tuple[str, dict]]:
    """[(botão, ação)] das barras do modo: a barra principal dele e o toque duplo."""
    sets = obj(job.get("sets"))
    out = []
    for set_name in MODE_SETS[mode]:
        triggers = SETS[set_name][2]
        for slot, action in obj(sets.get(set_name)).items():
            if isinstance(action, dict) and "_" in slot:
                side, suffix = slot.split("_", 1)
                trigger = triggers[0] if side == "LT" else triggers[1]
                out.append((f"{trigger}+{DPAD.get(suffix, suffix)}", action))
    return out


def by_mode(on: str, off: str, tag: str = "span") -> str:
    """Conteúdo que muda com o toggle Plugin. Sem JavaScript os dois aparecem,
    cada um com um rótulo."""
    if on == off:
        return on
    return "".join(
        f'<{tag} class="only-{mode}"><small class="nojs">{MODE_NAMES[mode]}: </small>{value}</{tag}>'
        for mode, value in (("on", on), ("off", off)))


def job_brackets(job: dict) -> list[int]:
    found = {level_of(v) for v in arr(job.get("brackets"))} - {0}
    return sorted(found | {MAX_LEVEL})


# ---------------------------------------------------------------- ícones e ações

class Icons:
    """Cada ícone entra uma única vez no CSS, como data URI."""

    def __init__(self) -> None:
        self.rules: dict[str, str] = {}

    def css_class(self, filename: str) -> str:
        if not filename:
            return ""
        cls = "ic-" + re.sub(r"[^A-Za-z0-9_-]", "-", Path(filename).stem)
        if cls not in self.rules:
            path = ICONS / Path(filename).name
            if not path.is_file():
                warn(f"ícone ausente: data/icons/{filename}")
                return ""
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            self.rules[cls] = f".{cls}{{background-image:url(data:image/png;base64,{data})}}"
        return cls

    def css(self) -> str:
        return "\n".join(self.rules.values())


class Page:
    def __init__(self) -> None:
        self.icons = Icons()
        self.tips: dict[str, dict] = {}

    def tip_key(self, action: dict, button: str, button_html: str = "",
                anchor: str | None = None) -> str:
        entry = {
            "n": text(action.get("name")),
            "t": text(action.get("type")),
            "r": bool(action.get("role")),
            "d": text(action.get("desc")),
            "a": text(action.get("anchor")) if anchor is None else anchor,
            "b": button_html or chip(button),
            "s": text(action.get("status")),
        }
        for key, value in self.tips.items():
            if value == entry:
                return key
        key = f"t{len(self.tips)}"
        self.tips[key] = entry
        return key

    def art(self, action: dict, extra: str = "") -> str:
        """Quadro com o ícone; mostra iniciais se o arquivo não existir."""
        cls = self.icons.css_class(text(action.get("icon")))
        kind = {"GCD": "gcd", "oGCD": "ogcd"}.get(text(action.get("type")), "geral")
        fallback = ""
        if not cls:
            initials = "".join(w[0] for w in text(action.get("name")).split()[:2])
            fallback = esc(initials)
        if action.get("locked"):
            extra += " locked"
        return (f'<span class="frame {kind} {extra}" aria-hidden="true">'
                f'<span class="art {cls}">{fallback}</span></span>')


class Lookup:
    """Encontra a ação (e o botão) pelo nome, nas barras de um modo e no Hold.

    Com o plugin: Set 5, toque duplo, Hold. Sem o plugin: Set 1, toque duplo, Hold.
    """

    def __init__(self, job: dict, shared: dict, mode: str) -> None:
        self.by_name: dict[str, list[tuple[str, dict]]] = {}
        sets = obj(job.get("sets"))
        for set_name in MODE_SETS[mode]:
            triggers = SETS[set_name][2]
            self._add(obj(sets.get(set_name)), triggers)
        self._add(shared, SHARED_TRIGGERS)
        self.by_version: dict[str, str] = {}
        for key, entries in self.by_name.items():
            for _, action in entries:
                for version in versions_of(action):
                    self.by_version.setdefault(norm(text(version.get("name"))), key)

    def _add(self, slots: dict, triggers: tuple[str, str]) -> None:
        for slot, action in slots.items():
            if not isinstance(action, dict) or "_" not in slot:
                continue
            side, suffix = slot.split("_", 1)
            trigger = triggers[0] if side == "LT" else triggers[1]
            button = f"{trigger}+{DPAD.get(suffix, suffix)}"
            self.by_name.setdefault(norm(text(action.get("name"))), []).append((button, action))

    def find(self, name: str) -> list[tuple[str, dict]]:
        key = norm(name)
        if key in self.by_name:
            return self.by_name[key]
        # tolera sufixos como "Glare III ×3" ou "Dia (renovar)"
        trimmed = re.sub(r"\s*(?:\([^)]*\)|[×x]\s*\d+)\s*$", "", key)
        return self.by_name.get(trimmed, [])


# ---------------------------------------------------------------- diagramas

def slot_html(page: Page, slot: str, action, trigger: str, manual: set[str],
              level: int | None = None, attrs: str = "") -> str:
    suffix = slot.split("_", 1)[1]
    key = DPAD.get(suffix, suffix)
    button = f"{trigger}+{key}"
    if not isinstance(action, dict):
        return (f'<div class="slot empty" aria-label="{esc(button)}: vazio">'
                f'<span class="icon-wrap"><span class="frame"><span class="art"></span></span>'
                f'<span class="corner-glyph">{glyph(key)}</span></span>'
                f'<span class="slot-name">vazio</span></div>')
    final = text(action.get("name"))
    if level is not None:
        action = at_level(action, level)
    locked = bool(action.get("locked"))
    old = bool(action.get("old"))
    name = text(action.get("name"))
    anchor = text(action.get("anchor"))
    is_manual = not locked and norm(final) in manual
    classes = ["slot"]
    if locked:
        classes.append("locked")
    elif old:
        classes.append("old")
    if anchor:
        classes.append("anchor")
    if is_manual:
        classes.append("manual")
    label = f"{button}: {name}, {text(action.get('type'))}"
    plain = label + (f", {text(action.get('status'))}" if action.get("status") else "")
    if anchor:
        label += f", o plugin substitui ({anchor})"
    if is_manual:
        label += ", manual com o plugin ligado"
    if action.get("status"):
        label += f", {text(action.get('status'))}"
    seal = (f'<span class="lv-seal" aria-hidden="true">Lv {level_of(action.get("lvl"))}</span>'
            if locked else "")
    if anchor or is_manual:
        attrs += f'data-label-off="{esc(plain)}" '
    marker = '<span class="manual-mark" aria-hidden="true">M</span>' if is_manual else ""
    tag = f'<span class="anchor-tag">{esc(anchor)}</span>' if anchor else ""
    return (f'<div class="{" ".join(classes)}" tabindex="0" role="group" {attrs}'
            f'aria-label="{esc(label)}" data-tip="{page.tip_key(action, button)}">'
            f'<span class="icon-wrap">{page.art(action)}'
            f'<span class="corner-glyph" aria-hidden="true">{glyph(key)}</span>{marker}{seal}</span>'
            f'<span class="slot-name" lang="en">{esc(name)}</span>{tag}</div>')


def by_level(levels: list[int], render, universe: list[int] | None = None) -> str:
    """Um elemento por estado distinto; o JS mostra o do nível escolhido.

    `render(level, attrs)` devolve o HTML; níveis com o mesmo resultado
    compartilham o elemento. O nível 100 é o visível por padrão. Se `levels`
    for só parte de `universe`, o elemento some nos outros níveis.
    """
    groups: dict[str, list[int]] = {}
    for level in levels:
        groups.setdefault(render(level, ""), []).append(level)
    if len(groups) == 1 and (universe is None or len(levels) == len(universe)):
        return next(iter(groups))
    out = []
    for group in groups.values():
        hidden = "" if MAX_LEVEL in group else "hidden "
        attrs = f'data-lv="{" ".join(map(str, group))}" {hidden}'
        out.append(render(group[0], attrs))
    return "".join(out)


def level_slot(page: Page, slot: str, action, trigger: str, manual: set[str],
               levels: list[int] | None) -> str:
    if not levels or not isinstance(action, dict):
        return slot_html(page, slot, action, trigger, manual)
    return by_level(levels, lambda level, attrs: slot_html(
        page, slot, action, trigger, manual, level, attrs))


def diamond(page: Page, slots: dict, side: str, layout, trigger: str,
            manual: set[str], label: str, levels: list[int] | None = None) -> str:
    cells = "".join(
        f'<div class="pos {position}">'
        f'{level_slot(page, f"{side}_{suffix}", slots.get(f"{side}_{suffix}"), trigger, manual, levels)}</div>'
        for position, suffix in layout)
    return f'<div class="diamond" role="group" aria-label="{label}">{cells}</div>'


def bar(page: Page, slots: dict, triggers: tuple[str, str], manual: set[str],
        levels: list[int] | None = None) -> str:
    sides = []
    for side, trigger in zip(("LT", "RT"), triggers):
        sides.append(
            f'<div class="side side-{side.lower()}">'
            f'<div class="side-head">{chip_one(trigger, None)}</div>'
            f'<div class="diamonds">'
            f'{diamond(page, slots, side, DPAD_LAYOUT, trigger, manual, trigger + " D-pad", levels)}'
            f'{diamond(page, slots, side, FACE_LAYOUT, trigger, manual, trigger + " botões", levels)}'
            f"</div></div>")
    return f'<div class="bar">{"".join(sides)}</div>'


def bar_card(page: Page, title: str, hint: str, slots: dict,
             triggers: tuple[str, str], manual: set[str],
             levels: list[int] | None = None, ident: str = "",
             mode: str = "", twin: str = "") -> str:
    badge = by_level(levels, lambda level, attrs: (
        f'<span class="synced" {attrs}>Sincronizado no {level}</span>' if level < MAX_LEVEL
        else f'<span class="synced off" {attrs}></span>')) if levels else ""
    attr = f' id="{ident}"' if ident else ""
    if mode:  # cartão de um modo só; `twin` é o equivalente no outro
        attr += f' data-twin="{twin}"'
    cls = f"bar-card only-{mode}" if mode else "bar-card"
    return (f'<article class="{cls}"{attr}><header><h3>{title}</h3><p>{hint}</p>{badge}</header>'
            f"{bar(page, slots, triggers, manual, levels)}</article>")


def segmented(name: str, legend: str, options: list[tuple], checked) -> str:
    """Controle segmentado; a classe do fieldset é o prefixo de `name`."""
    items = "".join(
        f'<label><input type="radio" name="{name}" value="{value}" autocomplete="off"'
        f'{" checked" if value == checked else ""}><span>{label}</span></label>'
        for value, label in options)
    return f'<fieldset class="segmented {name.split("-")[0]}-options"><legend>{legend}</legend>{items}</fieldset>'


def level_options(name: str, levels: list[int], checked: int, legend: str) -> str:
    return segmented(name, legend, [(level, level) for level in levels], checked)


def control_bar(job: dict, levels: list[int] | None) -> str:
    """Barra fixa da aba do job: nível sincronizado e plugin ligado/desligado."""
    job_id = esc(job.get("id"))
    plugin = segmented("plugin-" + job_id, "Plugin",
                       [("on", "Ligado"), ("off", "Desligado")], "on")
    level_part = status_part = ""
    if levels:
        def count_for(mode):
            slots = job_slots(job, mode)

            def status(level, attrs):
                count = sum(level_of(a.get("lvl")) <= level for _, a in slots)
                return f'<span {attrs}><b>{count}</b> de {len(slots)} botões disponíveis</span>'

            return by_level(levels, status)

        label = 'Nível <span class="long">sincronizado</span>'
        level_part = level_options("nivel-" + job_id, levels, MAX_LEVEL, label)
        status_part = (f'<p class="picker-status" aria-live="polite">'
                       f'{by_mode(count_for("on"), count_for("off"))}</p>')
    return f'<div class="level-picker">{level_part}{plugin}{status_part}</div>'


def mini_hold(page: Page, shared: dict, ident: str = "") -> str:
    halves = []
    for side, trigger in zip(("LT", "RT"), SHARED_TRIGGERS):
        diamonds = []
        for layout in (DPAD_LAYOUT, FACE_LAYOUT):
            cells = []
            for position, suffix in layout:
                action = shared.get(f"{side}_{suffix}")
                key = DPAD.get(suffix, suffix)
                if isinstance(action, dict):
                    button = f"{trigger}+{key}"
                    label = esc(f"{button}: {text(action.get('name'))}")
                    cell = (f'<span class="mini-slot" tabindex="0" role="img" aria-label="{label}" '
                            f'data-tip="{page.tip_key(action, button)}">{page.art(action)}'
                            f'<span class="corner-glyph">{glyph(key)}</span></span>')
                else:
                    cell = '<span class="mini-slot empty" aria-hidden="true"><span class="frame"></span></span>'
                cells.append(f'<span class="pos {position}">{cell}</span>')
            diamonds.append(f'<span class="mini-diamond">{"".join(cells)}</span>')
        halves.append(f'<div class="mini-side">{chip_one(trigger, None)}'
                      f'<div class="mini-diamonds">{"".join(diamonds)}</div></div>')
    attr = f' id="{ident}"' if ident else ""
    return (f'<aside class="mini-hold"{attr}><div class="mini-copy"><h3>Hold compartilhado</h3>'
            "<p>Igual em todos os jobs.</p>"
            '<a class="more" href="#hold">Ver com os nomes <span aria-hidden="true">→</span></a></div>'
            f'{"".join(halves)}</aside>')


LEGEND = """<ul class="legend" aria-label="Legenda">
<li><span class="swatch gcd"></span><span><b>GCD</b> borda contínua</span></li>
<li><span class="swatch ogcd"></span><span><b>oGCD</b> borda tracejada</span></li>
<li class="only-on"><span class="swatch anchor"></span><span>O plugin substitui este botão</span></li>
{manual}<li><span class="swatch empty"></span><span>Vazio</span></li>
{levels}
</ul>"""
LEGEND_MANUAL = ('<li class="only-on"><span class="manual-mark static">M</span>'
                 "<span>Você aperta com o plugin ligado</span></li>\n")
LEGEND_LEVELS = ('<li><i class="key-locked">Lv</i><span>Ainda não aprendido</span></li>\n'
                 '<li><i class="key-old">Nome</i><span>Versão antiga (nível sincronizado)</span></li>\n')


# ---------------------------------------------------------------- blocos do guia

class Guide:
    def __init__(self, page: Page, lookups: dict[str, Lookup], job_id: str,
                 levels: list[int] | None = None, has_bands: bool = False) -> None:
        self.page = page
        self.lookups = lookups  # "on" e "off"
        self.job_id = job_id
        self.levels = levels  # níveis do seletor; None se o layout não tem "lvl"
        self.has_bands = has_bands
        # índice: grupo ("ligado", "combo" ou "sem") -> [(âncora, título)]
        self.toc: dict[str, list[tuple[str, str]]] = {"ligado": [], "combo": [], "sem": []}

    def anchor(self, group: str, slug: str, title: str) -> str:
        ident = f"{esc(self.job_id)}-{slug}"
        self.toc[group].append((ident, title))
        return ident

    def block(self, group: str, slug: str, title: str, body: str, extra: str = "",
              short: str = "", fold: bool = False, closed: bool = False) -> str:
        return block(title, body, extra, ident=self.anchor(group, slug, short or title),
                     fold=slug if fold else "", closed=closed)

    def find(self, name: str, mode: str) -> tuple[list[tuple[str, dict]], bool]:
        """(entradas, está nas barras do modo). Fora delas, usa o outro modo só
        para ter o ícone."""
        found = self.lookups[mode].find(name)
        if found:
            return found, True
        return self.lookups["off" if mode == "on" else "on"].find(name), False

    def buttons(self, name: str, off_button: str = "") -> tuple[str, dict | None, str]:
        """Botão da ação nos dois modos: (HTML, ação, âncora do plugin).

        `off_button` é o botão escrito no guia para o modo sem plugin, quando há.
        """
        shown = {}
        actions = {}
        for mode in ("on", "off"):
            found = self.lookups[mode].find(name)
            actions[mode] = found[0][1] if found else None
            if mode == "off" and off_button:
                shown[mode] = chip(off_button)
            elif found:
                shown[mode] = chip(found[0][0])
            else:
                other = "sem" if mode == "on" else "com o"
                shown[mode] = f'<span class="off-bar">só {other} plugin</span>'
        anchor = text(obj(actions["on"]).get("anchor"))
        return by_mode(shown["on"], shown["off"]), actions["off"] or actions["on"], anchor

    def resolve(self, item: dict, mode: str = "off", check: bool = True,
                level: int | None = None):
        """Acha item['acao'] nas barras do modo: (nome, botão, ação ou None)."""
        name = text(item.get("acao"))
        raw_button = text(item.get("btn"))
        found, inside = self.find(name, mode) if name else ([], True)
        lookup = self.lookups[mode]
        if not found and level is not None and norm(name) in lookup.by_version:
            found, inside = lookup.by_name[lookup.by_version[norm(name)]], True
            final = text(found[0][1].get("name"))
            warn(f"{self.job_id}: niveis[{level}].rotacao usa {name!r}; "
                 f"o esperado é o nome do slot, {final!r}")
            name = final
        if raw_button and not parse_button(raw_button) and "chip raw" in chip(raw_button):
            warn(f"{self.job_id}: botão não reconhecido, exibido como texto: {raw_button!r}")
        if not found:
            if name:
                warn(f"{self.job_id}: ação sem ícone (fora do layout): {name!r}")
            return name, "", None
        if not inside:
            warn(f"{self.job_id}: {name!r} não está nas barras do modo {MODE_NAMES[mode]}")
        button, action = found[0]
        # com mais de um botão para a mesma ação, vale o citado no guia
        for candidate, other in found:
            if parse_button(candidate) == parse_button(raw_button):
                button, action = candidate, other
        parsed = parse_button(raw_button)
        if check and inside and parsed and parsed[1]:
            expected = [parse_button(b) for b, _ in found]
            if parsed not in expected:
                options = " / ".join(b for b, _ in found)
                warn(f"{self.job_id}: {name!r} aparece em {raw_button}, mas {MODE_NAMES[mode]} "
                     f"está em {options}")
        return name, button, action

    @staticmethod
    def view(name: str, action: dict | None, level: int | None):
        """(nome, ação) como aparecem no nível; ações sem "lvl" não mudam."""
        if action is None or level is None or "lvl" not in action:
            return name, action
        final = text(action.get("name"))
        shown = at_level(action, level)
        suffix = name[len(final):] if norm(name).startswith(norm(final)) else ""
        return text(shown.get("name")) + suffix, shown

    def icon(self, name: str, action: dict | None, button: str,
             button_html: str = "", anchor: str | None = None) -> str:
        if action is None:
            return ""
        key = self.page.tip_key(action, button, button_html, anchor)
        return (f'<span class="list-icon" tabindex="0" role="img" aria-label="{esc(name)}" '
                f'data-tip="{key}">{self.page.art(action)}</span>')

    @staticmethod
    def state(action: dict | None) -> str:
        action = action or {}
        return " locked" if action.get("locked") else " old" if action.get("old") else ""

    # ------------------------------------------------ filtragem por nível

    def leveled(self, entries: list, render, hide: bool) -> tuple[str, str, list[int]]:
        """Distribui itens entre a lista e o "aparecem só depois".

        entries: [(dados, ação ou None)]; render(dados, nível, attrs) -> HTML.
        Com hide, o item ainda não aprendido sai da lista e vai para o fim;
        sem hide, fica no lugar (apagado). Devolve (lista, fim, níveis em que
        cada item escondido é aprendido).
        """
        main, later, learned_at = [], [], []
        for data, action in entries:
            if not self.levels or action is None or "lvl" not in action:
                main.append(render(data, None, ""))
                continue
            draw = lambda level, attrs, data=data: render(data, level, attrs)
            if not hide:
                main.append(by_level(self.levels, draw))
                continue
            learned = level_of(action.get("lvl"))
            open_levels = [level for level in self.levels if level >= learned]
            closed = [level for level in self.levels if level < learned]
            if open_levels:
                main.append(by_level(open_levels, draw, self.levels))
            if closed:
                later.append(by_level(closed, draw, self.levels))
                learned_at.append(learned)
        return "".join(main), "".join(later), learned_at

    def later(self, content: str, learned_at: list[int]) -> str:
        """Linha expansível "N itens aparecem só depois do nível L"."""
        if not content:
            return ""

        def count(level):
            return sum(learned > level for learned in learned_at)

        def summary(level, attrs):
            n = count(level)
            what = "item aparece" if n == 1 else "itens aparecem"
            return f"<span {attrs}>{n} {what} só depois do nível {level}</span>"

        levels = [level for level in self.levels if count(level)]
        shown = " ".join(map(str, levels))
        return (f'<details class="later" data-lv="{shown}" hidden>'
                f"<summary>{by_level(levels, summary, self.levels)}</summary>{content}</details>")

    def none_yet(self, total: int, learned_at: list[int]) -> str:
        """Aviso para quando a lista inteira ainda não existe no nível."""
        if not learned_at or len(learned_at) < total:
            return ""
        levels = [level for level in self.levels if level < min(learned_at)]
        return by_level(levels, lambda level, attrs: (
            f'<p class="none-yet" {attrs}>Nenhuma ação desta lista existe no nível {level}.</p>'),
            self.levels) if levels else ""

    # ------------------------------------------------ listas

    def row(self, entry, detail: str, level: int | None, attrs: str) -> str:
        item, name, button, action = entry
        name, action = self.view(name, action, level)
        seal = (f' <span class="lv-tag">Lv {level_of(action.get("lvl"))}</span>'
                if action and action.get("locked") else "")
        icon = self.icon(name, action, button) or '<span class="list-icon none" aria-hidden="true"></span>'
        note = text(item.get(detail))
        return (f'<li class="row{self.state(action)}" {attrs}>'
                f'<span class="row-btn">{chip(item.get("btn"))}</span>{icon}'
                f'<div class="row-text">'
                + (f'<strong><span lang="en">{esc(name)}</span>{seal}</strong>' if name else "")
                + (f"<p>{esc(note)}</p>" if note else "")
                + "</div></li>")

    def entries(self, items, mode: str = "off") -> list:
        out = []
        for item in dicts(items):
            name, button, action = self.resolve(item, mode)
            out.append(((item, name, button, action), action))
        return out

    def listing(self, items, detail: str, cls: str = "rows", tag: str = "ul",
                mode: str = "off") -> str:
        """Lista que acompanha o seletor de nível."""
        entries = self.entries(items, mode)
        if not entries:
            return ""
        return self.level_list(entries, lambda e, level, attrs: self.row(e, detail, level, attrs),
                               cls, tag)

    def level_list(self, entries: list, render, cls: str, tag: str) -> str:
        """Lista que esconde o que ainda não foi aprendido e guarda o resto em "depois"."""
        main, rest, learned_at = self.leveled(entries, render, hide=True)
        return (f'<{tag} class="{cls}">{main}</{tag}>'
                + self.none_yet(len(entries), learned_at)
                + self.later(f'<{tag} class="{cls}">{rest}</{tag}>' if rest else "", learned_at))

    def band_priority(self, items, level: int) -> str:
        """Prioridade de uma faixa: nível fixo, com aviso se algo não existe nele."""
        rows = []
        for item in dicts(items):
            name, button, action = self.resolve(item, level=level)
            if action and "lvl" in action and level_of(action.get("lvl")) > level:
                warn(f"{self.job_id}: niveis[{level}].rotacao usa {text(action.get('name'))!r} "
                     f"(Lv {level_of(action.get('lvl'))}), acima do nível {level}")
            rows.append(self.row((item, name, button, action), "regra", level, ""))
        return f'<ol class="rows numbered">{"".join(rows)}</ol>' if rows else ""

    def priority(self, items) -> str:
        return self.listing(items, "regra", "rows numbered", "ol")

    def via_button(self, via: str, where: str) -> tuple[str, dict | None]:
        """Botão (Set 5 → toque duplo → Hold) da ação pela qual o plugin age."""
        found = self.lookups["on"].find(via)
        if not found:
            warn(f"{self.job_id}: {where}: 'via' {via!r} não está nas barras (Set 5, toque duplo, Hold)")
            return "", None
        return found[0]

    def step(self, entry, level: int | None, attrs: str) -> str:
        item, name, button, action = entry
        name, action = self.view(name, action, level)
        seal = (f'<span class="lv-seal" aria-hidden="true">Lv {level_of(action.get("lvl"))}</span>'
                if action and action.get("locked") else "")
        spoken = (f'<span class="sr">ainda não aprendido, nível {level_of(action.get("lvl"))}</span>'
                  if seal else "")
        icon = self.icon(name, action, button) or '<span class="list-icon none" aria-hidden="true"></span>'
        note = text(item.get("nota"))
        who = ""
        button_html = chip(item.get("btn"))
        if "quem" in item:  # modo combo: o plugin faz sozinho ou você aperta
            plugin = text(item.get("quem")) == "plugin"
            badge = f'<span class="who">{"Plugin" if plugin else "Você"}</span>'
            via = text(item.get("via")) if plugin else ""
            if via:  # sai por outro botão: mostra o botão que você aperta
                via_btn, via_action = self.via_button(via, f"modo_combo.passos[{text(item.get('acao'))}]")
                if via_action:
                    via_name = self.view(via, via_action, level)[0]
                    button_html = chip(via_btn)
                    badge += f'<small class="via">pelo {esc(via_name)}</small>'
            who = (f" who-{'plugin' if plugin else 'you'}", badge)
        return (f'<li class="step{self.state(action)}{who[0] if who else ""}" {attrs}><div class="step-icon">{icon}'
                f'<span class="num" aria-hidden="true"></span>{seal}</div>'
                + (f'<strong lang="en">{esc(name)}</strong>' if name else "")
                + spoken + button_html + (who[1] if who else "")
                + (f"<p>{esc(note)}</p>" if note else "")
                + "</li>")

    def sequence_block(self, data, slug: str, title: str, hide: bool, notice: str = "",
                       short: str = "", fold: bool = False, group: str = "sem",
                       mode: str = "off") -> str:
        data = obj(data)
        note = text(data.get("nota"))
        entries = self.entries(data.get("passos"), mode)
        if not note and not entries:
            return ""
        out = f'<p class="lead">{esc(note)}</p>' if note else ""
        if entries:
            main, rest, learned_at = self.leveled(entries, self.step, hide)
            out += (f'<ol class="timeline">{main}</ol>'
                    + self.none_yet(len(entries), learned_at)
                    + self.later(f'<ol class="timeline">{rest}</ol>' if rest else "", learned_at))
        return self.block(group, slug, title, notice + out, "wide", short, fold)

    @staticmethod
    def combo_legend() -> str:
        return ('<ul class="legend combo-legend" aria-label="Legenda">'
                '<li><span class="swatch who-plugin"></span><span><b>Plugin</b> faz sozinho</span></li>'
                '<li><span class="swatch who-you"></span><span><b>Você</b> aperta</span></li>'
                "</ul>")

    @staticmethod
    def prose_of(data: dict) -> str:
        """Resumo (lead) e parágrafos de `explicacao` (lista ou texto)."""
        summary = text(data.get("resumo"))
        raw = data.get("explicacao")
        explanation = ("".join(f"<p>{esc(part)}</p>" for part in strings(raw))
                       if isinstance(raw, list) else paragraphs(raw))
        if not (summary or explanation):
            return ""
        lead = f'<p class="lead">{esc(summary)}</p>' if summary else ""
        return f'<div class="prose">{lead}{explanation}</div>'

    @staticmethod
    def wrath_cards(wrath: dict) -> str:
        cards = []
        for key, heading in (("ligar", "Ligar"), ("desligar", "Desligar"), ("assistentes", "Assistentes")):
            items = "".join(f"<li>{esc(i)}</li>" for i in strings(wrath.get(key)))
            if items:
                cards.append(f'<section class="wrath-card wrath-{key}"><h4>{heading}</h4>'
                             f"<ul>{items}</ul></section>")
        return f'<div class="wrath-cards">{"".join(cards)}</div>' if cards else ""

    def combo_row(self, entry, level: int | None, attrs: str) -> str:
        """Linha de cura do modo combo. Itens do plugin mostram o botão pelo qual o
        plugin age (`via`); os seus mostram o próprio botão."""
        item, name, button, action, shown, via, via_action = entry
        name, action = self.view(name, action, level)
        plugin = text(item.get("quem")) == "plugin"
        seal = (f' <span class="lv-tag">Lv {level_of(action.get("lvl"))}</span>'
                if action and action.get("locked") else "")
        badge = f'<span class="who">{"Plugin" if plugin else "Você"}</span>'
        if plugin and via_action:
            badge += f'<span class="via">pelo {esc(self.view(via, via_action, level)[0])}</span>'
            direct = text(item.get("btn"))
            if direct and parse_button(direct) != parse_button(shown):
                # onde a própria ação fica na barra, caso você queira apertá-la direto
                badge += f'<span class="via">direto: {chip(direct)}</span>'
        button_html = chip(shown)
        icon = self.icon(name, action, button, button_html) or \
            '<span class="list-icon none" aria-hidden="true"></span>'
        note = text(item.get("nota"))
        return (f'<li class="row who-{"plugin" if plugin else "you"}{self.state(action)}" {attrs}>'
                f'<span class="row-btn">{button_html}</span>{icon}<div class="row-text">'
                f'<strong><span lang="en">{esc(name)}</span>{seal}</strong>'
                f'<span class="who-line">{badge}</span>'
                + (f"<p>{esc(note)}</p>" if note else "") + "</div></li>")

    def combo_entries(self, items: list[dict], where: str) -> tuple[list, list]:
        """(os que o botão escolhe, os que você aperta), cada um [(dados, ação)]."""
        plugin, you = [], []
        for item in items:
            quem = text(item.get("quem"))
            if quem not in ("plugin", "voce"):
                warn(f"{self.job_id}: {where}: 'quem' de {text(item.get('acao'))!r} deve ser "
                     f"'plugin' ou 'voce' (veio {quem!r}); tratado como 'voce'")
            name, button, action = self.resolve(item, "on")
            shown, via, via_action = button, text(item.get("via")), None
            if quem == "plugin" and via:
                via_btn, via_action = self.via_button(via, where)
                shown = via_btn or text(item.get("btn"))
            else:
                shown = text(item.get("btn")) or button
            entry = ((item, name, button, action, shown, via, via_action), action)
            (plugin if quem == "plugin" else you).append(entry)
        return plugin, you

    def combo_cures(self, data: dict, title: str) -> list[str]:
        """Bloco "Curas no modo combo" e a configuração do WrathCombo das curas."""
        parts = []
        columns = []
        for key, heading in (("st", "Alvo único"), ("aoe", "Grupo")):
            part = obj(data.get(key))
            items = dicts(part.get("itens"))
            if not items:
                continue
            plugin, you = self.combo_entries(items, f"modo_combo.curas.{key}")
            head = f'<header><h4>{heading}</h4>'
            button = text(part.get("botao"))
            if button:
                found = self.lookups["on"].find(button)
                if found:
                    btn, action = found[0]
                    head += (f'<p class="cure-button">{self.icon(button, action, btn)}'
                             f'{chip(btn)}<span lang="en">{esc(button)}</span></p>')
                else:
                    warn(f"{self.job_id}: modo_combo.curas.{key}.botao: {button!r} fora das barras")
            note = text(part.get("nota"))
            if note:
                head += f'<p class="column-note">{esc(note)}</p>'
            head += "</header>"
            body = ""
            if plugin:
                body += ('<h5 class="cure-sub sub-plugin">O botão escolhe</h5>'
                         + self.level_list(plugin, self.combo_row, "rows numbered", "ol"))
            if you:
                body += ('<h5 class="cure-sub sub-you">Você aperta</h5>'
                         + self.level_list(you, self.combo_row, "rows", "ul"))
            columns.append(f'<div class="cure-column">{head}{body}</div>')
        prose = self.prose_of(data)
        tips = "".join(f"<li>{esc(t)}</li>" for t in strings(data.get("dicas")))
        if columns or prose:
            body = (prose + (self.combo_legend() if columns else "")
                    + (f'<div class="cure-columns">{"".join(columns)}</div>' if columns else "")
                    + (f'<h5 class="cure-sub sub-tips">Dicas</h5><ul class="tips">{tips}</ul>'
                       if tips else ""))
            parts.append(self.block("combo", "combo-curas", title, body, "wide cure", short="Curas"))
        cards = self.wrath_cards(obj(data.get("wrath")))
        if cards:
            parts.append(self.block("combo", "combo-curas-wrath", "Configuração do WrathCombo: curas",
                                    cards, "wide", short="WrathCombo: curas", fold=True, closed=True))
        return parts

    def transition_step(self, entry, level: int | None, attrs: str) -> str:
        """Um passo: desligue a opção no Wrath → aperte você a ação."""
        item, name, button, action = entry
        name, action = self.view(name, action, level)
        seal = (f' <span class="lv-tag">Lv {level_of(action.get("lvl"))}</span>'
                if action and action.get("locked") else "")
        icon = self.icon(name, action, button) or '<span class="list-icon none" aria-hidden="true"></span>'
        note = text(item.get("nota"))
        return (f'<li class="transition-step{self.state(action)}" {attrs}>'
                '<div class="t-wrath"><span class="who">Desligue no Wrath</span>'
                f'<strong lang="en">{esc(item.get("opcao"))}</strong></div>'
                '<span class="t-arrow" aria-hidden="true">→</span>'
                f'<div class="t-you"><span class="who">Aperte você</span><div class="t-action">{icon}'
                f'<span class="t-chip">{chip(item.get("btn"))}</span>'
                f'<strong lang="en">{esc(name)}</strong>{seal}</div>'
                + (f"<p>{esc(note)}</p>" if note else "") + "</div></li>")

    def combo_transition(self, data: dict) -> list[str]:
        """Bloco "Do combo para o manual"."""
        if not data:
            return []
        title = esc(data.get("titulo")) or "Do combo para o manual"
        entries = []
        for item in dicts(data.get("passos")):
            name, button, action = self.resolve(item, "on")
            entries.append(((item, name, button, action), action))
        intro = paragraphs(data.get("intro"))
        end = paragraphs(data.get("fim"))
        if not (entries or intro or end):
            return []
        body = f'<div class="prose">{intro}</div>' if intro else ""
        if entries:
            body += self.level_list(entries, self.transition_step, "transition", "ol")
        if end:
            body += ('<div class="transition-end"><span class="who">Passo final</span>'
                     f'<div class="prose">{end}</div>'
                     f'<a class="more" href="#{esc(self.job_id)}-barra-principal">Ver a Barra principal '
                     '(Set 1) <span aria-hidden="true">→</span></a></div>')
        return [self.block("combo", "combo-transicao", title, body, "wide", short="Para o manual")]

    def combo(self, data) -> tuple[str, str]:
        """Seção "Modo combo": (título, blocos). O botão de cada ação é sempre o da
        barra do plugin (Set 5 → toque duplo → Hold), qualquer que seja o toggle Plugin."""
        data = obj(data)
        title = esc(data.get("titulo")) or "Modo combo"
        cures = obj(data.get("curas"))
        parts = []
        prose = self.prose_of(data)
        if prose:
            parts.append(self.block("combo", "combo-como", f"Como o {title.lower()} funciona",
                                    prose, "wide overview", short="Como funciona"))
        steps = dicts(data.get("passos"))
        for step in steps:
            if text(step.get("quem")) not in ("plugin", "voce"):
                warn(f"{self.job_id}: modo_combo: 'quem' de {text(step.get('acao'))!r} deve ser "
                     f"'plugin' ou 'voce' (veio {text(step.get('quem'))!r}); tratado como 'voce'")
        if steps:
            bar = (f'<p class="combo-note">Os botões são os da <b>Barra do plugin (Set 5)</b>, com o toggle '
                   f'Plugin em Ligado ou Desligado. Para ver a barra desenhada, '
                   f'<a href="#{esc(self.job_id)}-barra-plugin">abra a Barra do plugin</a> '
                   "(o toggle vai para Ligado).</p>")
            parts.append(self.sequence_block(
                {"passos": steps}, "combo-rotacao",
                "Rotação do modo combo" + (": dano" if cures else ""), hide=True,
                notice=self.combo_legend() + bar, short="Rotação", group="combo", mode="on"))
        cards = self.wrath_cards(obj(data.get("wrath")))
        if cards:
            parts.append(self.block("combo", "combo-wrath",
                                    "Configuração do WrathCombo" + (": dano" if cures else ""),
                                    cards, "wide", short="WrathCombo" + (": dano" if cures else ""),
                                    fold=True, closed=True))
        tips = "".join(f"<li>{esc(t)}</li>" for t in strings(data.get("dicas")))
        if tips:
            parts.append(self.block("combo", "combo-dicas", f"Dicas do {title.lower()}",
                                    f'<ul class="tips">{tips}</ul>', "wide", short="Dicas"))
        if cures:
            parts += self.combo_cures(cures, esc(cures.get("titulo")) or "Curas no modo combo")
        parts += self.combo_transition(obj(data.get("transicao")))
        return title, "".join(parts)

    def opener_notice(self) -> str:
        if not self.levels:
            return ""
        if self.has_bands:
            message = ("Abertura do nível 100. Em nível sincronizado, siga a rotação da faixa em "
                       f'<a href="#{esc(self.job_id)}-niveis">Níveis mais baixos</a>.')
        else:
            message = "Abertura do nível 100. Em nível sincronizado, a sequência muda."
        return by_level(self.levels, lambda level, attrs: (
            f'<p class="sync-note" {attrs}>{message}</p>' if level < MAX_LEVEL else ""))

    def level_notice(self) -> str:
        if not self.levels:
            return ""
        return by_level(self.levels, lambda level, attrs: (
            f'<p class="sync-note section-note" {attrs}>Mostrando o nível {level}: ações ainda não '
            "aprendidas foram ocultadas; as regras foram escritas para o nível 100.</p>"
            if level < MAX_LEVEL else ""))

    def plugin_on(self, data) -> str:
        data = obj(data)
        parts = []
        main = self.listing(data.get("principais"), "texto", mode="on")
        manual = self.listing(data.get("manuais"), "texto", mode="on")
        if main:
            parts.append(self.block("ligado", "principais", "Botões principais", main))
        if manual:
            parts.append(self.block("ligado", "manuais", "Aperte você mesmo", manual))
        tips = strings(data.get("dicas"))
        if tips:
            items = "".join(f"<li>{esc(t)}</li>" for t in tips)
            parts.append(self.block("ligado", "dicas", "Dicas", f'<ul class="tips">{items}</ul>',
                                    "wide", fold=True))
        return "".join(parts)

    def action_chip(self, entry, level: int | None, attrs: str) -> str:
        name, (button_html, anchor), action = entry
        if action is None:
            return ('<li class="action-chip missing">'
                    '<span class="list-icon none" aria-hidden="true"></span>'
                    f'<span lang="en">{esc(name)}</span></li>')
        name, action = self.view(name, action, level)
        seal = (f'<span class="lv-tag">Lv {level_of(action.get("lvl"))}</span>'
                if action.get("locked") else "")
        if action.get("locked"):
            anchor = ""
        key = self.page.tip_key(action, "", button_html, anchor)
        return (f'<li class="action-chip{self.state(action)}" tabindex="0" data-tip="{key}" {attrs}>'
                f'<span class="list-icon" aria-hidden="true">{self.page.art(action)}</span>'
                f'{button_html}<span class="chip-name" lang="en">{esc(name)}</span>{seal}</li>')

    def action_chips(self, names, where: str) -> str:
        """[ícone][botão] nome, com o botão tirado do layout, nos dois modos."""
        entries = []
        for name in strings(names):
            button_html, action, anchor = self.buttons(name)
            if action is None:
                warn(f"{self.job_id}: {where}: ação fora do layout: {name!r}")
            entries.append(((name, (button_html, anchor), action), action))
        if not entries:
            return ""
        main, rest, learned_at = self.leveled(entries, self.action_chip, hide=True)
        return (f'<ul class="action-chips">{main}</ul>'
                + self.later(f'<ul class="action-chips">{rest}</ul>' if rest else "", learned_at))

    def beginner(self, data) -> str:
        data = obj(data)
        intro = paragraphs(data.get("intro"))
        lessons = []
        for number, step in enumerate(dicts(data.get("passos")), 1):
            title = text(step.get("titulo"))
            body = paragraphs(step.get("texto"))
            chips = self.action_chips(step.get("acoes"), f"iniciante.passos[{number}].acoes")
            if not (title or body or chips):
                continue
            heading = f"<h3>{esc(title)}</h3>" if title else ""
            lessons.append(f'<li class="lesson"><div>{heading}{body}{chips}</div></li>')
        extras = []
        plugin = paragraphs(data.get("plugin"))
        if plugin:
            extras.append('<article class="beginner-plugin only-on">'
                          f"<h3>Com o plugin</h3>{plugin}</article>")
        mistakes = "".join(f"<li>{esc(m)}</li>" for m in strings(data.get("erros")))
        if mistakes:
            extras.append('<article class="beginner-mistakes"><h3>Erros comuns</h3>'
                          f"<ul>{mistakes}</ul></article>")
        out = f'<div class="beginner-intro">{intro}</div>' if intro else ""
        if lessons:
            out += f'<ol class="lessons">{"".join(lessons)}</ol>'
        if extras:
            out += f'<div class="beginner-extras">{"".join(extras)}</div>'
        return out

    def healing(self, data) -> str:
        """Prioridades de cura (alvo único e grupo), só para quem tiver o campo."""
        data = obj(data)
        columns = []
        for key, title in (("st", "Alvo único"), ("aoe", "Grupo")):
            part = obj(data.get(key))
            note = text(part.get("nota"))
            priority = self.priority(part.get("prioridade"))
            if not note and not priority:
                continue
            subtitle = f'<p class="column-note">{esc(note)}</p>' if note else ""
            columns.append(f'<div class="cure-column"><header><h4>{title}</h4>{subtitle}</header>'
                           f"{priority}</div>")
        note = text(data.get("nota"))
        if not note and not columns:
            return ""
        lead = f'<p class="lead">{esc(note)}</p>' if note else ""
        body = f'<div class="cure-columns">{"".join(columns)}</div>' if columns else ""
        ident = self.anchor("sem", "cura", "Cura")
        return (f'<article class="block wide cure" id="{ident}">'
                f"<h3>Prioridade de cura</h3>{lead}{body}</article>")

    def plugin_off(self, data) -> str:
        data = obj(data)
        parts = []
        overview = paragraphs(data.get("visao_geral"))
        if overview:
            parts.append(self.block("sem", "visao", "Como a rotação funciona",
                                    f'<div class="prose">{overview}</div>', "wide overview",
                                    short="Como funciona"))
        parts.append(self.sequence_block(data.get("opener"), "abertura", "Abertura (opener)",
                                         hide=False, notice=self.opener_notice(),
                                         short="Abertura", fold=True))
        single = self.priority(data.get("st"))
        if single:
            parts.append(self.block("sem", "st", "Prioridade: alvo único", single,
                                    short="Alvo único"))
        aoe = obj(data.get("aoe"))
        when = text(aoe.get("quando"))
        priority = self.priority(aoe.get("prioridade"))
        if when or priority:
            lead = f'<p class="lead">{esc(when)}</p>' if when else ""
            parts.append(self.block("sem", "aoe", "Prioridade: área (AoE)", lead + priority,
                                    short="Área (AoE)"))
        parts.append(self.sequence_block(data.get("burst"), "burst", "Burst", hide=True))
        parts.append(self.healing(data.get("cura")))
        defense = obj(data.get("defesa"))
        rows = self.listing(defense.get("itens"), "regra", "rows two-up")
        if rows:
            title = esc(defense.get("titulo")) or "Defesa"
            parts.append(self.block("sem", "defesa", title, rows, "wide", fold=True))
        cards = "".join(
            f'<li><h4>{esc(r.get("nome"))}</h4><p>{esc(r.get("texto"))}</p></li>'
            for r in dicts(data.get("recursos"))
            if text(r.get("nome")) or text(r.get("texto")))
        if cards:
            parts.append(self.block("sem", "recursos", "Recursos",
                                    f'<ul class="resources">{cards}</ul>', "wide",
                                    fold=True, closed=True))
        return "".join(parts)

    def chain(self, value: str) -> str:
        """'Temperance → Divine Caress' vira uma sequência com ícones."""
        parts = []
        for name in (p for p in re.split(r"\s*(?:→|->)\s*", value) if p):
            button_html, action, anchor = self.buttons(name)
            icon = self.icon(name, action, "", button_html, anchor)
            lang = ' lang="en"' if action else ""
            parts.append(f'<span class="link">{icon}<span{lang}>{esc(name)}</span></span>')
        return '<span class="then" aria-label="depois">→</span>'.join(parts)

    def transforms(self, items) -> str:
        rows = []
        for item in dicts(items):
            name, button, action = self.resolve(item)
            # a tabela aparece nos dois modos: o botão acompanha o toggle
            if action:
                button_html, _, anchor = self.buttons(name, text(item.get("btn")))
            else:
                button_html, anchor = chip(item.get("btn")), ""
            icon = self.icon(name, action, button, button_html, anchor)
            becomes = self.chain(text(item.get("vira")))
            rows.append(
                f'<tr><td data-label="Botão">{button_html}</td>'
                f'<td data-label="Ação"><span class="cell-action">{icon}<span lang="en">{esc(name)}</span></span></td>'
                f'<td data-label="Vira"><span class="cell-action">{becomes}</span></td>'
                f'<td data-label="Quando">{esc(item.get("quando"))}</td></tr>')
        if not rows:
            return ""
        return ('<div class="table-wrap"><table class="transforms"><thead><tr>'
                '<th scope="col">Botão</th><th scope="col">Ação</th><th scope="col">Vira</th>'
                '<th scope="col">Quando</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table></div>')


def new_in_band(page: Page, job: dict, previous: int, level: int, mode: str) -> str:
    """Botões das barras do modo aprendidos ou melhorados em previous < Lv <= level."""
    fresh = []
    for button, action in job_slots(job, mode):
        learned = level_of(action.get("lvl"))
        upgrades = [v for v in versions_of(action)
                    if previous < level_of(v.get("lvl")) <= level]
        if previous < learned <= level:
            fresh.append((0, learned, button, action))
        elif learned <= level and upgrades:
            fresh.append((1, level_of(upgrades[-1].get("lvl")), button, action))
    items = []
    for upgraded, since, button, action in sorted(fresh, key=lambda f: f[:2]):
        view = at_level(action, level)
        name = text(view.get("name"))
        kind = "melhoria" if upgraded else "botão novo"
        items.append(
            f'<li class="{"upgrade" if upgraded else "unlock"}">'
            f'<span class="list-icon" tabindex="0" role="img" aria-label="{esc(name)}" '
            f'data-tip="{page.tip_key(view, button)}">{page.art(view)}</span>'
            f'<span class="new-text"><strong lang="en">{esc(name)}</strong>'
            f'<span class="new-meta">{chip(button)}<small>Lv {since} · {kind}</small></span></span></li>')
    if not items:
        return '<p class="none-new">Nada muda nas barras nesta faixa.</p>'
    return f'<ul class="new-list">{"".join(items)}</ul>'


def level_entries(job_id: str, guide: dict, brackets: list[int]) -> list[tuple[int, dict]]:
    entries: dict[int, dict] = {}
    for entry in dicts(guide.get("niveis")):
        level = level_of(entry.get("nivel"))
        if not 0 < level < MAX_LEVEL:
            reason = ("o nível 100 é o guia normal" if level == MAX_LEVEL
                      else "valor inválido")
            warn(f"{job_id}: niveis com nivel {entry.get('nivel')!r} ignorado ({reason})")
            continue
        if level in entries:
            warn(f"{job_id}: niveis repete o nivel {level}; só o primeiro foi usado")
            continue
        if level not in brackets:
            options = ", ".join(str(b) for b in brackets if b < MAX_LEVEL)
            warn(f"{job_id}: niveis.nivel {level} está fora dos brackets ({options})")
        entries[level] = entry
    return sorted(entries.items())


def levels_section(page: Page, render: "Guide", job: dict,
                   entries: list[tuple[int, dict]], brackets: list[int]) -> str:
    if not entries:
        return ""
    job_id = esc(job.get("id"))
    panels = []
    previous = None
    for index, (level, entry) in enumerate(entries):
        # a faixa anterior é a anterior do guia; sem ela, o bracket anterior
        before = previous if previous is not None else max(
            (b for b in brackets if b < level), default=None)
        previous = level
        if before is None:
            def available(mode):
                slots = job_slots(job, mode)
                count = sum(level_of(a.get("lvl")) <= level for _, a in slots)
                return f'<p class="available">Botões disponíveis: <b>{count}</b> de {len(slots)}</p>'

            changes = by_mode(available("on"), available("off"), "div")
        else:
            changes = (f'<h4>Novo nesta faixa <small>depois do {before}</small></h4>'
                       + by_mode(new_in_band(page, job, before, level, "on"),
                                 new_in_band(page, job, before, level, "off"), "div"))
        summary = text(entry.get("resumo"))
        rotation = render.band_priority(entry.get("rotacao"), level)
        tips = "".join(f"<li>{esc(t)}</li>" for t in strings(entry.get("dicas")))
        link = (f'<a class="to-bars" href="#{job_id}-barras" data-set-level="{level}">'
                'Ver barras neste nível <span aria-hidden="true">↑</span></a>'
                if level in brackets else "")
        automatic = (f'<p class="band-plugin only-on">Com o plugin, {chip("LT+X")} e '
                     f'{chip("RT+X")} se adaptam ao nível sozinhos.</p>')
        manual_list = (f'<div class="band-rotation only-off"><h4>Prioridade</h4>{rotation}</div>'
                       if rotation else "")
        columns = f'<div class="band-main">{automatic}{manual_list}</div>'
        if tips:
            columns += f'<div class="band-tips"><h4>Dicas</h4><ul class="tips">{tips}</ul></div>'
        panels.append(
            f'<article class="block level-panel{" active" if index == 0 else ""}" data-band="{level}">'
            f'<header><h3>Nível {level}</h3>{link}</header>'
            + (f'<p class="lead">{esc(summary)}</p>' if summary else "")
            + paragraphs(entry.get("explicacao"), "explain")
            + f'<div class="band-new">{changes}</div>'
            + f'<div class="band-columns">{columns}</div>'
            + "</article>")
    picker = level_options("faixa-" + job_id, [level for level, _ in entries],
                           entries[0][0], "Faixa de nível")
    return f'{picker}{"".join(panels)}'


# ---------------------------------------------------------------- macros
# Mesma lógica e ordem de make_macros.py (que gera macros/*.txt no nível 100).

GAME_SLOT = {"X": "AL", "Y": "AU", "B": "AR", "A": "AD",
             "L": "DL", "U": "DU", "R": "DR", "D": "DD"}
MACRO_ORDER = ("X", "Y", "B", "A", "U", "R", "D", "L")
MACRO_LINES = 15  # limite de linhas de uma macro do jogo
SHARED_SET = 3


def macro_slots(slots: dict) -> list[tuple[str, str, dict]]:
    """[(chave do layout, slot do /chotbar, ação)]: LT antes de RT, X Y B A ↑ → ↓ ←."""
    out = []
    for key, action in slots.items():
        side, _, button = key.partition("_")
        if isinstance(action, dict) and button in GAME_SLOT:
            out.append((key, ("L" if side == "LT" else "R") + GAME_SLOT[button], action))
    return sorted(out, key=lambda s: (s[0].split("_")[0], MACRO_ORDER.index(s[0].split("_")[1])))


def job_macro(job: dict, level: int) -> tuple[list[str], int, int]:
    """(linhas, botões que entram, botões ainda não aprendidos) no nível."""
    lines = ([f"/chotbar share {n} off" for n in SET_NUMBERS.values()]
             + [f"/chotbar remove {n} all" for n in SET_NUMBERS.values()])
    placed = missing = 0
    sets = obj(job.get("sets"))
    for set_name, number in SET_NUMBERS.items():
        for _, slot, action in macro_slots(obj(sets.get(set_name))):
            shown = at_level(action, level)
            if shown["locked"]:
                missing += 1
                continue
            lines.append(f'/chotbar set "{text(shown.get("name"))}" {number} {slot}')
            placed += 1
    return lines, placed, missing


def shared_macro(shared: dict) -> tuple[list[str], list[tuple[str, str]]]:
    """(linhas do Set 3, [(botão, nome)] que precisam ser arrastados à mão)."""
    lines = [f"/chotbar share {SHARED_SET} on"]
    by_hand = []
    for key, slot, action in macro_slots(shared):
        name = text(action.get("name"))
        if text(action.get("type")) == "Geral" and name != "Duty Finder":
            lines.append(f'/chotbar general "{name}" {SHARED_SET} {slot}')
        else:
            side, button = key.split("_")
            trigger = SHARED_TRIGGERS[0] if side == "LT" else SHARED_TRIGGERS[1]
            by_hand.append((f"{trigger}+{DPAD.get(button, button)}", name))
    return lines, by_hand


def macro_card(title: str, lines: list[str], note: str = "", heading: str = "h3") -> str:
    # o destaque dos nomes é só visual: o texto copiado é exatamente o das linhas
    code = re.sub(r'"([^"\n]*)"', r'"<b>\1</b>"',
                  html.escape("\n".join(lines), quote=False))
    footer = f'<p class="macro-note">{esc(note)}</p>' if note else ""
    return (f'<li class="macro"><header><{heading} class="macro-title">{title}</{heading}>'
            f'<button type="button" class="copy"><span class="copy-label">Copiar</span>'
            f'<span class="sr"> {title}</span></button></header>'
            f'<pre tabindex="0"><code translate="no">{code}</code></pre>{footer}</li>')


def macro_blocks(lines: list[str]) -> str:
    chunks = [lines[i:i + MACRO_LINES] for i in range(0, len(lines), MACRO_LINES)]
    cards = "".join(macro_card(f"Macro {number}/{len(chunks)}", chunk)
                    for number, chunk in enumerate(chunks, 1))
    return f'<ol class="macros">{cards}</ol>'


def menu_section(menu: dict) -> tuple[str, list[tuple[str, str]]]:
    """Seção "Menu de barras normais" e as entradas (âncora, título) das barras."""
    bars = dicts(menu.get("barras"))
    macros = dicts(menu.get("macros"))
    if not (bars or macros or strings(menu.get("passos"))):
        return "", []
    title = esc(menu.get("titulo")) or "Menu de barras normais"
    out = [f'<div class="section-head"><h2 id="h-menu-barras">{title}</h2></div>']
    intro = paragraphs(menu.get("intro"))
    if intro:
        out.append(f'<div class="prose">{intro}</div>')
    steps = strings(menu.get("passos"))
    if steps:
        out.append(steps_list([esc(step) for step in steps], "stack"))
    if bars:
        rows = "".join(
            f'<tr><td>{esc(b.get("numero"))}</td><td>{esc(b.get("nome"))}</td>'
            f'<td>{esc(b.get("conteudo"))}</td></tr>' for b in bars)
        out.append('<div class="table-wrap menu-table"><table><thead><tr><th scope="col">Barra</th>'
                   '<th scope="col">Nome</th><th scope="col">Conteúdo</th></tr></thead>'
                   f"<tbody>{rows}</tbody></table></div>")
    # grupos na ordem da tabela; barras que só aparecem nos macros vêm depois
    order = [text(b.get("numero")) for b in bars]
    order += [n for n in dict.fromkeys(text(m.get("barra")) for m in macros) if n not in order]
    names = {text(b.get("numero")): text(b.get("nome")) for b in bars}
    entries = []
    for number in order:
        cards = "".join(
            macro_card(f'Barra {esc(number)} · {esc(m.get("nome"))}', strings(m.get("linhas")),
                       text(m.get("nota")), "h4")
            for m in macros if text(m.get("barra")) == number and strings(m.get("linhas")))
        if not cards:
            continue
        ident = f"menu-barra-{re.sub(r'[^0-9A-Za-z-]', '', number)}"
        label = f"Barra {esc(number)}" + (f": {esc(names[number])}" if names.get(number) else "")
        entries.append((ident, label))
        out.append(f'<div class="menu-group" id="{ident}"><h3>{label}</h3>'
                   f'<ol class="macros">{cards}</ol></div>')
    notes = "".join(f"<li>{esc(n)}</li>" for n in strings(menu.get("notas")))
    if notes:
        out.append(f'<ul class="notes menu-notes">{notes}</ul>')
    return (f'<section class="section" id="menu-barras" aria-labelledby="h-menu-barras">'
            f'{"".join(out)}</section>'), entries


def job_macros(job: dict, levels: list[int] | None) -> str:
    def draw(level, attrs):
        lines, placed, missing = job_macro(job, level)
        if missing:
            verb = "botão ficou" if missing == 1 else "botões ficaram"
            count = (f"<b>{missing}</b> {verb} de fora no nível {level} (ainda não aprendidos); "
                     f"{placed} entram.")
        else:
            count = f"Nível {level}: todos os <b>{placed}</b> botões entram, nenhum fica de fora."
        return (f'<div class="macro-set" {attrs}><p class="macro-count">{count}</p>'
                f"{macro_blocks(lines)}</div>")

    return by_level(levels, draw) if levels else draw(MAX_LEVEL, "")


def steps_list(items: list[str], extra: str = "") -> str:
    return f'<ol class="how-to {extra}">{"".join(f"<li>{item}</li>" for item in items)}</ol>'


def job_macro_section(job: dict, levels: list[int] | None) -> str:
    job_id = esc(job.get("id"))
    how = steps_list([
        'O cliente do jogo precisa estar <b>em inglês</b>.',
        "Saia de combate e fique em uma área PvE.",
        "Abra <b>User Macros</b>, cole cada bloco em uma macro e execute em ordem.",
        f"O primeiro bloco <b>apaga os Sets 1, 2 e 5 atuais</b> do {job_id} "
        "(barra principal, toque duplo e barra do plugin).",
        "Rode de novo quando subir de nível. Abaixo de 100, ações ainda não aprendidas ficam de "
        "fora, e versões antigas sobem sozinhas no jogo quando você aprende a melhoria.",
    ])
    shared = ('<p class="macro-shared">Para o Hold, falta o Set 3. Rode uma vez, em qualquer job: '
              '<a href="#macros-compartilhado">macro do Set 3 compartilhado</a>.</p>')
    return f"{how}{job_macros(job, levels)}{shared}"


def shared_macro_section(shared: dict) -> str:
    lines, by_hand = shared_macro(shared)
    how = steps_list([
        'O cliente do jogo precisa estar <b>em inglês</b>.',
        "Saia de combate e fique em uma área PvE.",
        "Abra <b>User Macros</b>, cole o bloco em uma macro e execute.",
        "Rode <b>uma vez, em qualquer job</b>: o Set 3 passa a ser compartilhado entre todos.",
    ])
    warning = ""
    if by_hand:
        items = " ".join(f'<span class="by-hand"><span lang="en">{esc(name)}</span> em {chip(button)}</span>'
                         for button, name in by_hand)
        warning = ('<p class="macro-warning"><b>Arraste à mão:</b> o jogo não aceita menus por '
                   f"comando. {items}</p>")
    return f'{how}{warning}<div class="macro-set">{macro_blocks(lines)}</div>'


def foldable(key: str, heading: str, body: str, closed: bool = False, summary_class: str = "") -> str:
    """Trecho recolhível. Sai aberto no HTML (sem JavaScript tudo fica visível);
    o app.js fecha os marcados como fechados por padrão e lembra a escolha."""
    default = ' data-default="closed"' if closed else ""
    cls = f' class="{summary_class}"' if summary_class else ""
    return (f'<details class="fold" data-fold="{key}"{default} open><summary{cls}>{heading}'
            f'<span class="fold-hint" aria-hidden="true"></span></summary>{body}</details>')


def toc(entries: list[tuple], label: str) -> str:
    """Índice da página. entries: [(âncora, título, [(âncora, título)], classe)]."""
    def link(anchor, title):
        return f'<a href="#{anchor}">{title}</a>'

    def child(anchor, title, cls=""):
        attr = f' class="{cls}"' if cls else ""
        return f"<li{attr}>{link(anchor, title)}</li>"

    items = []
    for anchor, title, children, cls in entries:
        sub = "".join(child(*entry) for entry in children)
        attr = f' class="{cls}"' if cls else ""
        items.append(f"<li{attr}>{link(anchor, title)}" + (f"<ol>{sub}</ol>" if sub else "") + "</li>")
    return (f'<nav class="toc" aria-label="{label}"><p class="toc-title">Nesta página</p>'
            f'<ol class="toc-list">{"".join(items)}</ol>'
            '<label class="shortcuts"><input type="checkbox" class="shortcuts-toggle" checked> '
            "Teclas 0–5 trocam de página</label></nav>")


def block(title: str, body: str, extra: str = "", ident: str = "",
          fold: str = "", closed: bool = False) -> str:
    attr = f' id="{ident}"' if ident else ""
    inner = (foldable(fold, f"<h3>{title}</h3>", body, closed)
             if fold else f"<h3>{title}</h3>{body}")
    return f'<article class="block {extra}"{attr}>{inner}</article>'


def sources(items, ident: str = "") -> str:
    entries = []
    for source in strings(items):
        escaped = html.escape(source, quote=True)
        linked = re.sub(
            r"https?://[^\s<>&]+(?:&amp;[^\s<>&]+)*",
            lambda m: (f'<a href="{m.group(0).rstrip(".,;)")}" rel="noreferrer noopener" target="_blank">'
                       f'{m.group(0).rstrip(".,;)")}</a>{m.group(0)[len(m.group(0).rstrip(".,;)")):]}'),
            escaped)
        entries.append(f"<li>{linked}</li>")
    if not entries:
        return ""
    attr = f' id="{ident}"' if ident else ""
    return (f'<details class="sources"{attr}><summary>Fontes ({len(entries)})</summary>'
            f'<ul>{"".join(entries)}</ul></details>')


# ---------------------------------------------------------------- painéis

def job_panel(page: Page, job: dict, shared: dict, guide: dict, is_mock: bool) -> str:
    job_id = text(job.get("id"))
    safe_id = esc(job_id)
    role = text(job.get("role"))
    lookups = {mode: Lookup(job, shared, mode) for mode in MODE_SETS}
    brackets = job_brackets(job)
    levels = brackets if any("lvl" in a for mode in MODE_SETS
                             for _, a in job_slots(job, mode)) else None
    entries = level_entries(job_id, guide, brackets)
    render = Guide(page, lookups, job_id, levels, bool(entries))

    manual: set[str] = set()
    for item in dicts(obj(guide.get("plugin_on")).get("manuais")):
        name = text(item.get("acao"))
        if name:
            found = lookups["on"].find(name)
            manual.update(norm(text(action.get("name"))) for _, action in found)

    sets = obj(job.get("sets"))
    bars = ""
    # Set 5 e Set 1 ocupam o mesmo lugar: um para cada modo do plugin
    for set_name, mode, twin in (("plugin", "on", "principal"),
                                 ("principal", "off", "plugin"), ("duplo", "", "")):
        title, hint, triggers = SETS[set_name]
        # as marcas "M" só fazem sentido nas barras usadas com o plugin
        marks = manual if set_name in MODE_SETS["on"] else set()
        bars += bar_card(page, title, hint, obj(sets.get(set_name)), triggers, marks, levels,
                         ident=f"{safe_id}-barra-{set_name}", mode=mode,
                         twin=f"{safe_id}-barra-{twin}" if twin else "")
    legend = LEGEND.format(manual=LEGEND_MANUAL if manual else "",
                           levels=LEGEND_LEVELS if levels else "")
    cut = strings(job.get("cut"))
    cut_note = ""
    if cut:
        names = ", ".join(f'<span lang="en">{esc(c)}</span>' for c in cut)
        cut_note = f'<p class="cut">Ficaram fora das barras: {names}.</p>'

    on = render.plugin_on(guide.get("plugin_on"))
    off = render.plugin_off(guide.get("plugin_off"))
    transforms = render.transforms(guide.get("transformacoes"))
    beginner = render.beginner(guide.get("iniciante"))
    combo_title, combo = render.combo(guide.get("modo_combo"))
    bands = levels_section(page, render, job, entries, brackets)
    picker = control_bar(job, levels)

    def folding_section(anchor, title, content, closed=False, mode=""):
        heading = f'<h2 id="{safe_id}-h-{anchor}">{title}</h2>'
        return (f'<section class="section {mode}" id="{safe_id}-{anchor}" '
                f'aria-labelledby="{safe_id}-h-{anchor}">'
                f'{foldable(anchor, heading, content, closed, "section-head")}</section>')

    index = []  # entradas do índice lateral
    # o seletor é filho direto do conteúdo para ficar fixo na aba inteira
    body = [picker]
    if beginner:
        index.append((f"{safe_id}-iniciante", "Iniciante", [], ""))
        body.append(folding_section("iniciante", "Guia para iniciantes",
                                    f'<div class="beginner">{beginner}</div>'))
    index.append((f"{safe_id}-barras", "Barras",
                  [(f"{safe_id}-barra-{name}", SETS[name][0], cls) for name, cls in
                   (("plugin", "only-on"), ("principal", "only-off"), ("duplo", ""))]
                  + [(f"{safe_id}-hold", "Hold")], ""))
    body.append(
        f'<section class="section" id="{safe_id}-barras" aria-labelledby="{safe_id}-h-barras">'
        f'<div class="section-head"><h2 id="{safe_id}-h-barras">Barras</h2>{legend}</div>'
        f'{bars}{mini_hold(page, shared, safe_id + "-hold")}{cut_note}</section>')
    index.append((f"{safe_id}-macros", "Macros", [], ""))
    body.append(
        f'<section class="section" id="{safe_id}-macros" aria-labelledby="{safe_id}-h-macros">'
        f'<div class="section-head"><h2 id="{safe_id}-h-macros">Aplicar no jogo (macros)</h2></div>'
        f"{job_macro_section(job, levels)}</section>")
    # o que só aparece com o plugin ligado ou desligado
    modes = {"ligado": "only-on", "sem": "only-off", "cura": "only-off"}
    for anchor, title, short, content, wrapper in (
            ("ligado", "Com o plugin ligado", "Com o plugin", on, "blocks"),
            ("combo", combo_title, combo_title, combo, "blocks"),
            ("sem", "Sem o plugin", "Sem o plugin", off, "blocks"),
            ("niveis", "Níveis mais baixos", "Níveis mais baixos", bands, ""),
            ("transformacoes", "Transformações de botões", "Transformações", transforms, "")):
        if not content:
            continue
        mode = modes.get(anchor, "")
        index.append((f"{safe_id}-{anchor}", short, render.toc.get(anchor, []), mode))
        if anchor in ("niveis", "transformacoes"):
            body.append(folding_section(anchor, title, content,
                                        closed=anchor == "transformacoes"))
            continue
        inner = f'<div class="{wrapper}">{content}</div>' if wrapper else content
        if anchor in ("sem", "combo"):
            inner = render.level_notice() + inner
        body.append(
            f'<section class="section {mode}" id="{safe_id}-{anchor}" '
            f'aria-labelledby="{safe_id}-h-{anchor}">'
            f'<div class="section-head"><h2 id="{safe_id}-h-{anchor}">{title}</h2></div>{inner}</section>')
    if not (beginner or on or combo or off or bands or transforms):
        body.append('<p class="pending">O texto do guia deste job ainda não foi escrito. '
                    "As barras acima já estão completas.</p>")
    references = sources(guide.get("fontes"), f"{safe_id}-fontes")
    if references:
        index.append((f"{safe_id}-fontes", "Fontes", [], ""))
    body.append(references)

    summary = text(guide.get("resumo"))
    mock = ('<p class="mock-flag">Dados de teste (mock). Gere sem <code>--mock</code> '
            "para a versão final.</p>") if is_mock else ""
    return (
        f'<section class="panel job role-{esc(role)}" id="p-{safe_id}" data-panel="{safe_id}" '
        f'aria-labelledby="h-{safe_id}">'
        f'{toc(index, "Seções de " + safe_id)}<div class="content">'
        f'<header class="hero"><span class="hero-abbr" aria-hidden="true">{safe_id}</span>'
        f'<p class="role-tag">{esc(ROLES.get(role, role))}</p>'
        f'<h1 id="h-{safe_id}"><span lang="en">{esc(job.get("name"))}</span> <small>{safe_id}</small></h1>'
        + (f'<p class="summary">{esc(summary)}</p>' if summary else "")
        + mock
        + "</header>"
        + "".join(body)
        + "</div></section>")


def setup_panel(page: Page, setup: dict, shared: dict) -> str:
    sections = []
    cards = []
    for number, section in enumerate(dicts(setup.get("secoes")), 1):
        items = "".join(f"<li>{esc(i)}</li>" for i in strings(section.get("itens")))
        tone = " avoid" if norm(text(section.get("titulo"))) == "evite" else ""
        cards.append((f"config-{number}", esc(section.get("titulo"))))
        sections.append(f'<article class="block setup-card{tone}" id="config-{number}">'
                        f'<h2>{esc(section.get("titulo"))}</h2>'
                        f"<ul>{items}</ul></article>")
    rows = "".join(
        f'<tr><td>{chip(r.get("btn"))}</td><td>{esc(r.get("funcao"))}</td></tr>'
        for r in dicts(setup.get("padrao")))
    table = ""
    if rows:
        table = ('<section class="section" id="padrao"><div class="section-head"><h2>Padrão comum</h2>'
                 "<p>O mesmo botão faz o mesmo tipo de coisa em todos os jobs.</p></div>"
                 '<div class="table-wrap"><table class="pattern"><thead><tr><th scope="col">Botão</th>'
                 f'<th scope="col">Função</th></tr></thead><tbody>{rows}</tbody></table></div></section>')
    notes = "".join(f"<li>{esc(n)}</li>" for n in strings(setup.get("notas")))
    notes_html = (f'<section class="section" id="notas"><div class="section-head"><h2>Notas</h2></div>'
                  f'<ul class="notes">{notes}</ul></section>') if notes else ""
    hold = ('<section class="section" id="hold"><div class="section-head"><h2>Hold compartilhado</h2>'
            "<p>Aperte um gatilho e depois o outro, mantendo os dois. "
            "A ordem escolhe a metade.</p></div>"
            f'{bar_card(page, "Ações globais", "LT→RT à esquerda, RT→LT à direita", shared, SHARED_TRIGGERS, set())}'
            "</section>")
    macros = ('<section class="section" id="macros-compartilhado" aria-labelledby="h-macros-compartilhado">'
              '<div class="section-head"><h2 id="h-macros-compartilhado">Aplicar no jogo (macro do Set 3)</h2>'
              "<p>Coloca as ações globais no Hold compartilhado.</p></div>"
              f"{shared_macro_section(shared)}</section>")
    title = esc(setup.get("titulo")) or "Configuração"
    intro = text(setup.get("intro"))
    mode = obj(setup.get("modo_plugin"))
    mode_text = "".join(f"<p>{esc(t)}</p>" for t in strings(mode.get("texto")))
    mode_card = ""
    if mode_text:
        mode_title = esc(mode.get("titulo")) or "Barra do plugin"
        mode_card = (f'<article class="block mode-card" id="modo-plugin"><h2>{mode_title}</h2>'
                     f'<div class="prose">{mode_text}</div></article>')
    menu, menu_entries = menu_section(obj(setup.get("menu")))
    index = []
    if mode_card:
        index.append(("modo-plugin", "Barra do plugin", [], ""))
    if cards:
        index.append(("ajustes", "Ajustes", cards, ""))
    if table:
        index.append(("padrao", "Padrão comum", [], ""))
    index += [("hold", "Hold compartilhado", [], ""),
              ("macros-compartilhado", "Macro do Set 3", [], "")]
    if menu:
        index.append(("menu-barras", "Menu de barras", menu_entries, ""))
    if notes_html:
        index.append(("notas", "Notas", [], ""))
    return (f'<section class="panel setup" id="p-config" data-panel="config" aria-labelledby="h-config">'
            f'{toc(index, "Seções da configuração")}<div class="content">'
            f'<header class="hero"><p class="role-tag">Antes de começar</p><h1 id="h-config">{title}</h1>'
            + (f'<p class="summary">{esc(intro)}</p>' if intro else "")
            + "</header>"
            f'{mode_card}<div class="setup-grid" id="ajustes">{"".join(sections)}</div>'
            f"{table}{hold}{macros}{menu}{notes_html}</div></section>")


def tabs(jobs: list[dict]) -> str:
    out = ['<a class="tab setup-tab" href="#config" data-tab="config"><b>Config<span class="rest">uração</span></b></a>']
    for job in jobs:
        job_id = esc(job.get("id"))
        out.append(f'<a class="tab role-{esc(job.get("role"))}" href="#{job_id}" data-tab="{job_id}">'
                   f'<b>{job_id}</b><span lang="en">{esc(job.get("name"))}</span></a>')
    return "".join(out)


# ---------------------------------------------------------------- build

def load_guides(job_ids: list[str], use_mock: bool) -> dict[str, tuple[dict, bool]]:
    guides: dict[str, tuple[dict, bool]] = {}
    for job_id in job_ids:
        path = GUIDES / f"{job_id}.json"
        if path.is_file():
            data = load_json(path)
            if not isinstance(data, dict):
                sys.exit(f"ERRO: {path} precisa ser um objeto JSON")
            if text(data.get("job")) not in ("", job_id):
                warn(f"{path.name}: campo 'job' é {data.get('job')!r}, esperado {job_id!r}")
            guides[job_id] = (data, False)
    if use_mock:
        mocks = sorted(GUIDES.glob("_*.json"))
        if not mocks:
            warn("--mock passado, mas não há data/guides/_*.json")
        for path in mocks:
            data = obj(load_json(path))
            job_id = text(data.get("job"))
            if job_id in job_ids:
                guides[job_id] = (data, True)
            else:
                warn(f"{path.name}: campo 'job' não corresponde a nenhum job: {job_id!r}")
    for job_id in job_ids:
        if job_id not in guides:
            warn(f"{job_id}: sem guia em data/guides/{job_id}.json (só as barras serão exibidas)")
    return guides


def main() -> None:
    parser = argparse.ArgumentParser(description="Gera guia-xhb.html")
    parser.add_argument("--mock", action="store_true",
                        help="aplica os arquivos data/guides/_*.json (para testes)")
    args = parser.parse_args()

    layout = obj(load_json(DATA / "layout.json"))
    setup = obj(load_json(DATA / "setup.json"))
    jobs = dicts(layout.get("jobs"))
    shared = obj(layout.get("shared"))
    guides = load_guides([text(j.get("id")) for j in jobs], args.mock)

    page = Page()
    panels = [setup_panel(page, setup, shared)]
    for job in jobs:
        guide, is_mock = guides.get(text(job.get("id")), ({}, False))
        panels.append(job_panel(page, job, shared, guide, is_mock))

    css = (TEMPLATE / "style.css").read_text(encoding="utf-8")
    js = (TEMPLATE / "app.js").read_text(encoding="utf-8")
    document = (TEMPLATE / "page.html").read_text(encoding="utf-8")
    tips = json.dumps(page.tips, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    values = {
        "CSS": css,
        "ICONS": page.icons.css(),
        "TABS": tabs(jobs),
        "PANELS": "\n".join(panels),
        "TIPS": tips,
        "JS": js,
    }
    # substituição em uma única passada: conteúdo inserido não é reprocessado
    document = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], document)
    OUTPUT.write_text(document, encoding="utf-8")

    for message in warnings:
        print(f"aviso: {message}", file=sys.stderr)
    with_guide = ", ".join(f"{k}{' (mock)' if m else ''}" for k, (_, m) in guides.items()) or "nenhum"
    print(f"OK: {OUTPUT.name} ({OUTPUT.stat().st_size / 1024:.0f} KB), "
          f"{len(page.icons.rules)} ícones, guias: {with_guide}, {len(warnings)} aviso(s)")


if __name__ == "__main__":
    main()
