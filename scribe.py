"""scribe.py - train and scribe spells/tomes from a merchant and your bags.

Ported from Scribe.mac:

    /python run scribe [min_level] [max_level]

With a merchant open it buys unknown spells (casters) and tomes (melee/hybrids)
in the level range, closes the merchant, then scribes scrolls/tomes from your
bags up to your level.
"""
import mq

MIN_LEVEL = 1
MAX_LEVEL = 0
MAX_INV_SLOTS = 10
INV_SCRIBE_SLOT = 1
CASTERS = {"CLR", "DRU", "SHM", "ENC", "WIZ", "MAG", "NEC"}
MELEE = {"WAR", "BER", "MNK", "ROG"}


def tlo(expr, default=""):
    try:
        v = mq.parse(expr)
        return default if v is None else str(v)
    except Exception:
        return default


def tint(expr, default=0):
    v = tlo(expr, "").strip()
    if not v:
        return default
    u = v.upper()
    if u == "TRUE":
        return 1
    if u in ("FALSE", "NULL", "NONE"):
        return 0
    try:
        return int(float(v))
    except Exception:
        return default


def truthy(expr):
    v = tlo(expr, "").strip()
    if not v:
        return False
    u = v.upper()
    if u in ("FALSE", "NULL", "NONE", "0", "0.0"):
        return False
    if u == "TRUE":
        return True
    try:
        return float(v) != 0.0
    except Exception:
        return True


def cls():
    return tlo("${Me.Class.ShortName}").strip().upper()


def has_voa():
    return truthy("${HasVoA}") or tint("${Me.Level}") >= 91


def my_deity():
    return tlo("${Me.Deity}").strip()


def base_spell_name(name):
    s = (name or "").strip()
    for suffix in (" Rk. III", " Rk. II"):
        if s.endswith(suffix):
            s = s[:-len(suffix)]
            break
    return s.strip()


def cursor_id():
    return tint("${Cursor.ID}")


def clear_cursor():
    n = 0
    while cursor_id() and not mq.stopping() and n < 20:
        mq.cmd("/autoinventory")
        mq.delay(150)
        n += 1


def book_known(name):
    return truthy("${Me.Book[%s]}" % name)


def combat_known(name):
    return truthy("${Me.CombatAbility[%s]}" % name)


def item_count(name):
    return tint("${FindItemCount[%s]}" % name)


def free_inventory():
    return truthy("${Me.FreeInventory}")


def wait_merchant_open(want=True, tries=30):
    for _ in range(tries):
        if truthy("${Merchant.Open}") == want:
            return True
        mq.delay(100)
    return False


def buy_one(item_name):
    rows = tint("${Window[MerchantWnd].Child[MW_ItemList].Items}")
    for b in range(1, rows + 1):
        if mq.stopping():
            return False
        row_name = tlo("${Window[MerchantWnd].Child[MW_ItemList].List[%d,2]" % b).strip()
        if row_name.lower() == item_name.lower():
            mq.echo("Buying %s" % row_name)
            mq.cmd("/notify MerchantWnd MW_ItemList listselect %d" % b)
            mq.cmd("/nomodkey /ctrlkey /notify MerchantWnd MW_Buy_Button leftmouseup")
            mq.delay(1000)
            mq.doevents()
            return True
    return False


