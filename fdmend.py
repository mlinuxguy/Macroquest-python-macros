"""fdmend.py - AFK train Feign Death and Mend, then camp once both reach 200.

Ported from FDMend.mac.

    /python run fdmend

Uses Feign Death and Mend whenever they are ready and still below 200. If a GM
or guide is detected in the zone, it waits at least 10 minutes and rechecks.
Incoming tells also pause it for 10 minutes. When both skills reach 200 it
stands and camps, like the original macro. Stop early with /python stop.
"""
import time
import mq

PRIORITY = "Feign Death"
# FDMend.mac: /if (${Me.AbilityReady["Feign Death"]} && ${Me.Skill["Feign Death"]}<200)
SKILLS = ("Feign Death", "Mend")
GOAL = 200
PAUSE_SECONDS = 600

S = {
    "pause_until": 0.0,
    "gm_waiting": False,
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


def truthy(text):
    return str(text).strip().lower() in ("true", "1", "yes")


def skill_value(name):
    return tlo_int("${Me.Skill[%s]}" % name)


def ability_ready(name):
    return truthy(tlo("${Me.AbilityReady[%s]}" % name, "FALSE"))


def gm_in_zone():
    v = tlo("${Spawn[gm].ID}", "").strip().lower()
    return v not in ("", "0", "null", "none", "false")


def pause_events(seconds, why=None):
    """Wait <seconds> while still draining chat events (tells reset the pause)."""
    now = time.monotonic()
    S["pause_until"] = max(S["pause_until"], now + seconds)
    while not mq.stopping():
        now = time.monotonic()
        left = S["pause_until"] - now
        if left <= 0:
            break
        mq.doevents()
        mq.delay(min(1000, int(left * 1000) + 1))


def on_tell(text):
    mq.echo("Got a tell, pausing for 10 minutes")
    S["pause_until"] = max(S["pause_until"], time.monotonic() + PAUSE_SECONDS)


def main():
    mq.register_event("fdmend_tell", "chat", "*tells you*", on_tell)
    fd = skill_value("Feign Death")
    mend = skill_value("Mend")
    mq.echo("Feign Death: %d / %d, Mend: %d / %d" % (fd, GOAL, mend, GOAL))
    try:
        while not mq.stopping():
            # A tell callback may have started a pause; wait it out first.
            if S["pause_until"] > time.monotonic():
                pause_events(0)

            # CheckGM: wait while any GM/guide is in the zone.
            while not mq.stopping() and gm_in_zone():
                if not S["gm_waiting"]:
                    mq.echo("FD + Mend Macro: A GM or Guide has been detected in the zone, "
                            "the macro will wait at least 10 minutes then resume when the "
                            "zone is clear of GM/Guides")
                    S["gm_waiting"] = True
                pause_events(PAUSE_SECONDS)
                S["gm_waiting"] = False
            S["gm_waiting"] = False

            for name in SKILLS:
                if ability_ready(name) and skill_value(name) < GOAL:
                    mq.cmd('/doability "%s"' % name)

            mq.doevents()

            if not any(skill_value(name) < GOAL for name in SKILLS):
                break
            mq.delay(100)
    finally:
        mq.unregister_event("fdmend_tell")

    if mq.stopping():
        return
    mq.echo("Both skills are at %d; camping." % GOAL)
    mq.cmd("/stand")
    mq.cmd("/camp")
    mq.exit(0)


main()
