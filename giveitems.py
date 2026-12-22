"""giveitems.py - give tradeskill/collection/flagged items to a PC or NPC, or bank them.

Ported from giveitems.mac (v2.7.2, Sym / Toadwart).

Usage (the Lua macro was driven through a /giveitem bind; run the script with
the same arguments instead):

    /python run giveitems pc tr            give all Tradeskill items to the targeted PC
    /python run giveitems pc co            give all Collectible items to the targeted PC
    /python run giveitems np gr <group>    give the items listed under <group> in
                                           giveitems.ini to the targeted NPC (quest turn-in)
    /python run giveitems pc gr <group>    same, to a targeted PC
    /python run giveitems ba tr|co         bank all Tradeskill/Collectible items with
                                           the targeted banker
    /python run giveitems dr               toggle dry-run (report only, no item clicks)
    /python run giveitems fu               toggle force-full-stack for tr/co
    /python run giveitems ex               put the item on your cursor in the
                                           ExcludedItems list, then autoinventory it
    /python run giveitems gr <group>       tag the item on your cursor into <group>
                                           in giveitems.ini with quantity 1
    /python run giveitems help [flag]

giveitems.ini lives beside the other Hailstone ini files (next to hailstone.exe).
It is a plain INI: each group is a [section] whose keys are item names and
whose values are the count to give (-1 = every copy/whole stack).

The state toggles (dry-run, full-stack) are saved back to the [Settings]
section so they persist between runs, like the original's ini-backed flags.
"""
import configparser
import os
import mq

SETTINGS = os.path.join(mq.config_dir(), "giveitems.ini")
SECTIONS_TYPES = ("Tradeskill", "Collection")
SETTINGS_SECTION = "Settings"
EXCLUDED = "ExcludedItems"

def tlo(expr, default=""):
    try:
        v = mq.parse(expr)
        return default if v is None else str(v)
    except Exception:
        return default

def tlo_int(expr, default=0):
    try:
        return int(float(tlo(expr, str(default)).strip() or default))
    except Exception:
        return default

def load_ini():
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str  # preserve item name case
    if os.path.exists(SETTINGS):
        try:
            cp.read(SETTINGS, encoding="utf-8")
        except Exception as e:
            mq.echo("giveitems: could not read giveitems.ini (%s)" % e)
    return cp

def save_ini(cp):
    with open(SETTINGS, "w", encoding="utf-8") as f:
        cp.write(f)

def flag(cp, key):
    try:
        return cp.getboolean(SETTINGS_SECTION, key, fallback=False)
    except Exception:
        return False

def set_flag(cp, key, val):
    if not cp.has_section(SETTINGS_SECTION):
        cp.add_section(SETTINGS_SECTION)
    cp.set(SETTINGS_SECTION, key, "1" if val else "0")
    save_ini(cp)

def excluded(cp):
    if not cp.has_section(EXCLUDED):
        return set()
    return {k.lower() for k in cp.options(EXCLUDED)}

def item_name(where):
    return tlo(where + ".Name").strip()

def is_excluded(cp, name):
    return name.lower() in excluded(cp)

def want_item(cp, where, name, mode, group, full_stack):
    if is_excluded(cp, name):
        return 0
    if mode == "tr":
        return -1 if tlo(where + ".Tradeskills").lower() in ("true", "1") else 0
    if mode == "co":
        return -1 if tlo(where + ".Collectible").lower() in ("true", "1") else 0
    if mode == "gr":
        if cp.has_section(group) and cp.has_option(group, name):
            try:
                return int(cp.get(group, name))
            except Exception:
                return 1
        # Case-insensitive fallback for hand-edited inis.
        if cp.has_section(group):
            for k, v in cp.items(group):
                if k.lower() == name.lower():
                    try:
                        return int(v)
                    except Exception:
                        return 1
    return 0

