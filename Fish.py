"""
Fish.macpy - Python port of Fish.mac (Yoda, DKAA, wired420, FelisMalum).

Usage:
    Have bait. Have a rod (or rods) in your inventory or primary hand.
    Stand at water, facing it, then run:
        /python run Fish

Difference from the Lua/MQ macro: slash-command binds (/fishcampon, /beermeon,
etc.) are not exposed to Python scripts yet, so the old bind defaults are plain
constants below. Edit them (or the state dict) if you need different settings.
"""

import mq

# --- Formerly /fishcampon, /beermeon, /beernum, /beerdrink ----------------
CAMP_WHEN_DONE = False   # True = /camp desktop when out of bait or rods
BEER_ME = False          # True = summon/drink beer while fishing
BEER_NUM = 30            # beers to summon per batch
BEER_DRINK = 2           # beers to drink per round of fishing


def tlo(expr: str) -> str:
    # parse_tlo returns None when the client cannot expand the expression (and the
    # host call can also come back empty when the tick was stale); callers expect a str.
    value = mq.parse_tlo(expr)
    return "" if value is None else value


def tlo_int(expr: str) -> int:
    try:
        return int(tlo(expr))
    except (TypeError, ValueError):
        return 0


def tlo_true(expr: str) -> bool:
    return tlo(expr).strip().upper() == "TRUE"


def info(text: str) -> None:
    mq.cmd("/echo \\ar[\\atFishBot\\ar]\\ao " + text)


def stop_macro(camped: bool, message: str) -> None:
    info(message)
    if camped and CAMP_WHEN_DONE:
        mq.cmd("/camp desktop")
    mq.exit()


# --- Formerly Bind_FishLogoff / FishLogon / BeerMeNow / BeerMeNoMore ------
def fish_camp_on(*_args) -> None:
    global CAMP_WHEN_DONE
    CAMP_WHEN_DONE = True
    info("Will now camp when out of bait or fishing rods.")


def fish_camp_off(*_args) -> None:
    global CAMP_WHEN_DONE
    CAMP_WHEN_DONE = False
    info("Will no longer camp when out of bait or fishing rods.")


def beer_me_on(*_args) -> None:
    global BEER_ME
    BEER_ME = True
    info("Oh so you think you can drink? We'll see!")


def beer_me_off(*_args) -> None:
    global BEER_ME
    BEER_ME = False
    info("No more beer? QUITTER!")


# --- Event handlers -------------------------------------------------------
def on_broken_pole(*_args) -> None:
    # No summoned rod yet? Summon one with the Fisherman's Companion.
    has_companion = bool(tlo_int("${FindItem[Fisherman's Companion].ID}"))
    brell_not_null = tlo_true('${FindItem[Brell\'s Fishin\' Pole].Name.NotEqual["NULL"]}')
    if has_companion and not brell_not_null:
        info("You have a Fisherman's Companion but haven't summoned a rod yet.")
        info("Let's fix that!")
        mq.cmd('/useitem "Fisherman\'s Companion"')
        mq.delay(2000)
        mq.delay(11000, lambda: tlo_int("${Me.Casting.ID}") == 0)
        mq.cmd("/autoinventory")
        mq.delay(1000)
        mq.delay(10000, lambda: tlo_int("${Cursor.ID}") == 0)

    # Pick the best available pole; later entries win, same as Fish.mac.
    pole_name = "Empty"
    for pole in (
        "Fishing Pole",
        "Kerran Fishing Pole",
        "Aglthin's Fishing Pole",
        "Grey Wood Fishing Pole",
        "Hintol's Fishing Pole",
        "KT's Magic Fishing Pole",
        "Uliorn's Fishing Pole",
        "Brell's Fishin' Pole",
        "Ancient Fishing Pole",
        "Collapsible Fishing Pole",
        "Blessed Fishing Rod",
        "The Bone Rod",
    ):
        if tlo_int("${FindItem[=" + pole + "].ID}"):
            pole_name = pole

    if tlo_int("${Cursor.ID}") != 29193 and pole_name != "Empty":
        # The name must be one quoted word: Hailstone's /itemnotify takes a quoted item name
        # (unquoted "Fishing Pole" parses as item "Fishing" + notification "Pole").
        mq.cmd('/itemnotify "' + pole_name + '" leftmouseup')
    mq.delay(1000, lambda: bool(tlo_int("${Cursor.ID}")))

    if tlo_int("${Cursor.ID}"):
        info("Equipping \\ar[\\aw" + pole_name + "\\ar]\\ao in \\atmainhand\\ao.")
        mq.cmd("/itemnotify mainhand leftmouseup")
        mq.delay(1000)
        mq.cmd("/autoinventory")
        mq.delay(1000)
        mq.delay(10000, lambda: tlo_int("${Cursor.ID}") == 0)
    else:
        stop_macro(
            True,
            "You broke or lost your last fishing pole and you have requested I camp."
            if CAMP_WHEN_DONE
            else "You broke or lost your last fishing pole. Ending.",
        )


