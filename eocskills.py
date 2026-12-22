"""eocskills.py - show current trade skill levels for the Lazarus EOC quest.

Ported from eocskills.mac.

    /python run eocskills

Read-only: prints each skill's current value.
"""
import mq


def tlo(expr, default=""):
    try:
        v = mq.parse(expr)
        return default if v is None else str(v)
    except Exception:
        return default


def skill(name):
    return tlo("${Me.Skill[%s]}" % name, "?").strip()


def main():
    mq.echo("Primary EOC skill levels")
    for name in ("Baking", "Blacksmithing", "Brewing", "Jewelry Making", "Pottery", "Tailoring"):
        mq.echo("%s: %s" % (name, skill(name)))
    mq.echo("=== additional skills")
    for name in ("Alchemy", "Fletching", "Make Poison", "Tinkering"):
        mq.echo("%s: %s" % (name, skill(name)))


main()
