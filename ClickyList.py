"""ClickyList.py - a searchable, sortable list of your clicky items.

Port of ClickyList 1.1 by Algar (originally a MacroQuest Lua script,
H:/Top/E3Next/lua/ClickyList/init.lua).

    /python run ClickyList

What it does, as the original did: scans your worn slots and the ten packs
(and the augments in every socketed item), keeps the items whose first click
effect asks for a click (recast type >= 0), and draws an 8-column sortable
Dear ImGui table: Item (with its icon; click to inspect), Spell (click to
inspect), Target, Cast, Recast, Timer, Min Lvl, Location.  Clicking a column
header sorts it; "Rescan" walks your inventory again and "Show Consumables"
adds items with charges (charged clickies are hidden until then).

How the port differs from the Lua script:
  * the window is drawn by the plugin's `imgui` module from a draw callback
    registered with mq.imgui.init(); the callback runs on the client's UI
    thread, so it only draws the snapshot the script thread publishes and
    never calls the game itself.  Clicks (inspect, rescan, checkbox) flag the
    main thread below, which acts on them between ticks with mq calls;
  * inventory data is read by the script thread with mq.parse() of the same
    TLO expressions the Lua script used;
  * item icons are the client's own item art (imgui.item_icon);
  * clicking a spell row does nothing: Hailstone exposes no plugin-callable
    spell display; the tooltip still shows the spell id.
"""
import functools
import math
import re

import imgui
import mq

# ---------------------------------------------------------------- constants

EQUIP_SLOT_NAMES = {
    0: "Charm",
    1: "Left Ear",
    2: "Head",
    3: "Face",
    4: "Right Ear",
    5: "Neck",
    6: "Shoulders",
    7: "Arms",
    8: "Back",
    9: "Left Wrist",
    10: "Right Wrist",
    11: "Range",
    12: "Hands",
    13: "Primary",
    14: "Secondary",
    15: "Left Finger",
    16: "Right Finger",
    17: "Chest",
    18: "Legs",
    19: "Feet",
    20: "Waist",
    21: "Power Source",
    22: "Ammo",
}
BAG_SLOTS = range(23, 33)  # pack1..pack10; "Inv 1".."Inv 10"

# (match mode, lower-case target texts, colour)
TARGET_COLORS = (
    ("find", ("self", "pet"), (1.0, 0.9, 0.5, 1.0)),
    ("exact", ("single", "single in group"), (1.0, 0.5, 0.5, 1.0)),
    ("find", ("tap",), (0.8, 0.3, 0.3, 1.0)),
    ("exact", ("corpse",), (0.5, 0.5, 0.5, 1.0)),
    ("find", ("target of target",), (1.0, 0.6, 0.85, 1.0)),
    ("find", ("group", "ae pc", "pb"), (0.8, 0.6, 1.0, 1.0)),
    ("exact", ("free target", "targeted ae"), (0.4, 1.0, 0.4, 1.0)),
)
DEFAULT_TARGET_COLOR = (1.0, 1.0, 1.0, 1.0)

LOCATION_COLORS = {
    "bag": (0.7, 0.8, 1.0, 1.0),
    "inv": (1.0, 0.9, 0.6, 1.0),
    "equipment": (0.7, 1.0, 0.8, 1.0),
}

# TLO text for an unset field is "NULL"; numbers may come as floats.
_NULL = "NULL"


# ------------------------------------------------------------- shared state
#
# The draw callback runs on the client's UI thread between the script thread's
# ticks (the GIL serialises the two).  The script thread publishes `clickies`
# and the small snapshots below; the callback publishes `open_state`, the
# display flags and the click requests (`rescan`, `inspect`, `show_consumables`).

clickies = []              # list of dicts; replaced whole by scan(), sorted in place by the callback
open_state = [True]        # [still_open]; the callback writes False when the window is closed
show_consumables = False   # set by the callback's checkbox, read by scan() on the script thread
ingame = False             # snapshot: game state is INGAME
player_level = 0           # snapshot: Me.Level

sort_column = 0            # the column the table is sorted by
sort_ascending = True      # its direction

req_rescan = False         # callback -> script thread: scan again
req_inspect = None         # callback -> script thread: (item_id, (augment ids,)) to display


# ------------------------------------------------------------------- TLO IO

def _num(text, default=0):
    try:
        v = text.strip()
        if not v or v == _NULL:
            return default
        return int(float(v))
    except (ValueError, AttributeError):
        return default


def _present(text):
    return bool(text) and text != _NULL and text.strip() != ""