def on_no_bait(*_args) -> None:
    stop_macro(
        True,
        "Fish will only bite if you have bait and you have requested I camp."
        if CAMP_WHEN_DONE
        else "Fish will only bite if you have bait. Ending.",
    )


def on_no_water(*_args) -> None:
    stop_macro(
        True,
        "You are not near water and have requested I camp."
        if CAMP_WHEN_DONE
        else "You are not near water. Ending.",
    )


def on_leaving(*_args) -> None:
    stop_macro(False, "You wandered off, ending macro.")


# --- Main -----------------------------------------------------------------
def main() -> None:
    global BEER_ME
    info("v3.5 started.")

    mq.register_event("*You need to put your fishing pole in your primary hand.*", on_broken_pole)
    mq.register_event("*You can't fish without a fishing pole, go buy one.*", on_broken_pole)
    mq.register_event("*You can't fish without fishing bait, go buy some.*", on_no_bait)
    mq.register_event("*Trying to catch land sharks perhaps?*", on_no_water)
    mq.register_event("*You stop fishing and go on your way.*", on_leaving)

    all_beered_up = False
    beer_count = 0
    beer_try = 0
    beer_total = 0
    current_id = 0

    while True:
        mq.do_events()

        count = tlo_int("${FindItemCount[=Summoned: Ale]}")
        if count != beer_count:
            beer_count = count
            if not beer_count:
                all_beered_up = False

        if BEER_ME:
            if tlo_int("${FindItem[Brell's Fishin' Pole].ID}") and not all_beered_up:
                info("WoooHooo! Let's make some beer!")
                while beer_count < BEER_NUM:
                    mq.cmd('/useitem "Brell\'s Fishin\' Pole"')
                    mq.delay(2000)
                    mq.delay(1000, lambda: tlo_int("${Me.Casting.ID}") == 0)
                    beer_count = tlo_int("${FindItemCount[=Summoned: Ale]}")
                    mq.cmd("/autoinventory")
                    mq.delay(1000, lambda: tlo_int("${Cursor.ID}") == 0)
                    if tlo_int("${Cursor.ID}"):
                        mq.cmd("/autoinventory")
                info("Okay. Let's get to drinkin' n' fishin'!")
                all_beered_up = True
            elif beer_try < 3 and not all_beered_up:
                beer_try += 1
            elif not all_beered_up:
                BEER_ME = False
                info("Why are you playing with my emotions? You have no fisherman's companion. No beer for you.")

        cursor_id = tlo_int("${Cursor.ID}")
        if cursor_id:
            mq.delay(1000)
            cursor_name = tlo("${Cursor.Name}").strip()
            if cursor_name in ("Tattered Cloth Sandal", "Rusty Dagger", "Fish Scales"):
                current_id = cursor_id
                info("\\arDestroying\\aw:\\ao " + cursor_name)
                # /destroy asks the inventory's confirmation question; /destroycursor <id> is
                # Hailstone's no-question form for scripts, and only acts on this exact item.
                mq.cmd(f"/destroycursor {cursor_id}")
                mq.delay(1000, lambda: tlo_int("${Cursor.ID}") != current_id)
                if tlo_int("${Cursor.ID}") == current_id:
                    # Kept-item protection, a bag, or a destroy the client refused: stow it
                    # rather than spinning on the same cursor item forever.
                    info("Could not destroy it; stowing instead.")
                    mq.cmd("/autoinventory")
                    mq.delay(1000, lambda: tlo_int("${Cursor.ID}") != current_id)
            else:
                current_id = cursor_id
                if cursor_name != "Summoned: Ale":
                    info("\\agCaught\\aw:\\ao " + cursor_name)
                mq.cmd("/autoinventory")
                mq.delay(1000, lambda: tlo_int("${Cursor.ID}") != current_id)
        elif tlo_true("${Me.AbilityReady[Fishing]}"):
            mq.delay(2000, lambda: tlo_int("${Cursor.ID}") != 0)
            if not tlo_int("${Cursor.ID}"):
                mq.cmd("/doability Fishing")
                mq.delay(10000, lambda: not tlo_true("${Me.AbilityReady[Fishing]}"))
                if BEER_ME and beer_count > 0:
                    while beer_total < BEER_DRINK:
                        if beer_count > 0:
                            mq.cmd('/useitem "Summoned: Ale"')
                        beer_total += 1
                        beer_count -= 1
                    beer_total = 0


if __name__ == "__main__":
    main()
