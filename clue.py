"""Clue.py - Project Lazarus solo mission "Clue" tracker.

Port of the E3Next Lua script H:/Top/E3Next/lua/clue/init.lua.

    /python run clue

Draws the Clue window: the three murder clues (Who, Where, What), the
suspects and location-clue NPCs talked to so far, a floor picker, buttons to
walk to or hail the NPCs/Elias/the drakes, and the ground-spawn / weapon-mob
list.  Chat lines from Elias, Tranquility, the suspects and the drakes are
tracked by chat events.

How the port differs from the Lua script:
  * the window is drawn by the plugin's `imgui` module from a draw callback
    registered with mq.imgui.init(); the callback runs on the client's UI
    thread, so it only draws the snapshot the script thread publishes and
    never calls the game itself.  Buttons queue requests the script thread
    runs between ticks with mq calls;
  * chat events are one mq.register_event('clue_chat', 'chat', '*', ...)
    handler that matches the original MacroQuest event patterns (with #1#
    and #*# wildcards) in the original registration order;
  * `mq.TLO` calls are mq.parse() of the same TLO expressions;
  * MacroQuest's `/multiline ; ...` is split into separate mq.cmd() calls,
    and `/mqt <name>` (not a Hailstone command) becomes `/target <name>`;
  * `/itemtarget`/`${ItemTarget}` and `/nav item click` are kept as written,
    but Hailstone does not implement item targeting yet, so the ground-spawn
    detection and "Nav To Groundspawn" path do nothing until it does.
"""
import re

import imgui
import mq

# ---------------------------------------------------------------- constants

VISITED_LOCATION_NPCS = {
    "Commander Roland Grimblade": False,
    "Alira Duskveil": False,
    "Liriel Mooncrest": False,
    "Thaddeus Ironspoon": False,
}
VISITED_SUSPECTS = {
    "The Librarian": False,
    "Angry Chef": False,
    "Ahhotep": False,
    "Daman The Bride": False,
    "Disordered Spirit": False,
    "Svartmane The Advisor": False,
}
WEAPONS = ("Candlestick", "Dagger", "Crossbow", "Flaming Mace", "Rope", "Battle Axe")
LOCATIONS = {
    7: "Entry", "Entry": 7,
    1: "Library", "Library": 1,
    2: "Dining Hall", "Dining Hall": 2,
    3: "Maze", "Maze": 3,
    4: "Wedding Hall", "Wedding Hall": 4,
    5: "Dragon Terrace", "Dragon Terrace": 5,
    6: "Penthouse", "Penthouse": 6,
}
LOCATION_ORDER = ["Library", "Dining Hall", "Maze", "Wedding Hall", "Dragon Terrace", "Penthouse", "Entry"]
LOCATION_CLUES = ("Broken Staff", "Burned Diary", "Crushed Amulet", "Torn Robe")
ELIAS_SPAWNS = {
    "Entry": "Elias the Ghost Hunter",
    "Library": "Elias in the Library",
    "Dining Hall": "Elias in the Dining Hall",
    "Maze": "Elias in the Maze",
    "Wedding Hall": "Elias in the Wedding Hall",
    "Dragon Terrace": "Elias in the Dragon Terrace",
    "Penthouse": "Elias in the Penthouse",
}
SUSPECTS_BY_LOC = {
    "Library": "The Librarian",
    "Dining Hall": "Angry Chef",
    "Maze": "Ahhotep",
    "Wedding Hall": "Daman The Bride",
    "Dragon Terrace": "Disordered Spirit",
    "Penthouse": "Svartmane The Advisor",
}
LOC_NPCS_BY_LOC = {
    "Library": "Liriel Mooncrest",
    "Dining Hall": "Thaddeus Ironspoon",
    "Maze": "Antediluvian",
    "Wedding Hall": "Alira Duskveil",
    "Dragon Terrace": "Black Drake",
    "Penthouse": "Commander Roland Grimblade",
}