def slots():
    """Yield inventory slot descriptors: packs first, then loose general slots."""
    for bag in range(1, 9):
        cont = tlo("${InvSlot[pack%d].Item.Container}" % bag)
        if not cont or cont in ("0", "FALSE"):
            continue
        opened = tlo_int("${Window[Pack%d].Open}" % bag)   
        if not opened:
            mq.cmd("/itemnotify pack%d rightmouseup" % bag)
            mq.delay(300)
            mq.delay(1500, lambda: tlo_int("${Window[Pack%d].Open}" % bag) != 0)
        for slot in range(1, 11):
            w = "${InvSlot[pack%d].Item.Item[%d]}" % (bag, slot)
            if not tlo(w):
                break
            yield ("pack%d" % bag, slot, w)
        mq.cmd("/itemnotify pack%d rightmouseup" % bag)
        mq.delay(150)
    for slot in range(23, 35):
        w = "${InvSlot[%d].Item}" % slot
        if tlo(w):
            yield ("slot", slot, w)

def pick_item(cp, where, name, count, target_kind, dry_run, full_stack):
    """Pick up `count` of the stack at `where`; returns count picked or 0."""
    have = tlo_int(where + ".Stack", 1)
    if dry_run:
        mq.echo("Would have given %d of %s" % (min(have, count) if count > 0 else have, name))
        return 0
    take_all = count < 0 or (full_stack and target_kind != "gr")
    if count == -1:
        take_all = True
    if take_all or count >= have:
        # Whole stack.
        if where.startswith("${InvSlot[pack"):
            bag, slot = where.split("pack", 1)[1].split("]", 1)[0], where.rsplit("[", 1)[1].split("]", 1)[0]
            mq.cmd("/nomodkey /shiftkey /itemnotify in pack%s %s leftmouseup" % (bag, slot))
        else:
            slot = where.split("[", 1)[1].split("]", 1)[0]
            mq.cmd("/nomodkey /shiftkey /itemnotify %s leftmouseup" % slot)
        mq.delay(300)
        return have
    if count == 1:
        if where.startswith("${InvSlot[pack"):
            bag, slot = where.split("pack", 1)[1].split("]", 1)[0], where.rsplit("[", 1)[1].split("]", 1)[0]
            mq.cmd("/nomodkey /ctrlkey /itemnotify in pack%s %s leftmouseup" % (bag, slot))
        else:
            slot = where.split("[", 1)[1].split("]", 1)[0]
            mq.cmd("/nomodkey /ctrlkey /itemnotify %s leftmouseup" % slot)
        mq.delay(300)
        return 1
    # Partial stack: pick up the stack, then use QuantityWnd to split.
    if where.startswith("${InvSlot[pack"):
        bag, slot = where.split("pack", 1)[1].split("]", 1)[0], where.rsplit("[", 1)[1].split("]", 1)[0]
        mq.cmd("/itemnotify in pack%s %s leftmouseup" % (bag, slot))
    else:
        slot = where.split("[", 1)[1].split("]", 1)[0]
        mq.cmd("/itemnotify %s leftmouseup" % slot)
    mq.delay(300)
    mq.cmd("/notify QuantityWnd QTYW_Slider newvalue %d" % count)
    mq.cmd("/notify QuantityWnd QTYW_Accept_Button leftmouseup")
    mq.delay(300)
    return count

def deliver(target_kind, dry_run):
    """Hand the item on the cursor to the target or bank, or put it back."""
    if not tlo_int("${Cursor.ID}"):
        return
    name = tlo("${Cursor.Name}")
    if dry_run:
        return False
    if target_kind == "ba":
        mq.echo("Depositing %s" % name)
        mq.cmd("/autobank")
        mq.delay(2000, lambda: tlo_int("${Cursor.ID}") == 0)
        mq.delay(1000)
    else:
        mq.echo("Giving %s" % name)
        mq.cmd("/nomodkey /click left target")
        mq.delay(300)
    if tlo_int("${Cursor.ID}"):
        mq.echo("Could not place %s; autoinventorying it." % name)
        mq.cmd("/autoinventory")
        mq.delay(300)
    return True