def _tlo_item_fields(prefix):
    """The TLO expressions read for one item (prefix like 'InvSlot[13].Item')."""
    p = prefix
    return [
        "${%s.Name}" % p,
        "${%s.ID}" % p,
        "${%s.Icon}" % p,
        "${%s.Container}" % p,
        "${%s.Clicky}" % p,
        "${%s.Clicky.MaxCharges}" % p,
        "${%s.Clicky.Spell.ID}" % p,
        "${%s.Clicky.Spell.Name}" % p,
        "${%s.Clicky.CastTime}" % p,
        "${%s.Clicky.TimerID}" % p,
        "${%s.Clicky.RecastType}" % p,
        "${%s.Clicky.RequiredLevel}" % p,
        "${%s.Clicky.Spell.TargetType}" % p,
        "${%s.Clicky.Spell.Beneficial}" % p,
    ] + ["${%s.AugSlot[%d].Item.Name}" % (p, i) for i in range(1, 7)] \
      + ["${%s.AugSlot[%d].Item.ID}" % (p, i) for i in range(1, 7)]


# Positions of the fields in _tlo_item_fields().
F_NAME, F_ID, F_ICON, F_CONTAINER = 0, 1, 2, 3
F_CLICKY, F_MAXCHARGES = 4, 5
F_SPELL_ID, F_SPELL_NAME, F_CASTTIME, F_TIMERID = 6, 7, 8, 9
F_RECASTTYPE, F_REQLEVEL, F_TARGET, F_BENEFICIAL = 10, 11, 12, 13
F_AUG_NAME0 = 14  # names 14..19, ids 20..25


def _parse_records(records):
    """Expand batches of TLO expressions in as few mq.parse() calls as fit the client's 8 KB expansion buffer.

    records: [(expr, ...), ...]; returns a list of [(text, ...), ...] in the same order.
    Each record is joined with \\x1e and its fields with \\x1f in the parse text; the parser passes
    those control bytes through, so one host call answers many records."""
    answers = [None] * len(records)
    batch = []  # (index, exprs)
    size = 0

    def flush():
        nonlocal batch, size
        if not batch:
            return
        text = "\x1e".join("\x1f".join(e) for _, e in batch)
        out = mq.parse(text) if text else None
        rows = out.split("\x1e") if out is not None else []
        for k, (idx, exprs) in enumerate(batch):
            row = rows[k] if k < len(rows) else None
            cells = row.split("\x1f") if row is not None else [None] * len(exprs)
            if len(cells) < len(exprs):
                cells += [None] * (len(exprs) - len(cells))
            answers[idx] = tuple(cells[: len(exprs)])
        batch = []
        size = 0

    for idx, exprs in enumerate(records):
        cost = sum(len(e) for e in exprs) + len(exprs)
        if batch and size + cost > 3000:
            flush()
        batch.append((idx, exprs))
        size += cost
    flush()
    return answers


def _make_clicky(fields, location):
    """Turn the TLO fields of one item into a clicky record, or None if it is not shown."""
    name = fields[F_NAME]
    if not _present(name):
        return None
    clicky = fields[F_CLICKY]
    if not _present(clicky):
        return None
    max_charges = _num(fields[F_MAXCHARGES])
    recast_type = _num(fields[F_RECASTTYPE])
    if not (show_consumables or max_charges < 0):
        return None
    if recast_type < 0:
        return None
    has_spell = _present(fields[F_SPELL_NAME])
    beneficial_text = (fields[F_BENEFICIAL] or "").strip()
    beneficial = True if beneficial_text == "TRUE" else False if beneficial_text == "FALSE" else None
    aug_ids = []
    for i in range(6):
        aug_name = fields[F_AUG_NAME0 + i]
        if _present(aug_name):
            aug_id = _num(fields[F_AUG_NAME0 + 6 + i])
            if aug_id > 0:
                aug_ids.append(aug_id)
    return {
        "name": name,
        "item_id": _num(fields[F_ID]),
        "icon": _num(fields[F_ICON]),
        "location": location,
        "has_spell": has_spell,
        "spell_id": _num(fields[F_SPELL_ID]) if has_spell else 0,
        "spell_name": (fields[F_SPELL_NAME] if has_spell else None) or "Unknown",
        "cast_time": _num(fields[F_CASTTIME]),
        "recast_delay": _num(fields[F_TIMERID]),
        "recast_type": recast_type,
        "required_level": _num(fields[F_REQLEVEL]),
        "target_type": (fields[F_TARGET] if _present(fields[F_TARGET]) else None) or "Unknown",
        "beneficial": beneficial,
        "aug_ids": tuple(aug_ids),
    }


