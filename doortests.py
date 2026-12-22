"""doortests.py - inspect the door /doortarget selects, then use it.

Ported from DoorTests.mac.

    /python run doortests <door id>

Original: /macro DoorTests 123
"""
import mq


def tlo(expr, default=""):
    try:
        v = mq.parse(expr)
        return default if v is None else str(v)
    except Exception:
        return default


def sw(field):
    # Hailstone exposes MQ2SwitchType as the DoorTarget TLO's fields.
    return tlo("${DoorTarget.%s}" % field, "?").strip()


def main():
    args = mq.get_args()
    door_id = str(args[0]).strip() if args else ""
    if not door_id:
        mq.echo("Usage: /python run doortests <door id>")
        return

    mq.echo("Testing on Door ID=%s" % door_id)
    if door_id.isdigit():
        mq.cmd("/doortarget id %s" % door_id)
    else:
        # Hailstone's /doortarget also accepts a door name (nearest match).
        mq.cmd("/doortarget %s" % door_id)
    if sw("ID") in ("NULL", "?"):
        mq.echo("Could not find a door matching '%s'." % door_id)
        return
    mq.echo("note: /doortarget will not change your target anymore!!!!")
    heading_to = sw("HeadingTo")
    if heading_to not in ("NULL", "?"):
        mq.cmd("/face nolook heading %s" % heading_to)
    mq.delay(6000)
    mq.echo("Target Door Information: id=%s name=%s state=%s loc=%s, %s, %s heading=%s" % (
        sw("ID"), sw("Name"), sw("Open"), sw("Y"), sw("X"), sw("Z"), sw("Heading")))
    mq.echo("            (continued): defaultloc=%s, %s, %s defaultheading=(not exposed)" % (
        sw("DefaultY"), sw("DefaultX"), sw("DefaultZ")))
    mq.echo("            (continued): headingto=%s distance=%s" % (
        heading_to, sw("Distance")))
    # EverQuest's default "use" key: Hailstone names key bindings, not letters.
    mq.cmd("/keypress USE hold")
    mq.delay(2000)
    mq.cmd("/keypress USE release")
    mq.delay(5000)
    mq.echo("            (after use): state=%s loc=%s, %s, %s heading=%s" % (
        sw("Open"), sw("Y"), sw("X"), sw("Z"), sw("Heading")))


main()
