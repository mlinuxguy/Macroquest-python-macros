"""showbonuses.py - print your character's stat bonuses and their caps.

Ported from ShowBonuses.mac.

    /python run showbonuses
"""
import mq


def tlo(expr, default=""):
    try:
        v = mq.parse(expr)
        return default if v is None else str(v)
    except Exception:
        return default


def val(expr):
    return tlo(expr, "?").strip()


def num(expr):
    v = val(expr)
    try:
        return float(v)
    except Exception:
        return 0.0


def fmt_num(expr):
    v = num(expr)
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else ("%g" % v)


def alt_rank(name):
    try:
        return int(float(val("${Me.AltAbility[%s]}" % name) or 0))
    except Exception:
        return 0


def main():
    mq.echo("")
    mq.echo("Stats Bonuses:")
    mq.echo("--------------")
    mq.echo("HP: +%s" % val("${Me.HPBonus}"))
    mq.echo("Mana: +%s" % val("${Me.ManaBonus}"))
    mq.echo("Endurance: +%s" % val("${Me.EnduranceBonus}"))
    mq.echo("HP Regen: +%s / 45" % val("${Me.HPRegenBonus}"))
    rank = alt_rank("Expansive Mind")
    div = {25: 20, 20: 19, 15: 18, 10: 17, 5: 16}.get(rank, 15)
    mq.echo("Mana Regen: +%s / %d" % (val("${Me.ManaRegenBonus}"), div))
    mq.echo("")
    mq.echo("Offensive Bonuses:")
    mq.echo("------------------")
    mq.echo("Haste: %d%%" % int(num("${Me.AttackSpeed}") - 100))
    rank = alt_rank("Enhanced Aggression")
    cap = {25: 300, 20: 290, 15: 280, 10: 270, 5: 260}.get(rank, 250)
    mq.echo("Attack: +%s / %d" % (val("${Me.AttackBonus}"), cap))
    mq.echo("Accuracy: +%s / 150" % val("${Me.AccuracyBonus}"))
    mq.echo("Damage Shield: +%s / 30" % val("${Me.DamageShieldBonus}"))
    mq.echo("Strikethrough: +%s%% / 35%%" % val("${Me.StrikeThroughBonus}"))
    mq.echo("Combat Effects: +%s / 100?" % val("${Me.CombatEffectsBonus}"))
    mq.echo("")
    mq.echo("Defensive Bonuses:")
    mq.echo("------------------")
    mq.echo("Avoidance: +%s / 100" % val("${Me.AvoidanceBonus}"))
    mq.echo("Shielding: +%s%% / 35%%" % val("${Me.ShieldingBonus}"))
    mq.echo("Spellshield: +%s%% / 35%%" % val("${Me.SpellShieldBonus}"))
    mq.echo("Stun Resist: +%s%% / 35%%" % val("${Me.StunResistBonus}"))
    mq.echo("DoT Shielding: +%s%% / 35%%" % val("${Me.DoTShieldBonus}"))


main()
