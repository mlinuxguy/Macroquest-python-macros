"""inventory.py - print your equipped gear, cash, inventory packs and bank packs.

Ported from Inventory.mac.

    /python run inventory

Output uses /echo (the original aliased /mqlog to echo), so it goes to the
client chat window like the macro did.
"""
import mq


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


def inv(slot, field):
    return tlo("${Me.Inventory[%s].%s}" % (slot, field), "").strip()


def inv_int(slot, field):
    return tlo_int("${Me.Inventory[%s].%s}" % (slot, field))


def bank(slot, field):
    return tlo("${Me.Bank[%s].%s}" % (slot, field), "").strip()


def bank_int(slot, field):
    return tlo_int("${Me.Bank[%s].%s}" % (slot, field))


EQUIPPED = (
    ("Head", ("head",)),
    ("Face", ("face",)),
    ("Neck", ("neck",)),
    ("Earrings", ("rightear", "leftear")),
    ("Arms", ("arms",)),
    ("Hands", ("hands",)),
    ("Wrists", ("rightwrist", "leftwrist")),
    ("Fingers", ("rightfinger", "leftfinger")),
    ("Shoulders", ("shoulder",)),
    ("Back", ("back",)),
    ("Chest", ("chest",)),
    ("Waist", ("waist",)),
    ("Legs", ("legs",)),
    ("Feet", ("feet",)),
    ("Primary", ("mainhand",)),
    ("Secondary", ("offhand",)),
    ("Range", ("range",)),
    ("Ammo", ("ammo",)),
)


def main_pack(index):
    slot = "pack%d" % index
    container = inv_int(slot, "Container")
    if not container:
        if inv_int(slot, "ID"):
            mq.echo("%sx %s" % (inv(slot, "Stack"), inv(slot, "Name")))
        return
    mq.echo("- %d) %s has %d/%d slots/used, combine type: %s" % (
        index, inv(slot, "Name"), container, inv_int(slot, "Items"), inv(slot, "Type")))
    for i in range(1, container + 1):
        if inv_int(slot, "Item[%d].ID" % i):
            ts = "[TS] " if tlo("${Me.Inventory[%s].Item[%d].Tradeskills}" % (slot, i),
                                "FALSE").strip().lower() in ("true", "1") else ""
            mq.echo("-- %s%sx %s" % (
                ts, inv(slot, "Item[%d].Stack" % i), inv(slot, "Item[%d].Name" % i)))


def bank_pack(index):
    if not bank_int(index, "ID"):
        return
    container = bank_int(index, "Container")
    if not container:
        mq.echo("%d) %sx %s" % (
            index, bank(index, "Stack"), bank(index, "Name")))
        return
    mq.echo("- %d) %s has %d/%d slots/used, combine type: %s" % (
        index, bank(index, "Name"), container, bank_int(index, "Items"), bank(index, "Type")))
    for i in range(1, container + 1):
        if bank_int(index, "Item[%d].ID" % i):
            ts = "[TS] " if tlo("${Me.Bank[%s].Item[%d].Tradeskills}" % (index, i),
                                "FALSE").strip().lower() in ("true", "1") else ""
            mq.echo("-- %s%sx %s" % (
                ts, bank(index, "Item[%d].Stack" % i), bank(index, "Item[%d].Name" % i)))


def main():
    mq.echo("Taking %s's Inventory..." % tlo("${Me.Name}", "?"))
    mq.echo("")
    mq.echo("")
    mq.echo("")
    mq.echo("-- %s - %s %s %s --" % (
        tlo("${Me.Name}", "?"), tlo("${Me.Level}", "?"),
        tlo("${Me.Race}", "?"), tlo("${Me.Class}", "?")))
    for label, slots in EQUIPPED:
        names = [inv(s, "Name") for s in slots]
        mq.echo("%s: %s" % (label, ", ".join(names)))
    mq.echo("")
    mq.echo("Cash on hand: %spp, %sgp, %ssp, %scp" % (
        tlo("${Me.Platinum}", "?"), tlo("${Me.Gold}", "?"),
        tlo("${Me.Silver}", "?"), tlo("${Me.Copper}", "?")))
    mq.echo("Cash in bank: %spp, %sgp, %ssp, %scp" % (
        tlo("${Me.PlatinumBank}", "?"), tlo("${Me.GoldBank}", "?"),
        tlo("${Me.SilverBank}", "?"), tlo("${Me.CopperBank}", "?")))
    mq.echo("")
    mq.echo("Inventory:")
    for index in range(1, 11):
        main_pack(index)
    mq.echo("")
    mq.echo("Bank Items:")
    for index in range(1, 25):
        bank_pack(index)
    mq.echo("Done...")


main()
