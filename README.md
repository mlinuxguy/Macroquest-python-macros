# Macroquest python macros

Python macros for the [Hailstone](https://github.com/mlinuxguy/hailstone-client)
client, written against the `mq` module provided by its `MQ2Python` plugin
(MQ2Python style). The macros are ported from the E3Next Lua macros.

## Install

Copy the `.py` files into `H:\hailstone\scripts\python\`, then in game:

```
/plugin load MQ2Python
/python run <name>
```

`Fish.macpy` and `TurboLoot.macpy` are included unchanged as `.py` files
(`Fish.py`, `TurboLoot.py`); they are the already-ported originals.

## Macros

| Script | Run as | Notes |
| --- | --- | --- |
| `alctol.py` | `/python run alctol [merchant] [booze] [max skill]` | Train Alcohol Tolerance to the cap by buying and drinking. Target the merchant first. |
| `ClickyList.py` | `/python run ClickyList` | Port of E3Next `ClickyList/init.lua`: ImGui window listing clicky items with spell, recast, timer, min level and location; click to inspect. Needs the HSPython build with `import imgui` bindings. |
| `clue.py` | `/python run clue` | Port of E3Next `clue/init.lua`: Project Lazarus "Clue" solo mission tracker ImGui window - tracks the Who/Where/What clues from chat and ground spawns, suspect/location NPC visits, floor picker and travel/talk buttons. Needs the HSPython build with the `columns`/`combo`/`push_item_width` imgui bindings. |
| `combine.py` | `/python run combine` | Clicks Combine in the open TradeskillWnd repeatedly, keeping products (destroys junk IDs). Stops when components run out. |
| `combine-destroy.py` | `/python run combine-destroy` | Same, but destroys every product. |
| `giveitems.py` | `/python run giveitems ...` | Give Tradeskill/Collectible/listed items to a targeted PC or NPC, or `/autobank` them. Reads `giveitems.ini`; run with `help` for flags. |
| `lcoin.py` | `/python run lcoin` | Port of E3Next `lcoin/init.lua`: uses every Lucky Coin on Project Lazarus and stows the prizes. Refuses other servers, aborts on a busy cursor or too few free slots. |
| `practice.py` | `/python run practice [gem] [target]` | Practice a spell skill on a target, medding/clarity as needed. |
| `scribe.py` | `/python run scribe [min lvl] [max lvl]` | Buy unknown spells/tomes from an open merchant and scribe from bags. |
| `Fish.py` | `/python run Fish` | Original `.macpy` port. |
| `TurboLoot.py` | `/python run TurboLoot` | Original `.macpy` port. |

## Notes

These target Hailstone's `mq` API: `mq.echo`, `mq.cmd`, `mq.parse`, `mq.delay`,
`mq.doevents`, `mq.register_event`, `mq.get_args`, `mq.stopping` and `mq.exit`.
Where the Lua macro depended on MacroQuest features Hailstone does not expose
to Python yet (for example script-driven `/notify` on every window, or custom
`/giveitem` binds), the port uses the equivalent client command and documents
it in the script's docstring.

`practice.py`, `scribe.py` and `giveitems.py` are best-effort ports of large
Lua macros: if a window notification name or TLO differs in Hailstone, the
script may need a small adjustment; the relevant lines are commented with the
original macro's names.
