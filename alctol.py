"""alctol.py - train Alcohol Tolerance to the level cap by buying and drinking.

Ported from Alctol.mac (Bror / Maskoi / Wirlin).  Stand next to the booze
merchant; the default buy is Brandy from Brewmaster Berina, but any merchant
works because booze already in your bags is drunk first.

    /python run alctol [merchant name] [booze] [max skill]

Defaults: merchant "Brewmaster Berina", booze "Brandy", max = your skill cap.
Stop at any time with /python stop.  Edit CAMP_ON_MAX to camp when finished.
"""
import random
import re
import mq

MERCHANT = "Brewmaster Berina"
BOOZE = "Brandy"
CAMP_ON_MAX = False

S = {"max": 0, "seen": 0, "explode": False, "drunk": False, "stop": False}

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

def skill():
    # Alcohol Tolerance is skill 66; Me.Skill's numeric index is 1-based.
    v = tlo_int("${Me.Skill[67]}")
    if not v:
        v = tlo_int("${Me.Skill[Alcohol Tolerance]}")
    return max(v, S["seen"])

def skill_cap():
    # Me.SkillCap is not a Hailstone TLO member; the cap lives on Skill[...].
    for expr in ("${Skill[67].SkillCap}", "${Skill[Alcohol Tolerance].SkillCap}"):
        v = tlo_int(expr, 0)
        if v > 0:
            return v
    return tlo_int("${Me.Level}") * 5 + 5

def probe():
    # Only printed when the skill read comes back 0, so one run shows which TLO failed.
    for expr in ("${Me.Level}", "${Me.Skill[67]}", "${Me.Skill[Alcohol Tolerance]}",
                 "${Skill[67].SkillCap}", "${Skill[Alcohol Tolerance].SkillCap}",
                 "${Me.Skill[16]}", "${Me.Skill[Defense]}"):
        mq.echo("  probe %s = [%s]" % (expr, tlo(expr, "<empty>")))

def item_count(name):
    return tlo_int("${FindItemCount[%s]}" % name)

def on_explode(text=""):
    S["explode"] = True
    mq.echo("Too full, waiting to sober up a little...")
    mq.delay(random.randint(40, 70) * 1000)
    S["explode"] = False

def on_too_drunk(text=""):
    S["drunk"] = True
    mq.echo("Too drunk, waiting to sober up a little...")
    mq.delay(random.randint(8, 16) * 1000)
    S["drunk"] = False

def on_skillup(text=""):
    # "You have become better at Alcohol Tolerance! (N)" carries the new value.
    m = re.search(r"\((\d+)\)", text or "")
    if m:
        S["seen"] = max(S["seen"], int(m.group(1)))
    # The chat line can arrive a moment before the skill value is updated.
    mq.delay(500)
    mq.echo("Alcohol Tolerance increased >> %d <<" % skill())
    if skill() >= S["max"]:
        mq.echo("Alcohol Tolerance is at or greater than %d. Quitting!" % S["max"])
        if CAMP_ON_MAX:
            sober_camp()
        S["stop"] = True
    mq.delay(10)

def sober_camp():
    mq.echo("Waiting to camp until I am sober so that I do not wake up with a hangover.")
    while tlo_int("${Me.Drunk}") > 0 and not mq.stopping():
        mq.delay(12000)
    mq.cmd("/camp")

def check_max():
    if skill() >= S["max"]:
        mq.echo("Alcohol Tolerance is at or greater than %d. Quitting!" % S["max"])
        if CAMP_ON_MAX:
            sober_camp()
        S["stop"] = True
        return True
    return False

def buy(amount=20):
    qty = amount - item_count(BOOZE)
    if qty <= 0:
        return
    mq.echo("Buying %s!" % BOOZE)
    if item_count(BOOZE) >= amount:
        mq.echo("Done!")
        return
    # Pick the merchant's list row whose name matches the booze exactly.
    row = tlo_int("${Window[MerchantWnd].Child[ItemList].List[=%s,2]}" % BOOZE)
    if not row:
        mq.echo("Couldn't find %s on this merchant." % BOOZE)
        return
    mq.cmd("/notify MerchantWnd ItemList listselect %d" % row)
    mq.delay(1000)
    guard = 0
    while qty > 0 and not mq.stopping() and guard < 200:
        guard += 1
        if qty > 19:
            # Shift-click buys a full stack (20).
            mq.cmd("/Shiftkey /notify merchantwnd MW_buy_Button leftmouseup")
            mq.delay(30000, lambda: item_count(BOOZE) >= amount)
            mq.echo("%d %s in inventory" % (item_count(BOOZE), BOOZE))
            mq.delay(30)
        else:
            for i in range(1, qty + 1):
                mq.cmd("/notify merchantwnd MW_buy_Button leftmouseup")
                mq.doevents()
                mq.delay(100)
            mq.delay(100)
        qty = amount - item_count(BOOZE)
    mq.echo("Buying %s done (%d in inventory)." % (BOOZE, item_count(BOOZE)))

def merchant_open():
    return tlo("${Window[MerchantWnd].Open}", "False").strip().lower() == "true"

def buy_booze():
    if item_count(BOOZE) > 0:
        return
    # The merchant window may already be open (e.g. opened by hand).
    if not merchant_open():
        sid = tlo_int("${Spawn[%s].ID}" % MERCHANT)
        if sid <= 0:
            mq.echo("Drank it all and cannot buy more because the barmaid is not around.")
            S["stop"] = True
            return
        mq.echo("Time to buy more booze")
        mq.cmd("/target %s" % MERCHANT)
        mq.delay(1000)
        mq.cmd("/click right target")
        mq.delay(3000)
        if not merchant_open():
            mq.echo("Drank it all and cannot buy more: the merchant window did not open.")
            S["stop"] = True
            return
    else:
        mq.echo("Time to buy more booze")
    buy(20)
    mq.cmd("/keypress ESCAPE")
    mq.delay(1000)

def main():
    global MERCHANT, BOOZE
    args = mq.get_args()
    if len(args) > 0:
        MERCHANT = args[0]
    if len(args) > 1:
        BOOZE = args[1]
    S["max"] = int(args[2]) if len(args) > 2 else skill_cap()
    cur = skill()
    mq.echo("Alcohol Tolerance is at %d of %d" % (cur, S["max"]))
    if cur <= 0:
        probe()
    mq.register_event("AlctolExplode", "chat", "*If you consumed any more drink you would explode*", on_explode)
    mq.register_event("AlctolExplode2", "chat", "*You could not possibly drink any more, you would explode*", on_explode)
    mq.register_event("AlctolTooDrunk", "chat", "*You could not possibly consume more alcohol or become more intoxicated*", on_too_drunk)
    mq.register_event("AlctolSkillUp", "chat", "*You have become better at Alcohol Tolerance*", on_skillup)

    while not S["stop"] and not mq.stopping():
        if check_max():
            break
        buy_booze()
        if S["stop"]:
            break
        # Drink until we run out, sobering up when the game complains.
        while not S["stop"] and not mq.stopping() and item_count(BOOZE) > 0:
            if check_max():
                break
            if tlo_int("${Me.Drunk}") == 200:
                mq.delay(6000)
            mq.cmd('/useitem "%s"' % BOOZE)
            mq.delay(1000)
            mq.doevents()
        mq.doevents()
        check_max()

if __name__ == "__main__":
    main()