def check_target(kind):
    if not tlo_int("${Target.ID}") or tlo_int("${Target.Distance}", 9999) > 24:
        mq.echo("You must have a close target selected.")
        return False
    if kind == "pc" and tlo_int("${Target.Type}", 0) != 1 and not tlo("${Target.Type}").lower().startswith("pc"):
        # TLO Type varies; fall back to IsPC if present.
        if tlo("${Target.Type}").lower() not in ("pc", "1") and not tlo_int("${Target.PC}", 0):
            mq.echo("That target is not a Player Character.")
            return False
    if kind == "ba" and "banker" not in tlo("${Target.Surname}").lower():
        mq.echo("That target is not a Banker.")
        return False
    if kind == "np" and tlo("${Target.Type}").lower() in ("pc", "1") or tlo_int("${Target.PC}", 0):
        mq.echo("That target is not a Non-Player Character.")
        return False
    return True

def open_trade_or_bank(kind):
    if kind == "ba":
        if not tlo_int("${Window[BigBankWnd].Open}"):
            mq.cmd("/nomodkey /click right target")
            mq.delay(1000)
            mq.delay(2000, lambda: tlo_int("${Window[BigBankWnd].Open}") != 0)
        if not tlo_int("${Window[BigBankWnd].Open}"):
            mq.echo("Bank window isn't opening. Please open it manually.")
            return False
        if not tlo_int("${Window[InventoryWindow].Open}"):
            mq.cmd("/keypress i")
        return True
    # Trade window opens on the target's side; click them if it is not open.
    if not tlo_int("${Window[TradeWnd].Open}"):
        mq.cmd("/click right target")
        mq.delay(1000)
    return True

def close_trade_or_bank(kind):
    if kind == "ba":
        mq.cmd("/notify BigBankWnd BigB_DoneButton LeftMouseUp")
    else:
        mq.cmd("/notify TradeWnd TRDW_Trade_Button LeftMouseUp")
        mq.delay(1000)
        mq.cmd("/click left target")  # confirm trade if a confirmation is pending
        mq.delay(500)

def give(cp, kind, mode, group, dry_run, full_stack):
    if not check_target(kind):
        return
    if not open_trade_or_bank(kind):
        return

    # Work out what to give from the ini first (gr mode), or scan inventory.
    needed = {}
    if mode == "gr":
        if not cp.has_section(group):
            mq.echo("The group flag %s is not found in giveitems.ini" % group)
            return
        for k, v in cp.items(group):
            try:
                needed[k] = int(v)
            except Exception:
                needed[k] = 1
    else:
        needed = None

    mq.echo("Giving item(s) to %s" % tlo("${Target.CleanName}"))
    # Snapshot the inventory list before moving anything (moving items mutates slots).
    entries = [(kind_, slot_, tlo(w + ".Name").strip(), w, tlo(w + ".NoDrop").lower() in ("true", "1"))
               for kind_, slot_, w in slots]
    remaining = dict(needed) if needed else None

    for kind_, slot_, name, w, nodrop in entries:
        if not name:
            continue
        if kind in ("pc", "np") and nodrop and mode == "gr":
            mq.echo("Skipping NoDrop %s (cannot give to a player; quest items must be handed in via turn-in)" % name)
            continue
        if mode == "gr":
            key = None
            for k in list(remaining or {}):
                if k.lower() == name.lower():
                    key = k
                    break
            if key is None or remaining.get(key) == 0:
                continue
            count = remaining[key]
        else:
            count = -1 if (mode in ("tr", "co")) else 1
            if full_stack:
                count = -1
            # tr/co without force-full-stack: take one from each stack, like the original.
            if mode in ("tr", "co") and not full_stack:
                count = 1
        # Re-check the slot still holds this item before picking it up.
        if tlo(w + ".Name").strip() != name:
            continue
        want_here = count
        if want_here == 0:
            continue
        got = pick_item(cp, w, name, want_here, kind, dry_run, full_stack)
        if got and remaining is not None:
            key = next((k for k in remaining if k.lower() == name.lower()), None)
            if key:
                remaining[key] = max(0, remaining[key] - got)
        if dry_run:
            continue
        deliver(kind, dry_run)
    close_trade_or_bank(kind)
    mq.echo("Finished giving items to %s." % tlo("${Target.CleanName}"))