_NULL = "NULL"
_RED = (1.0, 0.0, 0.0, 1.0)
_GREEN = (0.0, 1.0, 0.0, 1.0)

# ------------------------------------------------------------- shared state
# The draw callback reads `_snap` (a dict of immutable copies the script
# thread publishes each tick) and appends requests to `_requests`; it never
# calls mq.  The script thread owns all live state below.

clues = {"What": "Unknown", "Where": "Unknown", "Who": "Unknown"}
groundspawns = []
weaponNPC = None
open_state = [True]        # [still_open]; the callback writes False when the window is closed
currentLocation = "Entry"
recommendedWhere = None
openedPassage = False
blackDrakeClue = None
redBlueDrakeClue = None
hailedElias = False

ingame = False
zone = None
_snap = None
_requests = []


# ------------------------------------------------------------------ TLO IO

def _present(text):
    return bool(text) and text != _NULL and str(text).strip() != ""


def _tlo_name(expr):
    text = mq.parse(expr)
    return text if _present(text) else None


def _spawn_exists(name):
    return _present(mq.parse("${Spawn[%s].ID}" % name))


def _spawn_distance(name, default):
    text = mq.parse("${Spawn[%s].Distance3D}" % name)
    if not _present(text):
        return float(default)
    try:
        return float(text)
    except (TypeError, ValueError):
        return float(default)


def _cursor_name():
    name = mq.parse("${Cursor.Name}")
    return name if _present(name) else None


# -------------------------------------------------------------- event logic

def reportClue(where, who):
    global recommendedWhere
    if "Elias" in who or "Tranquility" in who:
        return
    mq.cmd("/itemtarget")
    if _present(mq.parse("${ItemTarget}")):
        mq.cmd("/popcustom 5 A clue spawned in %s" % where)
        groundspawns.append(where)
        if currentLocation != where:
            recommendedWhere = where


def reportWhoClue(who):
    if clues["Who"] == "Unknown":
        mq.cmd("/popcustom 5 The killer is %s" % who)
        clues["Who"] = who


def _update_location(where):
    global currentLocation
    if where in LOCATIONS:
        currentLocation = where


def _looted(item):
    if item in WEAPONS:
        clues["What"] = item


def _report_visited(who):
    if who in VISITED_LOCATION_NPCS:
        VISITED_LOCATION_NPCS[who] = True
    if who in VISITED_SUSPECTS:
        VISITED_SUSPECTS[who] = True


def _antediluvian_where(where):
    clues["Where"] = where
    mq.cmd("/popcustom 5 The crime took place in the %s" % where)


def _antediluvian_what(what):
    clues["What"] = what
    mq.cmd("/popcustom 5 The weapon used was the %s" % what)


def _set_drake(name):
    global redBlueDrakeClue
    mq.cmd("/popcustom 5 " + name)
    redBlueDrakeClue = name


def _set_black(value, title):
    global blackDrakeClue
    mq.cmd("/popcustom 5 " + title)
    blackDrakeClue = value