def _scan():
    """Walk worn slots and packs with TLO reads; returns the clicky records (unsorted)."""
    # Pass 1: which slots hold an item, and the pack sizes.
    slots = list(range(0, 23)) + list(BAG_SLOTS)
    overview = _parse_records([("${InvSlot[%d].Item.Name}" % n, "${InvSlot[%d].Item.Container}" % n) for n in slots])
    occupied = []
    bag_size = {}
    for n, ans in zip(slots, overview):
        if ans is None:
            continue
        name = ans[0]
        if not _present(name):
            continue
        if n in BAG_SLOTS:
            bag_size[n] = max(0, _num(ans[1]))
        occupied.append(n)

    # Pass 2: the bag contents' names, to skip empty bag slots.
    bag_queries = []  # (bag slot, inner slot, TLO prefix, location)
    for bag in sorted(bag_size):
        bag_no = bag - 22
        for inner in range(1, bag_size[bag] + 1):
            bag_queries.append((bag, inner, "InvSlot[%d].Item.Item[%d]" % (bag, inner),
                                "Bag %d, Slot %d" % (bag_no, inner)))
    stored = []  # (TLO prefix, location)
    if bag_queries:
        names = _parse_records([("${%s.Name}" % q[2],) for q in bag_queries])
        for q, ans in zip(bag_queries, names):
            if ans is not None and _present(ans[0]):
                stored.append((q[2], q[3]))

    # Pass 3: every item worth considering (worn/pack items and stored items), then the augments found in them.
    candidates = []
    for n in occupied:
        candidates.append(("InvSlot[%d].Item" % n, EQUIP_SLOT_NAMES[n] if n <= 22 else "Inv %d" % (n - 22)))
    candidates.extend(stored)
    records = [_tlo_item_fields(prefix) for prefix, _ in candidates]
    answers = _parse_records(records) if records else []

    # Augment candidates: only those whose name was present in the candidate's fields.
    aug_candidates = []
    for (prefix, location), fields in zip(candidates, answers):
        if fields is None:
            continue
        for i in range(6):
            aug_name = fields[F_AUG_NAME0 + i]
            if _present(aug_name):
                aug_candidates.append(("%s.AugSlot[%d].Item" % (prefix, i + 1), "%s (Aug)" % location))
    aug_records = [_tlo_item_fields(prefix) for prefix, _ in aug_candidates]
    aug_answers = _parse_records(aug_records) if aug_records else []

    result = []
    for (_, location), fields in zip(candidates, answers):
        if fields is None:
            continue
        clicky = _make_clicky(fields, location)
        if clicky is not None:
            result.append(clicky)
    for (_, location), fields in zip(aug_candidates, aug_answers):
        if fields is None:
            continue
        clicky = _make_clicky(fields, location)
        if clicky is not None:
            result.append(clicky)
    return result


# ------------------------------------------------------------------ sorting

def _location_sort_value(location):
    is_aug = 0.5 if " (Aug)" in location else 0.0
    base = location.replace(" (Aug)", "")
    for slot, name in EQUIP_SLOT_NAMES.items():
        if base == name:
            return slot + is_aug
    m = re.match(r"^Inv (\d+)$", base)
    if m:
        return 100 + int(m.group(1)) + is_aug
    m = re.match(r"^Bag (\d+), Slot (\d+)$", base)
    if m:
        return 200 + int(m.group(1)) * 100 + int(m.group(2)) + is_aug
    return 9999


def _sort_key_value(item, column):
    if column == 0:
        return item["name"].lower()
    if column == 1:
        return item["spell_name"].lower()
    if column == 2:
        return item["target_type"].lower()
    if column == 3:
        return item["cast_time"]
    if column == 4:
        return item["recast_delay"]
    if column == 5:
        return item["recast_type"]
    if column == 6:
        return item["required_level"]
    if column == 7:
        return _location_sort_value(item["location"])
    return None


def _apply_sorting(items, column, ascending):
    if len(items) <= 1:
        return

    def compare(a, b):
        va = _sort_key_value(a, column)
        vb = _sort_key_value(b, column)
        if va is None or vb is None:
            return 0
        if va == vb:
            an, bn = a["name"].lower(), b["name"].lower()
            return -1 if an < bn else 1 if an > bn else 0
        if ascending:
            return -1 if va < vb else 1
        return -1 if va > vb else 1

    items.sort(key=functools.cmp_to_key(compare))


# ------------------------------------------------------------------ drawing

def _target_color(target_type):
    lowered = target_type.lower()
    for mode, values, color in TARGET_COLORS:
        for value in values:
            if mode == "exact" and lowered == value:
                return color
            if mode == "find" and value in lowered:
                return color
    return DEFAULT_TARGET_COLOR