HELP = {
    "tr": "/giveitem pc tr or /giveitem np tr - give all Tradeskill-flagged items; /giveitem ba tr banks them.",
    "co": "/giveitem pc co or /giveitem np co - give all Collectible items; /giveitem ba co banks them.",
    "gr": "/giveitem pc|np gr <group> - give the items listed under [group] in giveitems.ini with the listed counts (-1 = all).",
    "ba": "/giveitem ba tr|co - /autobank all matching items to the targeted banker.",
    "ex": "/giveitem ex - add the item on your cursor to [ExcludedItems], then autoinventory it.",
    "dr": "/giveitem dr - toggle dry-run mode (echo what would be given, touch nothing).",
    "fu": "/giveitem fu - toggle force-full-stack (give/bank entire stacks instead of one).",
    "pc": "Second argument pc: target must be a Player Character.",
    "np": "Second argument np: target must be an NPC (quest turn-in).",
}

def help_text(flag_=""):
    if flag_ and flag_ in HELP:
        mq.echo(HELP[flag_])
    else:
        mq.echo("giveitems.py :: v2.7.2 port - gives tradeskill/collection/flagged items to a PC, NPC, or banker.")
        mq.echo("Usage: /python run giveitems <pc|np|ba> <tr|co|gr [group]> | ex | dr | fu | help [flag]")
        mq.echo("Sitting ends the script.")
        mq.echo("giveitems.ini: %s" % SETTINGS)

def main():
    args = mq.get_args()
    cp = load_ini()
    dry_run = flag(cp, "DryRun")
    full_stack = flag(cp, "FullStack")

    if not args or args[0].lower().startswith("he"):
        help_text(args[1].lower()[:2] if len(args) > 1 else "")
        return
    first = args[0].lower()
    if first == "dr":
        dry_run = not dry_run
        set_flag(cp, "DryRun", dry_run)
        mq.echo("DryRun mode is %s" % ("*ON*" if dry_run else "*OFF*"))
        return
    if first == "fu":
        full_stack = not full_stack
        set_flag(cp, "FullStack", full_stack)
        mq.echo("ForceFullStack is %s" % ("*ON*" if full_stack else "*OFF*"))
        return
    if first == "ex":
        if not tlo_int("${Cursor.ID}"):
            mq.echo("Put an item on your cursor first!")
            return
        name = tlo("${Cursor.Name}")
        if not cp.has_section(EXCLUDED):
            cp.add_section(EXCLUDED)
        cp.set(EXCLUDED, name, "1")
        save_ini(cp)
        mq.echo("Added %s as an excluded trade item to giveitems.ini." % name)
        mq.cmd("/autoinventory")
        return
    if first == "gr":
        if len(args) < 2:
            mq.echo("You need to include a group string to go with gr.")
            return
        if not tlo_int("${Cursor.ID}"):
            mq.echo("Put an item on your cursor first!")
            return
        group = args[1]
        name = tlo("${Cursor.Name}")
        if not cp.has_section(group):
            cp.add_section(group)
        cp.set(group, name, "1")
        save_ini(cp)
        mq.echo("Added %s to group [%s] in giveitems.ini." % (name, group))
        mq.cmd("/autoinventory")
        return
    if first in ("pc", "np", "ba"):
        kind = first
        if len(args) < 2:
            mq.echo("You need a command to pair with %s (tr/co/gr <group>)." % kind)
            return
        mode = args[1].lower()[:2]
        if mode == "gr":
            if len(args) < 3:
                mq.echo("You need to include a group string to go with gr.")
                return
            give(cp, kind, mode, args[2], dry_run, full_stack)
        elif mode in ("tr", "co"):
            give(cp, kind, mode, "", dry_run, full_stack)
        else:
            mq.echo("Unknown command %s; use tr, co or gr <group>." % args[1])
        return
    mq.echo("Unknown giveitems option %s. Try /python run giveitems help." % args[0])

if __name__ == "__main__":
    main()