# MacroQuest event patterns (#1# captures; #*# is a wildcard) in the Lua
# registration order.  The first matching pattern handles the chat line, as
# MacroQuest's event system does.
_EVENT_SPECS = [
    ("libraryclue", "#1# says '#*#Library#*#", lambda who: reportClue("Library", who)),
    ("dininghallclue", "#1# says '#*#Dining Hall#*#", lambda who: reportClue("Dining Hall", who)),
    ("mazeclue", "#1# says '#*#Maze#*#", lambda who: reportClue("Maze", who)),
    ("weddinghallclue", "#1# says '#*#Wedding Hall#*#", lambda who: reportClue("Wedding Hall", who)),
    ("dragonterraceclue", "#1# says '#*#Dragon Terrace#*#", lambda who: reportClue("Dragon Terrace", who)),
    ("penthouseclue", "#1# says '#*#Penthouse#*#", lambda who: reportClue("Penthouse", who)),
    ("librarianclue", "#*#The Librarian glances around anxiously, hands fidgeting.#*#",
     lambda: reportWhoClue("The Librarian")),
    ("angrychefclue", "#*#Angry Chef slams a fist on the table, eyes narrowing with irritation rather than remorse.#*#",
     lambda: reportWhoClue("Angry Chef")),
    ("ahhotepclue", "#*#Ahhotep smirks slightly, his eyes gleaming with a hint of something... unsettling.#*#",
     lambda: reportWhoClue("Ahhotep")),
    ("damanclue", "#*#Daman The Bride glares with a manic intensity, her eyes blazing with fury.#*#",
     lambda: reportWhoClue("Daman the Bride")),
    ("disorderedclue",
     "#*#Disordered Spirit says 'No... it wasn#*#t me... was it? I don\u2019t... remember. Shadows... they hide so much...'#*#",
     lambda: reportWhoClue("Disordered Spirit")),
    ("svartmaneclue", "#*#Svartmane The Advisor smiles slightly, his eyes calculating and calm.#*#",
     lambda: reportWhoClue("Svartmane")),
    ("bluedrake1", "#*#If you ask the Red Drake, he would say I lie#*#", lambda: _set_drake("Blue Drake")),
    ("reddrake1", "#*#If you ask the Blue Drake, he would say I lie#*#", lambda: _set_drake("Red Drake")),
    ("bluedrake2", "#*#If you ask the Red Drake, he would say I tell the truth#*#", lambda: _set_drake("Red Drake")),
    ("reddrake2", "#*#If you ask the Blue Drake, he would say I tell the truth#*#", lambda: _set_drake("Blue Drake")),
    ("blackdrake1", "#*#cities, but no houses#*#", lambda: _set_black("map", "Map")),
    ("blackdrake2", "#*#speak without a mouth#*#", lambda: _set_black("echo", "Echo")),
    ("blackdrake3", "#*#not alive, yet I can grow#*#", lambda: _set_black("fire", "Fire")),
    ("blackdrake4", "#*#What has one eye#*#", lambda: _set_black("needle", "Needle")),
    ("blackdrake5", "#*#light as a feather#*#", lambda: _set_black("breath", "Breath")),
    ("blackdrake6", "#*#disappear as soon as you say my name#*#", lambda: _set_black("silence", "Silence")),
    ("blackdrake7", "#*#the less you see#*#", lambda: _set_black("darkness", "Darkness")),
    ("blackdrake8", "#*#What has keys#*#", lambda: _set_black("piano", "Piano")),
    ("antediluvianWho", "#*#The flames whisper... the murderer is #1#.", reportWhoClue),
    ("antediluvianWhere", "#*#The flames show... the crime took place in the #1#.", _antediluvian_where),
    ("antediluvianWhat", "#*#The flames reveal... the weapon used was the #1#.", _antediluvian_what),
    ("location", "You say, '#1#'", _update_location),
    ("looted", "#*#You have looted a #1#.--#*#", _looted),
    ("visitedNPC", "#1# says '#*#", _report_visited),
]


def _compile_pattern(pattern):
    """MacroQuest event pattern -> anchored Python regex (#1# groups, #*# wildcard)."""
    out = ["^"]
    i = 0
    n = len(pattern)
    while i < n:
        if pattern.startswith("#*#", i):
            out.append(".*?")
            i += 3
        elif pattern[i] == "#" and i + 2 < n and pattern[i + 1].isdigit() and pattern[i + 2] == "#":
            out.append("(.*?)")
            i += 3
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    out.append("$")
    return re.compile("".join(out))


_EVENTS = [(name, _compile_pattern(pattern), handler) for name, pattern, handler in _EVENT_SPECS]


def _on_chat(line):
    for _name, regex, handler in _EVENTS:
        m = regex.match(line)
        if m:
            handler(*m.groups())
            return


# ------------------------------------------------------------ script thread

