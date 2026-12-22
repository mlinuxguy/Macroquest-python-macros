"""scribe.py - train and scribe spells/tomes from a merchant and your bags.

Ported from scribe.mac.

    /python run scribe [min_level] [max_level]

With a merchant open it buys unknown spells (or tomes for melee/hybrid classes)
in the level range, then closes the merchant, scribes scrolls/tomes from your
bags, and repeats.  Optionally set DO_LOOP = True to keep buying/scribing until
nothing new is affordable or available.

This is a best-effort port of the classic MQ macro: it uses the same window
notifications and TLO queries, so report which notification names Hailstone's
UI does not recognise if a step silently does nothing.
"""
import re
import mq

DO_LOOP = False
MIN_LEVEL = 1
MAX_LEVEL = 0
STOP = {"stop": False}

CASTERS = {"CLR", "DRU", "SHM", "ENC", "WIZ", "MAG", "NEC"}
MELEE = {"WAR", "BER", "MNK", "ROG"}
PRIEST_CASTERS = {"CLR", "DRU", "SHM", "ENC", "WIZ", "MAG", "NEC"}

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

def cls():
    return tlo("${Me.Class.ShortName}").upper()

def has_voa():
    return tlo_int("${HasVoA}", 0) != 0 or tlo_int("${Me.Level}") >= 91

def find_item_count(name):
    return tlo_int("${FindItemCount[%s]}" % name)

def book_has(name):
    return tlo_int("${Me.Book[%s]}" % name) > 0

def combat_has(name):
    return tlo_int("${Me.CombatAbility[%s]}" % name) > 0

def free_inventory():
    return tlo_int("${Me.FreeInventory}", 1) != 0

def spell_name_of(item_name):
    # Strip rank suffixes so we can test whether any rank is known.
    return re.sub(r"\s+Rk\.\s*(II|III)\s*$", "", item_name).strip()

def known_or_owned(spell, tome_base=False):
    """True if the base spell/tome or any rank is known or in our bags."""
    base = spell_name_of(spell)
    if tome_base:
        return combat_has(base) or combat_has(base + " Rk. II") or combat_has(base + " Rk. III")
    return (book_has(base) or book_has(base + " Rk. II") or book_has(base + " Rk. III")
            or find_item_count(base) > 0 or find_item_count(base + " Rk. II") > 0
            or find_item_count(base + " Rk. III") > 0)

def cursor_id():
    return tlo_int("${Cursor.ID}")

def clear_cursor():
    while cursor_id() and not mq.stopping():
        mq.cmd("/autoinventory")
        mq.delay(100)

def buy_from_merchant(tomes=False):
    if tlo_int("${Merchant.Open}") == 0:
        return False
    if tlo_int("${Merchant.Items}") == 0:
        return False
    bought = False
    plat = tlo_int("${Me.Platinum}")
    a = 1
    while not mq.stopping():
        item = "${Merchant.Item[%d]}" % a
        if not tlo(item, ""):
            break
        if tlo_int("${Merchant.Item[%d].Type}" % a) != 0 and tlo("${Merchant.Item[%d].Type}" % a).lower() == "scroll":
            pass
        name = tlo("${Merchant.Item[%d].Spell.Name}" % a).strip()
        level = tlo_int("${Merchant.Item[%d].Spell.Level}" % a)
        price = tlo_int("${Merchant.Item[%d].BuyPrice}" % a) // 1000
        is_scroll = tlo("${Merchant.Item[%d].Type}" % a).lower() == "scroll"
        if is_scroll and name and MIN_LEVEL <= level <= MAX_LEVEL and price < plat:
            base = spell_name_of(name)
            if not known_or_owned(name, tome_base=tomes):
                # Prefer the highest rank we don't know yet: skip a lower rank
                # if a higher rank is already known or in the bags.
                if not any(x in name for x in ("Rk. II", "Rk. III")):
                    if tome_base:
                        if combat_has(base + " Rk. II") or combat_has(base + " Rk. III"):
                            a += 1
                            continue
                    elif book_has(base + " Rk. II") or book_has(base + " Rk. III"):
                        a += 1
                        continue
                deity = tlo("${Merchant.Item[%d].Spell.Deity}" % a).strip()
                if deity and tlo("${MyDeity}").strip() and deity.lower() != tlo("${MyDeity}").strip().lower():
                    a += 1
                    continue
                if not free_inventory():
                    return bought
                if not buy_line(is_scroll, name):
                    return bought
                bought = True
                plat = tlo_int("${Me.Platinum}")
        a += 1
    return bought

def buy_line(is_scroll, name):
    """Select the merchant's line for `name` and ctrl-click Buy."""
    lines = tlo_int("${Window[MerchantWnd].Child[MW_ItemList].Items}", 0)
    if lines <= 0:
        lines = tlo_int("${Window[MerchantWnd].Child[ItemList].Items}", 0)
    row = 0
    for b in range(1, lines + 1):
        cell = tlo("${Window[MerchantWnd].Child[MW_ItemList].List[%d,2]}" % b)
        if not cell:
            cell = tlo("${Window[MerchantWnd].Child[ItemList].List[%d,2]}" % b)
        if cell.strip().lower() == name.lower():
            row = b
            break
    if not row:
        return False
    mq.cmd("/notify MerchantWnd MW_ItemList listselect %d" % row)
    mq.delay(500)
    mq.cmd("/nomodkey /ctrlkey /notify MerchantWnd MW_Buy_Button leftmouseup")
    mq.delay(1000)
    mq.doevents()
    return True

