"""Gera os comandos /chotbar que aplicam as barras do guia no jogo.

Saídas:
  ~/Documents/SND/XHB_Setup.lua          script para Something Need Doing 15+ (job atual ou lista de gearsets)
  macros/<JOB>.txt e macros/Compartilhado.txt  macros nativas (15 linhas cada), nomes do nível 100
  macros/Menu.txt                        macros do menu de barras normais (data/setup.json → "menu")

Uso: python3 make_macros.py
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).parent
SND_OUT = pathlib.Path.home() / "Documents" / "SND" / "XHB_Setup.lua"
MACRO_DIR = ROOT / "macros"

# Slot do layout -> nome de slot do /chotbar (L/R gatilho, D = D-pad, A = botões de face)
SLOT = {
    "X": "AL", "Y": "AU", "B": "AR", "A": "AD",
    "L": "DL", "U": "DU", "R": "DR", "D": "DD",
}
JOB_IDS = {"WHM": 24, "SCH": 28, "SMN": 27, "PLD": 19, "DNC": 38}
SETS = {"principal": 1, "duplo": 2, "plugin": 5}
SHARED_SET = 3
ORDER = ["X", "Y", "B", "A", "U", "R", "D", "L"]


def game_slot(key):
    side, button = key.split("_")
    return ("L" if side == "LT" else "R") + SLOT[button]


def sort_key(item):
    key = item[0]
    side, button = key.split("_")
    return (side, ORDER.index(button))


def lua_str(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


layout = json.loads((ROOT / "data/layout.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------- dados por job
jobs = []
for job in layout["jobs"]:
    entries = []
    for set_name, set_no in SETS.items():
        for key, info in sorted(job["sets"][set_name].items(), key=sort_key):
            versions = info.get("versions") or [{"lvl": info.get("lvl", 1), "name": info["name"]}]
            entries.append((set_no, game_slot(key), [(v["lvl"], v["name"]) for v in versions]))
    jobs.append((job["id"], JOB_IDS[job["id"]], entries))

shared = []
skipped_shared = []
for key, info in sorted(layout["shared"].items(), key=sort_key):
    if info["type"] == "Geral" and info["name"] != "Duty Finder":
        shared.append((game_slot(key), info["name"]))
    else:
        skipped_shared.append(info["name"])

# ---------------------------------------------------------------- macros nativas
MACRO_DIR.mkdir(exist_ok=True)


def write_macros(path, title, lines, notes):
    chunks = [lines[i:i + 15] for i in range(0, len(lines), 15)]
    out = [f"# {title}", "# Cole cada bloco em uma macro do jogo (User Macros) e execute em ordem.", *notes, ""]
    for n, chunk in enumerate(chunks, 1):
        out.append(f"===== Macro {n}/{len(chunks)} =====")
        out.extend(chunk)
        out.append("")
    path.write_text("\n".join(out), encoding="utf-8")


for abbr, _, entries in jobs:
    lines = [f"/chotbar share {n} off" for n in SETS.values()] + [f"/chotbar remove {n} all" for n in SETS.values()]
    lines += [f'/chotbar set "{versions[-1][1]}" {set_no} {slot}' for set_no, slot, versions in entries]
    write_macros(MACRO_DIR / f"{abbr}.txt", f"{abbr}: Sets 1, 2 e 5 (rode no {abbr}, nível 100)", lines,
                 ["# Os comandos de remove apagam os Sets 1, 2 e 5 atuais deste job.",
                  "# Set 1 = barra principal (sem plugin), Set 2 = toque duplo, Set 5 = barra do plugin."])

shared_lines = [f"/chotbar share {SHARED_SET} on"]
shared_lines += [f'/chotbar general "{name}" {SHARED_SET} {slot}' for slot, name in shared]
write_macros(MACRO_DIR / "Compartilhado.txt", "Set 3 compartilhado (Hold) — basta rodar uma vez, em qualquer job",
             shared_lines, [f"# Arraste à mão (o jogo não aceita menus por comando): {', '.join(skipped_shared)} em RT→LT + A."])

menu = json.loads((ROOT / "data/setup.json").read_text(encoding="utf-8")).get("menu") or {}
menu_out = ["# Menu de barras normais: um macro por bloco (não rode em sequência).",
            "# Crie cada um em User Macros e arraste para a barra indicada.", ""]
for item in menu.get("macros", []):
    menu_out.append(f"===== Barra {item['barra']}: {item['nome']} =====")
    menu_out.extend(item["linhas"])
    menu_out.append("")
if menu.get("macros"):
    (MACRO_DIR / "Menu.txt").write_text("\n".join(menu_out), encoding="utf-8")

# ---------------------------------------------------------------- script SND
job_rows = []
for abbr, job_id, entries in jobs:
    slots = ",\n".join(
        "        {" + f"{set_no}, {lua_str(slot)}, " + "{" + ", ".join("{" + f"{lvl}, {lua_str(name)}" + "}" for lvl, name in versions) + "}}"
        for set_no, slot, versions in entries)
    job_rows.append(f"    [{job_id}] = {{ abbr = {lua_str(abbr)}, slots = {{\n{slots}\n    }} }}")
shared_rows = ",\n".join("    {" + f"{lua_str(slot)}, {lua_str(name)}" + "}" for slot, name in shared)

lua = f'''--[=====[
[[SND Metadata]]
author: "Gerado por ~/Documents/ffxiv-xhb/make_macros.py"
version: 1.0.0
description: |
  Aplica as barras de controle do guia (cross hotbar) com o comando /chotbar do jogo.
  Jobs: WHM, SCH, SMN, PLD, DNC. Set 1 = barra principal, Set 2 = toque duplo, Set 3 = Hold compartilhado, Set 5 = barra do plugin.
  Use fora de combate. Em nível baixo, cada botão recebe a versão que você já tem (ex.: Stone IV no 70).
  O cliente do jogo precisa estar em inglês (os nomes das ações são em inglês).
configs:
  ClearJobBars:
    description: Apaga os Sets 1, 2 e 5 do job antes de aplicar (recomendado, evita sobras de layouts antigos).
    default: true
  SetupShared:
    description: Marca o Set 3 como compartilhado e coloca Sprint, Limit Break, Duty Actions, montaria, Teleport e Return.
    default: true
  Gearsets:
    description: Opcional. Números de gearset para aplicar em sequência, por exemplo 3,5,8. Vazio = só o job atual.
    default: ""
[[End Metadata]]
--]=====]

local function Setting(name, default)
    local ok, value = pcall(Config.Get, name, default)
    if not ok or value == nil then return default end
    if type(default) == "boolean" then return value == true or tostring(value):lower() == "true" end
    return tostring(value)
end

local CFG = {{
    clear    = Setting("ClearJobBars", true),
    shared   = Setting("SetupShared", true),
    gearsets = Setting("Gearsets", ""),
}}

local function Wait(seconds) yield("/wait " .. string.format("%.2f", seconds)) end
local function Say(text)
    text = tostring(text):gsub("[%c<>]+", " "):sub(1, 400)
    yield("/echo [XHB] " .. text)
end
local function Cmd(text)
    yield(text)
    Wait(0.1)
end
local function InCombat() return Svc.Condition[26] == true end

-- {{set, slot, {{{{nível, nome}}, ...}}}}: o script usa a versão mais alta que o nível atual permite.
local JOBS = {{
{",\n".join(job_rows)}
}}

local SHARED = {{
{shared_rows}
}}

local function ApplyJob()
    local job = JOBS[Player.Job.Id]
    if job == nil then
        Say(Player.Job.Name .. " não está no guia (WHM, SCH, SMN, PLD, DNC). Pulando.")
        return
    end
    local level = Player.Job.Level
    for _, set in ipairs({{1, 2, 5}}) do
        Cmd("/chotbar share " .. set .. " off")
        if CFG.clear then Cmd("/chotbar remove " .. set .. " all") end
    end
    local applied, missing = 0, {{}}
    for _, entry in ipairs(job.slots) do
        local name = nil
        for _, version in ipairs(entry[3]) do
            if version[1] <= level then name = version[2] end
        end
        if name ~= nil then
            Cmd(string.format('/chotbar set "%s" %d %s', name, entry[1], entry[2]))
            applied = applied + 1
        else
            local final = entry[3][#entry[3]]
            table.insert(missing, final[2] .. " (Lv " .. entry[3][1][1] .. ")")
        end
    end
    Say(string.format("%s nível %d: %d botões aplicados nos Sets 1, 2 e 5.", job.abbr, level, applied))
    if #missing > 0 then
        Say("Ainda não aprendidas, rode de novo quando subir: " .. table.concat(missing, ", "))
    end
end

local function ApplyShared()
    Cmd("/chotbar share {SHARED_SET} on")
    for _, entry in ipairs(SHARED) do
        Cmd(string.format('/chotbar general "%s" {SHARED_SET} %s', entry[2], entry[1]))
    end
    Say("Set {SHARED_SET} compartilhado pronto. Arraste o Duty Finder à mão para RT→LT + A (o jogo não aceita menus por comando).")
end

local function Main()
    if not Player.Available then
        Say("Entre com um personagem primeiro.")
        return
    end
    if InCombat() then
        Say("Saia de combate e rode de novo.")
        return
    end

    local sets = {{}}
    for number in CFG.gearsets:gmatch("%d+") do table.insert(sets, number) end
    if #sets == 0 then
        ApplyJob()
    else
        for _, number in ipairs(sets) do
            yield("/gearset change " .. number)
            Wait(3)
            local tries = 0
            while not Player.Available and tries < 20 do Wait(0.5); tries = tries + 1 end
            Say("Gearset " .. number .. ": " .. Player.Job.Name)
            ApplyJob()
        end
    end
    if CFG.shared then ApplyShared() end
    Say("Lembrete: Hold (LT→RT/RT→LT = Set 3) e toque duplo (WXHB = Set 2) se configuram em Character Configuration → Hotbar Settings → Custom.")
end

Main()
'''

SND_OUT.write_text(lua, encoding="utf-8")
print("ok:", SND_OUT)
for p in sorted(MACRO_DIR.iterdir()):
    print("ok:", p)