def _do_request(req):
    global currentLocation, hailedElias, blackDrakeClue, recommendedWhere
    kind = req[0]
    if kind == "cmd":
        mq.cmd(req[1])
    elif kind == "combo":
        currentLocation = req[1]
    elif kind == "hailed":
        hailedElias = True
    elif kind == "clear_black":
        blackDrakeClue = None
    elif kind == "clear_recommended":
        if recommendedWhere == req[1]:
            recommendedWhere = None
    elif kind == "nav_groundspawn":
        mq.cmd("/itemtarget")
        if _present(mq.parse("${ItemTarget}")):
            mq.cmd("/squelch /nav item click")


def _drain_requests():
    while _requests:
        _do_request(_requests.pop(0))


def _scan_state():
    """The Lua main loop's 500 ms block: cursor clues, weapon mobs, passage, recommendation."""
    global weaponNPC, openedPassage, recommendedWhere
    if clues["Where"] == "Unknown":
        cname = _cursor_name()
        if cname:
            for item in LOCATION_CLUES:
                if item in cname:
                    mq.cmd("/popcustom 5 Found strong location evidence Tserrina's %s" % item)
                    clues["Where"] = currentLocation
    if clues["What"] == "Unknown":
        cname = _cursor_name()
        if cname and cname in WEAPONS:
            mq.cmd("/popcustom 5 Found weapon %s" % cname)
            clues["What"] = cname
    if _cursor_name():
        for i, loc in enumerate(groundspawns):
            if loc == currentLocation:
                del groundspawns[i]
                break
    if not weaponNPC:
        if _spawn_exists("Cloaked Confidante"):
            weaponNPC = "Cloaked Confidante in the Dining Hall"
        elif _spawn_exists("Elusive Henchman"):
            weaponNPC = "Elusive Henchman in the Wedding Hall"
        elif _spawn_exists("Dark Associate"):
            weaponNPC = "Dark Associate in the Dragon Terrace"
        elif _spawn_exists("Sinister Conspirator"):
            weaponNPC = "Sinister Conspirator in the Library"
    if not openedPassage and _spawn_exists("Secret Passage"):
        openedPassage = True
    if clues["Who"] != "Unknown" and clues["Where"] != "Unknown" and clues["What"] != "Unknown":
        if not openedPassage and currentLocation != "Dragon Terrace":
            recommendedWhere = "Dragon Terrace"
        elif openedPassage and currentLocation != "Dining Hall":
            recommendedWhere = "Dining Hall"
        elif not openedPassage and currentLocation == "Dragon Terrace":
            recommendedWhere = None
        elif openedPassage and currentLocation == "Dining Hall":
            recommendedWhere = None


def _publish(snap_zone):
    """Copy live state + the TLO measurements the draw callback needs."""
    facts = {
        "zone": snap_zone or "",
        "clues": dict(clues),
        "suspects": tuple(VISITED_SUSPECTS.items()),
        "npcs": tuple(VISITED_LOCATION_NPCS.items()),
        "current": currentLocation,
        "recommended": recommendedWhere,
        "groundspawns": tuple(groundspawns),
        "weaponNPC": weaponNPC,
        "hailed": hailedElias,
        "black": blackDrakeClue,
        "redblue": redBlueDrakeClue,
    }
    if snap_zone == "mischiefplane":
        facts["clue_dist"] = _spawn_distance("Clue", 100)
    elif snap_zone == "poknowledge" or snap_zone == "nexus":
        facts["valium_dist"] = _spawn_distance("Valium", 100)
    elif snap_zone == "freeporttemple":
        facts["klonopin_dist"] = _spawn_distance("Klonopin", 100)
    elif snap_zone == "frozenshadow":
        suspect = SUSPECTS_BY_LOC.get(currentLocation)
        facts["suspect_dist"] = _spawn_distance(suspect, 100) if suspect else 100.0
        npc = LOC_NPCS_BY_LOC.get(currentLocation)
        facts["npc_dist"] = _spawn_distance(npc, 100) if npc else 100.0
        elias = ELIAS_SPAWNS.get(currentLocation)
        facts["elias_dist"] = _spawn_distance(elias, 200) if elias else 200.0
        facts["secret"] = _spawn_exists("Secret Passage")
        if currentLocation == "Penthouse":
            facts["red_drake"] = _spawn_exists("Red Drake")
            facts["red_drake_dist"] = _spawn_distance("Red Drake", 100) if facts["red_drake"] else 100.0
        else:
            facts["red_drake"] = False
            facts["red_drake_dist"] = 100.0
    return facts