def do_scribe(spell_hint=""):
    """Put the item on the cursor into the first free spell book slot."""
    clear_cursor_place = False
    # Find first empty book slot.  Book slots are 1..N.
    slot = 1
    while slot < 400 and tlo_int("${Me.Book[%d].ID}" % slot) != 0:
        slot += 1
    if slot >= 400:
        mq.echo("scribe: no free spell book slots.")
        return
    page = (slot - 1) // 8 + 1
    book_slot = (slot - 1) % 8 + 1
    # The classic UI uses alternating page/slot names; try the logical names.
    mq.cmd("/book %d" % page)
    mq.delay(500)
    mq.cmd("/notify SpellBookWnd SBW_Spell%d leftmouseup" % book_slot)
    # Wait for the cursor stack to disappear; confirm replacements.
    for _ in range(100):
        if not cursor_id():
            break
        if tlo_int("${Window[ConfirmationDialogBox].Open}") != 0:
            txt = tlo("${Window[ConfirmationDialogBox].Child[CD_TextOutput].Text}")
            if "will replace" in txt.lower() or (spell_hint and spell_hint.lower() in txt.lower()):
                mq.cmd("/notify ConfirmationDialogBox Yes_Button leftmouseup")
        mq.doevents()
        mq.delay(100)
    if cursor_id():
        mq.cmd("/autoinventory")
    mq.doevents()

def scribe_bags(tomes=False):
    clear_cursor()
    # Top-level inventory slots: packs 1..8 plus general slots 23..34 in EQ,
    # approximated here by the pack loop the original macro uses.
    for bag in range(1, 9):
        if mq.stopping():
            return
        container = tlo("${InvSlot[pack%d].Item.Container}" % bag)
        if not container or container in ("0", "FALSE"):
            break
        opened = tlo_int("${Window[Pack%d].Open}" % bag) != 0
        if not opened:
            mq.cmd("/itemnotify pack%d rightmouseup" % bag)
            mq.delay(300)
        slot = 1
        while slot <= 10 and not mq.stopping():
            item = "${InvSlot[pack%d].Item.Item[%d]}" % (bag, slot)
            if not tlo(item, ""):
                break
            itype = tlo(item + ".Type").lower()
            name = tlo(item + ".Spell.Name").strip()
            level = tlo_int(item + ".Spell.Level", 0)
            if itype == "scroll" and name and level <= tlo_int("${Me.Level}") and not book_has(name):
                if tomes:
                    if "tome" not in tlo(item + ".Name").lower():
                        slot += 1
                        continue
                    if has_voa():
                        mq.cmd("/nomodkey /ctrlkey /itemnotify in pack%d %d rightmouseup" % (bag, slot))
                        mq.delay(300)
                    else:
                        mq.cmd("/nomodkey /ctrlkey /itemnotify in pack%d %d leftmouseup" % (bag, slot))
                        mq.delay(300)
                else:
                    mq.cmd("/nomodkey /ctrlkey /itemnotify in pack%d %d leftmouseup" % (bag, slot))
                    mq.delay(300)
                if cursor_id():
                    do_scribe(name)
            slot += 1
        mq.cmd("/itemnotify pack%d rightmouseup" % bag)  # close pack
        mq.delay(200)
    # Loose items in the top-level inventory slots (scrolls can sit outside bags).
    for slot in range(23, 35):
        if mq.stopping():
            return
        item = "${InvSlot[%d].Item}" % slot
        if not tlo(item, ""):
            continue
        if tlo(item + ".Type").lower() != "scroll":
            continue
        name = tlo(item + ".Spell.Name").strip()
        if not name or tlo_int(item + ".Spell.Level", 0) > tlo_int("${Me.Level}") or book_has(name):
            continue
        if tomes and "tome" not in tlo(item + ".Name").lower():
            continue
        mq.cmd("/nomodkey /ctrlkey /itemnotify %d leftmouseup" % slot)
        mq.delay(300)
        if cursor_id():
            do_scribe(name)
    clear_cursor()

def main():
    global MIN_LEVEL, MAX_LEVEL
    args = mq.get_args()
    if len(args) > 0:
        MIN_LEVEL = int(args[0])
    MAX_LEVEL = int(args[1]) if len(args) > 1 else tlo_int("${Me.Level}")
    if MAX_LEVEL <= 0:
        MAX_LEVEL = tlo_int("${Me.Level}")
    if MIN_LEVEL > MAX_LEVEL:
        MIN_LEVEL, MAX_LEVEL = MAX_LEVEL, MIN_LEVEL
    mq.echo("scribe: buying/scribing levels %d-%d" % (MIN_LEVEL, MAX_LEVEL))
    while not STOP["stop"] and not mq.stopping():
        did = False
        if tlo_int("${Merchant.Open}") != 0:
            # Casters buy spells; melee/hybrids buy tomes (discs).
            if cls() not in PRIEST_CASTERS:
                did |= buy_from_merchant(tomes=True)
            else:
                did |= buy_from_merchant(tomes=False)
        if tlo_int("${Merchant.Open}") != 0:
            mq.cmd("/notify MerchantWnd MW_Done_Button leftmouseup")
            mq.delay(500)
        if cls() not in PRIEST_CASTERS or cls() in MELEE:
            scribe_bags(tomes=True)
        else:
            scribe_bags(tomes=False)
        if tlo_int("${Window[SpellBookWnd].Open}") != 0:
            mq.cmd("/squelch /windowstate SpellBookWnd close")
        if not DO_LOOP:
            break
        if not did:
            break
        mq.delay(2000)

if __name__ == "__main__":
    main()
