"""practice.py - skill up a spell's casting skill on a target (or yourself).

Ported from practice.mac.

    /python run practice [gem#] [target]

Example: /python run practice 5 Gobartik

Casts the spell in <gem#> repeatedly, meditating to full mana when it costs
more than you currently have, casting Clarity on yourself when you are an
enchanter and it fades, and stopping if:
  * your HPs drop below 40%,
  * the spell skill reaches the level cap (Level * 5 + 5),
  * the spell won't take hold on the target,
  * you lose your target (ESC),
  * or you run /python stop.

It reports the spell skill, its current value, skill-ups of that skill, and
skill-ups of the spell's other skill(s) at the end.
"""
import mq

DEFAULT_GEM = 1
S = {
    "gem": DEFAULT_GEM,
    "target": "",
    "main_skill": "",
    "main_ups": 0,
    "sec_ups": 0,
    "done": False,
    "why": "",
}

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

def tlo_bool(expr):
    return tlo(expr).strip().upper() == "TRUE"

def spell_name():
    return tlo("${Me.Gem[%d]}" % S["gem"]).strip()

def spell_field(field):
    name = spell_name()
    if not name:
        return ""
    return tlo("${Spell[%s].%s}" % (name, field)).strip()

def skill_name_from_value(value):
    """Spell.Skill is a skill name in MQ, the 0-based skill id in Hailstone."""
    value = (value or "").strip()
    if value.isdigit():
        # ${Skill[n]} is 1-based for numbers.
        return tlo("${Skill[%d].Name}" % (int(value) + 1)).strip()
    return value

def skill_value(skill):
    if not skill:
        return 0
    return tlo_int("${Me.Skill[%s]}" % skill)

def skill_cap(skill):
    if not skill:
        return 0
    return tlo_int("${Skill[%s].SkillCap}" % skill)

def level_cap():
    return tlo_int("${Me.Level}") * 5 + 5

def results(why):
    skill = S["main_skill"] or skill_name_from_value(spell_field("Skill"))
    val = skill_value(skill)
    mq.echo("Results: %s (%d) -- Total of %d skillups!" % (skill or "spell skill", val, S["main_ups"]))
    mq.echo("Total other skillups (not %s) -- %d." % (skill or "spell skill", S["sec_ups"]))
    if why:
        mq.echo(why)
    S["done"] = True

def stop(why):
    results(why)
    mq.exit(0)

def on_not_take_hold(text):
    stop("Macro ended. Invalid Target.")

def on_clarity_fades(text):
    # Enchanters re-cast Clarity on themselves when it fades.
    if tlo("${Me.Class.ShortName}").upper() != "ENC":
        return
    if not tlo_bool("${Me.SpellReady[Clarity]}"):
        return
    if tlo_int("${Me.CurrentMana}") <= tlo_int("${Spell[Clarity].Mana}"):
        return
    mq.cmd("/stand")
    mq.delay(300)
    mq.cmd("/cast Clarity")
    mq.delay(300)
    mq.doevents()

def on_skill_up(text):
    # "You have become better at <skill>! (<value>)"
    skill = S["main_skill"] or skill_name_from_value(spell_field("Skill"))
    low = text.lower()
    if skill and skill.lower() in low:
        S["main_ups"] += 1
        if level_cap() == skill_cap(skill):
            stop("Macro ended. Skill is at the level cap.")
    else:
        S["sec_ups"] += 1

def on_esc(text):
    stop("Macro Ended by user.")

def med_to_full():
    if tlo("${Me.State}").upper() == "STAND":
        mq.cmd("/sit")
    mq.delay(500)
    while not mq.stopping() and not S["done"]:
        if tlo_int("${Me.CurrentMana}") >= tlo_int("${Me.MaxMana}"):
            break
        mq.doevents()
        mq.delay(500)
    mq.cmd("/stand")
    mq.delay(300)

def release_hold():
    """Stop keeping a spell on our gems while we rest, then re-memorize it."""
    # The original macro relies on /cast interrupting a held spell; Hailstone's
    # /cast should do the same, so nothing extra is needed here.

def main():
    args = mq.get_args()
    if len(args) > 0:
        try:
            S["gem"] = int(args[0])
        except Exception:
            S["gem"] = DEFAULT_GEM
    if len(args) > 1:
        S["target"] = args[1]
    else:
        S["target"] = tlo("${Me.CleanName}")
    if not spell_name():
        mq.echo("practice: no spell memorized in gem %d." % S["gem"])
        return

    S["main_skill"] = skill_name_from_value(spell_field("Skill"))
    mq.register_event("practice_NotTakeHold", "chat", "*did not take hold*", on_not_take_hold)
    mq.register_event("practice_ClarityFades", "chat", "The cool breeze fades.", on_clarity_fades)
    mq.register_event("practice_SkillUp", "chat", "You have become better at *", on_skill_up)
    mq.register_event("practice_ESC", "chat", "*You no longer have a target.*", on_esc)

    mq.echo("practice: casting %s from gem %d on %s (skill: %s %d/%d)" % (
        spell_name(), S["gem"], S["target"], S["main_skill"],
        skill_value(S["main_skill"]), skill_cap(S["main_skill"])))

    while not mq.stopping() and not S["done"]:
        mq.cmd("/stand")
        mq.delay(200)
        if tlo("${Target.CleanName}").lower() != S["target"].lower():
            mq.cmd("/target %s" % S["target"])
            mq.delay(300)
        mq.doevents()
        if S["done"]:
            break

        # Stop once the skill reaches Level * 5 + 5.
        if level_cap() == skill_value(S["main_skill"]) and skill_value(S["main_skill"]) > 0:
            stop("Macro ended. Skill is at the level cap.")

        spell_mana = tlo_int("${Spell[%s].Mana}" % spell_name())
        if spell_mana > tlo_int("${Me.CurrentMana}"):
            mq.echo("practice: low mana, meditating to full...")
            med_to_full()
            continue

        if tlo_int("${Me.PctHPs}") < 40:
            if tlo("${Me.State}").upper() != "SIT":
                mq.cmd("/sit")
            stop("Ending Macro. HPs are too low.")

        if tlo("${Me.State}").upper() != "STAND":
            mq.cmd("/stand")
            mq.delay(1000)

        if not tlo_bool("${Me.SpellReady[%d]}" % S["gem"]):
            mq.doevents()
            mq.delay(250)
            continue

        mq.cmd("/cast %d" % S["gem"])
        mq.delay(500)
        mq.doevents()

    if not S["done"]:
        results("Macro ended.")

if __name__ == "__main__":
    main()