def buy_spells(min_level, max_level):
    if not truthy("${Merchant.Open}"):
        return
    mq.delay(2000)
    n_items = tint("${Merchant.Items}")
    mq.echo("scribe: merchant lists %d items (open=%s, level=%s, class=%s, platinum=%s, deity=%s)"
            % (n_items, tlo("${Merchant.Open}"), tlo("${Me.Level}"), cls(),
               tlo("${Me.Platinum}"), my_deity()))
    if n_items == 0:
        return
    deity = my_deity()
    shown = 0
    a = 1
    while not mq.stopping():
        n_items = tint("${Merchant.Items}")
        if a > n_items or n_items == 0:
            break
        if not free_inventory():
            return
        if not truthy("${Merchant.Open}"):
            return
        base = "${Merchant.Item[%d]" % a
        item_name = tlo("${Merchant.Item[%d]}" % a).strip()
        sname = tlo(base + ".Spell.Name}").strip()
        level = tint(base + ".Spell.Level}")
        price_plat = tint(base + ".BuyPrice}") // 1000
        plat = tint("${Me.Platinum}")
        item_type = tlo(base + ".Type}").strip()
        is_scroll = item_type.lower() == "scroll"
        if shown < 15:
            mq.echo("scribe: item %d: %r spell=%r lvl=%d type=%r price_cp=%s book=%s inv=%d"
                    % (a, item_name, sname, level, item_type,
                       tint(base + ".BuyPrice}"), tint("${Me.Book[%s]}" % sname) if sname else 0,
                       item_count(item_name) if item_name else 0))
            shown += 1
        if (sname and item_name and is_scroll and min_level <= level <= max_level
                and price_plat < plat and not book_known(sname)
                and item_count(item_name) == 0):
            spell = base_spell_name(sname)
            if combat_known(spell):
                mq.echo("I already know %s" % spell)
                a += 1
                continue
            if (combat_known(spell + " Rk. II") or item_count(item_name + " Rk. II")
                    or combat_known(spell + " Rk. III") or item_count(item_name + " Rk. III")):
                mq.echo("Skipping lower rank of %s" % spell)
                a += 1
                continue
            if truthy(base + ".Deities}"):
                m_deity = tlo(base + ".Deity[1]}").strip()
                if m_deity and deity.lower() != m_deity.lower():
                    mq.echo("Unable to use %s because of deity" % spell)
                    a += 1
                    continue
            if (book_known(spell + " Rk. II") or item_count(spell + " Rk. II")
                    or book_known(spell + " Rk. III") or item_count(spell + " Rk. III")):
                mq.echo("Skipping lower rank of %s" % spell)
                a += 1
                continue
            buy_one(item_name)
        a += 1


def buy_tomes(min_level, max_level):
    if not truthy("${Merchant.Open}"):
        return
    mq.delay(2000)
    if tint("${Merchant.Items}") == 0:
        return
    a = 1
    while not mq.stopping():
        n_items = tint("${Merchant.Items}")
        if a > n_items or n_items == 0:
            break
        if not free_inventory():
            return
        if not truthy("${Merchant.Open}"):
            return
        base = "${Merchant.Item[%d]" % a
        item_name = tlo("${Merchant.Item[%d]}" % a).strip()
        sname = tlo(base + ".Spell.Name}").strip()
        level = tint(base + ".Spell.Level}")
        price_plat = tint(base + ".BuyPrice}") // 1000
        plat = tint("${Me.Platinum}")
        item_type = tlo(base + ".Type}").strip()
        is_scroll = item_type.lower() == "scroll"
        if (sname and item_name and is_scroll and min_level <= level <= max_level
                and price_plat < plat):
            spell = base_spell_name(sname)
            if combat_known(spell):
                mq.echo("I already know %s" % spell)
                a += 1
                continue
            if item_count(item_name) > 0:
                mq.echo("I already have %s in inventory" % item_name)
                a += 1
                continue
            if (combat_known(spell + " Rk. II") or item_count(item_name + " Rk. II")
                    or combat_known(spell + " Rk. III") or item_count(item_name + " Rk. III")):
                mq.echo("Skipping lower rank of %s" % spell)
                a += 1
                continue
            buy_one(item_name)
        a += 1


def do_scribe():
    a = 1
    while tint("${Me.Book[%d].ID}" % a) != 0 and not mq.stopping():
        a += 1
    page = a // 8
    if a / 8 > int(a / 8):
        page += 1
    slot = a % 8
    if page % 2 == 0:
        slot = 16 if slot == 0 else slot + 8
    elif slot == 0:
        slot = 8
    spell_name = tlo("${Cursor.Spell.Name}").strip()
    mq.echo("Scribing %s to page %d" % (spell_name, page))
    mq.cmd("/book %d" % page)
    mq.delay(2000)
    button = slot - 1
    mq.cmd("/notify SpellBookWnd SBW_Spell%d leftmouseup" % button)
    # Wait up to ~5s for the scroll to leave the cursor.
    for _ in range(25):
        if mq.stopping():
            return
        if truthy("${Window[ConfirmationDialogBox].Open}"):
            text = tlo("${Window[ConfirmationDialogBox].Child[CD_TextOutput].Text}")
            if spell_name and (spell_name + " will replace") in text:
                mq.cmd("/notify ConfirmationDialogBox Yes_Button leftmouseup")
        mq.delay(200)
        mq.doevents()
        if not cursor_id():
            return
    mq.cmd("/autoinventory")