def _draw_seconds(value, whole_number, color):
    """The Cast/Recast cell: '-' in grey when <= 0, else 'mm:ss'-style pieces in colour."""
    if value <= 0:
        imgui.push_style_color(imgui.Col.Text, 0.4, 0.4, 0.4, 1.0)
        imgui.text("-")
        imgui.pop_style_color()
        return
    imgui.push_style_color(imgui.Col.Text, *color)
    if value >= 60:
        minutes = int(math.floor(value / 60))
        secs = int(math.floor(value)) % 60
        imgui.text(str(minutes))
        imgui.same_line(0.0, 0.0)
        if secs == 0:
            imgui.text("m")
        else:
            imgui.text("m ")
            imgui.same_line(0.0, 0.0)
            imgui.text(str(secs))
            imgui.same_line(0.0, 0.0)
            imgui.text("s")
    else:
        imgui.text(("%d" % value) if whole_number else ("%.1f" % value))
        imgui.same_line(0.0, 0.0)
        imgui.text("s")
    imgui.pop_style_color()


def _render():
    """The draw callback: runs in the client's ImGui frame, once per UI refresh."""
    global show_consumables, sort_column, sort_ascending, req_rescan, req_inspect
    if not ingame:
        return

    imgui.set_next_window_size(1090.0, 500.0, imgui.Cond.FirstUseEver)
    imgui.set_next_window_size_constraints(390.0, 200.0, 2000.0, 2000.0)
    still_open, should_draw = imgui.begin("Clicky List###clickylist", open_state)
    open_state[0] = still_open

    if should_draw:
        row_x = imgui.get_cursor_pos_x()
        row_right = row_x + imgui.get_content_region_avail()[0]
        if imgui.button("Rescan"):
            req_rescan = True
        imgui.same_line()
        imgui.text("Found %d clicky items" % len(clickies))
        # Right-align the checkbox against the content edge, measured from the real font/style
        # (a fixed offset from the window width clipped the label on wide fonts).
        label = "Show Consumables"
        cb_w = (imgui.get_frame_height() + imgui.get_style_var("ItemInnerSpacing")[0]
                + imgui.calc_text_size(label)[0])
        cb_x = row_right - cb_w
        if cb_x < 0.0:
            cb_x = 0.0
        imgui.same_line(cb_x, 0.0)
        new_show_consumables, changed = imgui.checkbox(label, show_consumables)
        if changed and new_show_consumables != show_consumables:
            show_consumables = new_show_consumables
            req_rescan = True

        imgui.separator()

        tf = imgui.TableFlags
        cf = imgui.TableColumnFlags
        table_flags = (tf.Resizable | tf.Borders | tf.RowBg | tf.ScrollY | tf.Sortable | tf.Hideable
                       | tf.Reorderable)
        if imgui.begin_table("ClickyTable", 8, table_flags):
            imgui.table_setup_column("Item", cf.WidthStretch | cf.DefaultSort, 300.0)
            imgui.table_setup_column("Spell", cf.WidthStretch, 225.0)
            imgui.table_setup_column("Target", cf.WidthFixed, 115.0)
            imgui.table_setup_column("Cast", cf.WidthFixed, 55.0)
            imgui.table_setup_column("Recast", cf.WidthFixed, 75.0)
            imgui.table_setup_column("Timer", cf.WidthFixed, 45.0)
            imgui.table_setup_column("Min Lvl", cf.WidthFixed, 60.0)
            imgui.table_setup_column("Location", cf.WidthFixed, 130.0)
            imgui.table_setup_scroll_freeze(0, 1)
            imgui.table_headers_row()

            sort_specs = imgui.table_get_sort_specs()
            if sort_specs is not None:
                sort_column, sort_ascending = sort_specs
                _apply_sorting(clickies, sort_column, sort_ascending)

            for idx, clicky in enumerate(clickies):
                imgui.table_next_row()

                # -- Item: icon, coloured clickable name, tooltip, inspect on click
                imgui.table_next_column()
                pos_x, pos_y = imgui.get_cursor_screen_pos()
                icon = imgui.item_icon(clicky["icon"])
                if icon is not None:
                    tex, u0, v0, u1, v1 = icon
                    imgui.draw_image(tex, pos_x, pos_y, pos_x + 16.0, pos_y + 16.0, u0, v0, u1, v1)
                imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + 20.0)
                if clicky["beneficial"] is True:
                    imgui.push_style_color(imgui.Col.Text, 0.4, 1.0, 0.4, 1.0)
                elif clicky["beneficial"] is False:
                    imgui.push_style_color(imgui.Col.Text, 1.0, 0.4, 0.4, 1.0)
                else:
                    imgui.push_style_color(imgui.Col.Text, 0.6, 0.9, 1.0, 1.0)
                imgui.push_style_color(imgui.Col.HeaderHovered, 0.12, 0.12, 0.12, 1.0)
                imgui.push_id("item_%d" % idx)
                _selected, item_clicked = imgui.selectable(clicky["name"])
                imgui.pop_style_color(2)
                if imgui.is_item_hovered():
                    if imgui.begin_tooltip():
                        imgui.text("Item ID: %d (click to inspect)" % clicky["item_id"])
                        imgui.end_tooltip()
                if item_clicked and clicky["item_id"] > 0:
                    req_inspect = (clicky["item_id"], clicky["aug_ids"])
                imgui.pop_id()

                # -- Spell: orange clickable name when the click has a spell; click does nothing (no API)
                imgui.table_next_column()
                if clicky["has_spell"]:
                    imgui.push_style_color(imgui.Col.Text, 1.0, 0.65, 0.0, 1.0)
                    imgui.push_style_color(imgui.Col.HeaderHovered, 0.12, 0.12, 0.12, 1.0)
                    imgui.push_id("spell_%d" % idx)
                    _selected, _clicked = imgui.selectable(clicky["spell_name"])
                    imgui.pop_style_color(2)
                    if imgui.is_item_hovered():
                        if imgui.begin_tooltip():
                            imgui.text("Spell ID: %d (click to inspect)" % clicky["spell_id"])
                            imgui.end_tooltip()
                    imgui.pop_id()
                else:
                    imgui.text_disabled(clicky["spell_name"])

                # -- Target: coloured by target type
                imgui.table_next_column()
                imgui.push_style_color(imgui.Col.Text, *_target_color(clicky["target_type"]))
                imgui.text(clicky["target_type"])
                imgui.pop_style_color()

                # -- Cast (CastTime is in milliseconds)
                imgui.table_next_column()
                _draw_seconds(clicky["cast_time"] / 1000.0, False, (0.85, 0.9, 1.0, 1.0))

                # -- Recast (TimerID is in seconds)
                imgui.table_next_column()
                _draw_seconds(float(clicky["recast_delay"]), True, (1.0, 0.9, 0.7, 1.0))

                # -- Timer (the recast type)
                imgui.table_next_column()
                imgui.push_style_color(imgui.Col.Text, 0.7, 1.0, 0.8, 1.0)
                imgui.text(str(clicky["recast_type"]))
                imgui.pop_style_color()

                # -- Min Lvl: green when you can use it, red when not, grey when unrestricted
                imgui.table_next_column()
                lvl = clicky["required_level"]
                if lvl <= 0:
                    imgui.push_style_color(imgui.Col.Text, 0.4, 0.4, 0.4, 1.0)
                    imgui.text("-")
                elif player_level >= lvl:
                    imgui.push_style_color(imgui.Col.Text, 0.4, 1.0, 0.4, 1.0)
                    imgui.text(str(lvl))
                else:
                    imgui.push_style_color(imgui.Col.Text, 1.0, 0.4, 0.4, 1.0)
                    imgui.text(str(lvl))
                imgui.pop_style_color()

                # -- Location: packs blue, worn packs cream, worn slots green
                imgui.table_next_column()
                location = clicky["location"]
                if location.startswith("Bag"):
                    loc_color = LOCATION_COLORS["bag"]
                elif location.startswith("Inv"):
                    loc_color = LOCATION_COLORS["inv"]
                else:
                    loc_color = LOCATION_COLORS["equipment"]
                imgui.text_colored(*loc_color, location)

            imgui.end_table()

    imgui.end()


# ------------------------------------------------------------------- script

def main():
    global clickies, show_consumables, ingame, player_level, req_rescan, req_inspect
    check_counter = 0
    while open_state[0]:
        if req_rescan:
            req_rescan = False
            clickies = _scan()
            _apply_sorting(clickies, sort_column, sort_ascending)
        if req_inspect is not None:
            item_id, aug_ids = req_inspect
            req_inspect = None
            try:
                mq.inspect_item(item_id, aug_ids or None)
            except Exception:
                pass
        # Snapshots the draw callback reads: game state each loop, level about once a second.
        ingame = mq.gamestate() == 5
        if check_counter % 10 == 0:
            level_text = mq.parse("${Me.Level}")
            player_level = _num(level_text or "", 0)
        check_counter += 1
        mq.delay(100)
    mq.imgui.destroy("ClickyList")


clickies = _scan()
_apply_sorting(clickies, sort_column, sort_ascending)
mq.imgui.init("ClickyList", _render)
main()
