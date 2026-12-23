"""lcoin.py - use every Lucky Coin on Project Lazarus, with cursor/space checks.

Ported from E3Next's lcoin/init.lua ("LuckyCoin by Algar"), which uses all
your Lucky Coins on the emulated Project Lazarus server and sees itself out
when finished.  In game:

    /python run lcoin

The script refuses to run unless ${EverQuest.Server} says Project Lazarus,
aborts if the cursor already holds an item, aborts if fewer than four
inventory slots are free (counting partial stacks of the possible prizes),
then uses each Lucky Coin, auto-inventories the prize and repeats until no
coins are left.

Notes on the port:
  * The original Lua reads the coin count once (line 16) and loops on that
    fixed value (line 46), so it never reaches its "Finished" line.  This
    port re-reads ${FindItemCount[=Lucky Coin]} each pass and ends when it
    is 0; a use that does not reduce the count for 50 passes (about 15 s)
    aborts with a message rather than spinning forever.
  * Lua's mq.TLO calls map to the same Hailstone TLOs through mq.parse:
    EverQuest.Server, FindItemCount[=Lucky Coin] (the "=" is Hailstone's
    exact-name form, as in MacroQuest), Cursor.ID, Me.FreeInventory and
    Me.ItemReady[Lucky Coin] (TRUE/FALSE text).
  * /useitem Lucky Coin and /autoinventory are Hailstone commands too.
  * ${EverQuest.Server} is the login server's entry verbatim, which for
    this world is "[] Project Lazarus", so the name is compared after
    bracketed tags are stripped and case is folded.

UNVERIFIED IN GAME: no character had a Lucky Coin to test with, so the
/useitem, the cursor waits and the prize auto-inventory were only checked
for API shape and syntax, not run against a real coin.
"""
import mq

SERVER = "Project Lazarus"
COIN = "Lucky Coin"
# Possible prizes, checked for partial stacks when looking for bag space.
PRIZE_COINS = ("Resplendent Coin", "Glimmering Coin", "Tarnished Coin")
USE_WAIT_MS = 100   # wait for the cursor after /useitem
STOW_WAIT_MS = 100  # wait for the cursor to empty after /autoinventory
LOOP_DELAY_MS = 200 # coin reuse timer is one second; lets the cursor be checked several times
STALL_LIMIT = 50    # passes with the coin count not dropping before aborting


def parse_int(expr, default=0):
    try:
        return int(mq.parse(expr) or 0)
    except (TypeError, ValueError):
        return default


def parse_bool(expr):
    return (mq.parse(expr) or "").upper() in ("TRUE", "1")


def server_name():
    return mq.parse("${EverQuest.Server}") or ""


def bare_server(name):
    """Drop the login server's bracketed tags: '[] Project Lazarus' -> 'Project Lazarus'."""
    out = ""
    depth = 0
    for ch in name:
        if ch == "[":
            depth += 1
        elif ch == "]" and depth:
            depth -= 1
        elif depth == 0:
            out += ch
    return " ".join(out.split())


def coin_count(name="=" + COIN):
    return parse_int("${FindItemCount[%s]}" % name)


def cursor_id():
    return parse_int("${Cursor.ID}")


def free_inventory():
    return parse_int("${Me.FreeInventory}")


def item_ready(name):
    return parse_bool("${Me.ItemReady[%s]}" % name)


def main():
    mq.echo("Starting Lucky Coin Check...")
    server = server_name()
    if bare_server(server).lower() != SERVER.lower():
        mq.echo("Lucky Coin: This is a script intended for the %s server. The detected server is: %s. Exiting."
                % (SERVER, server))
        return

    count = coin_count()
    if count <= 0:
        mq.echo("Lucky Coin: The script found no coins to use! Ending.")
        return

    mq.echo("Lucky Coin: Found %d coin(s). Big Money!" % count)

    # abort if something is on the cursor before we start as a safety measure
    if cursor_id():
        mq.echo("Lucky Coin: Cursor item detected! For your safety, we will not use any coins. Aborting.")
        return

    # ensure we have enough space to accept the items
    free = free_inventory()
    if free <= 3:
        # If we already carry some of the prize coins we may not need as many slots.
        # No check for DC: they stack to 200 and a prize can be 99 DC.
        for coin in PRIZE_COINS:
            if coin_count(coin) < 800:  # coins stack to 1000, fudge factor; not coding for multiple stacks
                free += 1
        if free <= 3:
            mq.echo("Lucky Coin: Not enough free space for the possible prizes! Aborting.")
            return

    stalled = 0
    while not mq.stopping():
        count = coin_count()
        if count <= 0:
            break
        if not cursor_id() and item_ready(COIN):
            mq.cmd("/useitem %s" % COIN)
            mq.delay(USE_WAIT_MS, condition=lambda: bool(cursor_id()))
        if cursor_id():
            mq.cmd("/autoinventory")
            mq.delay(STOW_WAIT_MS, condition=lambda: not cursor_id())
        mq.delay(LOOP_DELAY_MS)
        if coin_count() >= count:
            stalled += 1
            if stalled >= STALL_LIMIT:
                mq.echo("Lucky Coin: The coin count has not dropped (%d left) - stopping." % coin_count())
                return
        else:
            stalled = 0

    mq.echo("Lucky Coin: Finished using coins! Ending.")


if __name__ == "__main__":
    main()