def item_matches(prefix, tomes):
    typ = tlo(prefix + ".Type").strip().lower()
    if typ != "scroll":
        return False
    if tomes and "tome" not in tlo(prefix + ".Name").lower():
        return False
    level = tint(prefix + ".Spell.Level")
    name = tlo(prefix + ".Spell.Name").strip()
    if not name or level > tint("${Me.Level}") or book_known(name):
        return False
    return True


def scribe_bags(tomes):
    clear_cursor()
    if tomes and not has_voa():
        prefix = "${InvSlot[pack%d].Item}" % INV_SCRIBE_SLOT
        if item_matches(prefix, True):
            mq.cmd("/nomodkey /ctrlkey /itemnotify pack%d rightmouseup" % INV_SCRIBE_SLOT)
            mq.delay(1000)
    for bag in range(1, MAX_INV_SLOTS + 1):
        if mq.stopping():
            break
        prefix = "${InvSlot[pack%d].Item}" % bag
        slots = tint(prefix + ".Container")
        if slots > 0:
            if not truthy("${Window[Pack%d].Open}" % bag):
                mq.cmd("/itemnotify pack%d rightmouseup" % bag)
            for _ in range(10):
                if truthy("${Window[Pack%d].Open}" % bag):
                    break
                mq.delay(100)
            for slot in range(1, slots + 1):
                if mq.stopping():
                    break
                if tint(prefix + ".Container") == 0:
                    break
                inner = prefix + ".Item[%d]" % slot
                if not item_matches(inner, tomes):
                    continue
                if tomes and has_voa():
                    mq.cmd("/nomodkey /ctrlkey /itemnotify in pack%d %d rightmouseup" % (bag, slot))
                    for _ in range(10):
                        if tint(inner + ".ID") == 0:
                            break
                        mq.delay(100)
                else:
                    mq.cmd("/nomodkey /ctrlkey /itemnotify in pack%d %d leftmouseup" % (bag, slot))
                    mq.delay(500)
                    if cursor_id():
                        do_scribe()
            if truthy("${Window[Pack%d].Open}" % bag):
                mq.cmd("/itemnotify pack%d rightmouseup" % bag)
                mq.delay(200)
        elif not tomes and item_matches(prefix, False):
            mq.cmd("/nomodkey /ctrlkey /itemnotify pack%d leftmouseup" % bag)
            mq.delay(500)
            if cursor_id():
                do_scribe()
    if tomes:
        clear_cursor()


def main():
    global MIN_LEVEL, MAX_LEVEL
    args = mq.get_args()
    if len(args) > 0:
        MIN_LEVEL = int(args[0])
    MAX_LEVEL = int(args[1]) if len(args) > 1 else tint("${Me.Level}")
    if MAX_LEVEL <= 0:
        MAX_LEVEL = tint("${Me.Level}")
    if MIN_LEVEL > MAX_LEVEL:
        MIN_LEVEL, MAX_LEVEL = MAX_LEVEL, MIN_LEVEL
    is_caster = cls() in CASTERS
    is_melee = cls() in MELEE
    if truthy("${Merchant.Open}"):
        mq.echo("Buying all %s spells/tomes for levels %d to %d" % (cls(), MIN_LEVEL, MAX_LEVEL))
        if not is_caster:
            buy_tomes(MIN_LEVEL, MAX_LEVEL)
        if not is_melee:
            buy_spells(MIN_LEVEL, MAX_LEVEL)
        mq.delay(2000)
    if truthy("${Merchant.Open}"):
        mq.cmd("/notify MerchantWnd MW_Done_Button leftmouseup")
        wait_merchant_open(False, 10)
    if not is_caster:
        scribe_bags(True)
    if not is_melee:
        scribe_bags(False)
    if truthy("${Window[SpellBookWnd].Open}"):
        mq.cmd("/squelch /windowstate SpellBookWnd close")


if __name__ == "__main__":
    main()