# ---------------------------------------------------------------- rendering

def _q(name, *args):
    _requests.append((name,) + args)


def _qcmd(command):
    _requests.append(("cmd", command))


def _qseq(commands):
    for command in commands:
        _requests.append(("cmd", command))


def _state_text(label, value, known):
    imgui.text(label)
    imgui.same_line()
    r, g, b, a = _GREEN if known else _RED
    imgui.text_colored(r, g, b, a, value)


def _render():
    """The draw callback: runs in the client's ImGui frame, once per UI refresh."""
    snap = _snap
    if not ingame or snap is None or not open_state[0]:
        return

    imgui.set_next_window_size(600.0, 400.0)
    still_open, should_draw = imgui.begin("Clue", open_state)
    open_state[0] = still_open

    if should_draw:
        zone_name = snap["zone"]
        cur = snap["current"]
        if zone_name == "mischiefplane":
            if snap["clue_dist"] < 30:
                if imgui.button("Get Task"):
                    _qseq(["/nav spawn clue", "/timed 10 /target clue",
                           "/timed 13 /say clue", "/timed 20 /say ready"])
            else:
                if imgui.button("Nav to Clue"):
                    _qcmd("/nav spawn clue")
        elif zone_name == "frozenshadow" and not snap["hailed"]:
            if imgui.button("Hail Elias before proceeding"):
                _q("hailed")
                _qseq(["/target elias", "/timed 2 /keypress HAIL",
                       "/timed 3 /keypress HAIL", "/timed 4 /say where"])
        elif zone_name == "poknowledge" or zone_name == "nexus":
            if snap["valium_dist"] > 75:
                if imgui.button("Nav to Valium"):
                    _qcmd("/nav spawn Valium")
            else:
                if imgui.button("Say mischiefplane"):
                    _qseq(["/target Valium", "/timed 2 /say mischiefplane"])
        elif zone_name == "freeporttemple":
            if snap["klonopin_dist"] > 75:
                if imgui.button("Nav to Klonopin"):
                    _qcmd("/nav spawn Klonopin")
            else:
                if imgui.button("Say mischiefplane"):
                    _qseq(["/target Klonopin", "/timed 2 /say mischiefplane"])
        elif zone_name == "frozenshadow":
            c = snap["clues"]
            _state_text("Who: ", c["Who"], c["Who"] != "Unknown")
            _state_text("Where: ", c["Where"], c["Where"] != "Unknown")
            _state_text("What: ", c["What"], c["What"] != "Unknown")
            imgui.separator()
            imgui.columns(2)
            imgui.text("Suspects:")
            imgui.next_column()
            imgui.text("Location Clue NPCs:")
            imgui.next_column()
            imgui.separator()
            for name, visited in snap["suspects"]:
                r, g, b, a = _GREEN if visited else _RED
                imgui.text_colored(r, g, b, a, name)
            imgui.next_column()
            for name, visited in snap["npcs"]:
                r, g, b, a = _GREEN if visited else _RED
                imgui.text_colored(r, g, b, a, name)
            imgui.columns(1)

            if cur != "Entry":
                imgui.separator()
                imgui.push_item_width(100.0)
                cur_idx = LOCATIONS[cur] - 1
                new_idx = imgui.combo("Current Floor", cur_idx, LOCATION_ORDER)
                imgui.pop_item_width()
                if new_idx != cur_idx and 0 <= new_idx < len(LOCATION_ORDER):
                    _q("combo", LOCATION_ORDER[new_idx])
                if imgui.button("Nav To Elias"):
                    _qcmd("/nav spawn %s" % ELIAS_SPAWNS[cur])
                imgui.same_line()
                suspect = SUSPECTS_BY_LOC.get(cur, "")
                if snap["suspect_dist"] < 125:
                    if imgui.button("Talk to %s" % suspect):
                        _qseq(["/target %s" % suspect, "/timed 2 /keypress HAIL",
                               "/timed 3 /say what"])
                else:
                    if imgui.button("Nav To %s" % suspect):
                        _qcmd("/nav spawn %s" % suspect)
                imgui.same_line()
                if cur == "Penthouse" and snap["red_drake"]:
                    if snap["red_drake_dist"] < 125:
                        if not snap["redblue"]:
                            if imgui.button("Say Truth"):
                                _qseq(["/target red drake", "/timed 2 /say truth"])
                        else:
                            if imgui.button("Say " + snap["redblue"]):
                                _qseq(["/target drake", "/say %s" % snap["redblue"]])
                    else:
                        if imgui.button("Nav To Red Drake"):
                            _qcmd("/nav spawn red drake | dist=15")
                else:
                    loc_npc = LOC_NPCS_BY_LOC.get(cur, "")
                    if snap["npc_dist"] < 125:
                        if cur == "Dragon Terrace" and snap["black"] and not snap["secret"]:
                            if imgui.button("Say " + snap["black"]):
                                _qseq(["/target black drake", "/timed 2 /say %s" % snap["black"]])
                                _q("clear_black")
                        elif cur != "Maze":
                            if imgui.button("Talk to %s" % loc_npc):
                                _qseq(["/target %s" % loc_npc, "/timed 2 /keypress HAIL"])
                    else:
                        if imgui.button("Nav To %s" % loc_npc):
                            _qcmd("/nav spawn %s" % loc_npc)
                if imgui.button("Nav To Groundspawn"):
                    _q("nav_groundspawn")
                if cur == "Dining Hall" and snap["secret"]:
                    imgui.same_line()
                    if imgui.button("Nav To Secret Passage"):
                        _qcmd("/nav spawn secret passage")

            imgui.separator()
            imgui.text("Click next to Elias to go to:")
            for i, location in enumerate(LOCATION_ORDER, start=1):
                if location == "Entry":
                    break
                pushed = False
                if snap["recommended"] == location:
                    imgui.push_style_color(imgui.Col.Button, 0.0, 1.0, 0.0, 1.0)
                    pushed = True
                if imgui.button(location):
                    if snap["elias_dist"] > 100:
                        _qcmd("/nav spawn %s" % ELIAS_SPAWNS[cur])
                    else:
                        _qcmd("/target npc elias")
                        _qcmd("/timed 5 /say %s" % location)
                        if snap["recommended"] == location:
                            _q("clear_recommended", location)
                if pushed:
                    imgui.pop_style_color()
                if i != 6:
                    imgui.same_line()
            imgui.separator()
            imgui.text("Spawns:")
            for groundspawn in snap["groundspawns"]:
                imgui.text("Ground Spawn in: %s" % groundspawn)
            if snap["weaponNPC"]:
                imgui.text("Weapon Mob Spawned: %s" % snap["weaponNPC"])

    imgui.end()


# ------------------------------------------------------------------- script

def main():
    global ingame, _snap
    scan_counter = 0
    while open_state[0]:
        mq.doevents()
        _drain_requests()
        ingame = mq.gamestate() == 5
        if scan_counter % 5 == 0:
            _scan_state()
        zone_text = mq.parse("${Zone.ShortName}")
        snap_zone = zone_text if _present(zone_text) else None
        _snap = _publish(snap_zone)
        scan_counter += 1
        mq.delay(100)
    mq.imgui.destroy("Clue")


mq.register_event("clue_chat", "chat", "*", _on_chat)
ingame = mq.gamestate() == 5
_zone_text = mq.parse("${Zone.ShortName}")
_snap = _publish(_zone_text if _present(_zone_text) else None)
mq.imgui.init("Clue", _render)
main()
