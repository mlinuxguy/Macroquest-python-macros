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
    mq.cmd("/doortarget id %s" % door_id)
    mq.echo("note: /doortarget will not change your target anymore!!!!")
    mq.cmd("/face nolook door")
    mq.delay(6000)
    mq.echo("Target Door Information: id=%s name=%s state=%s loc=%s, %s, %s heading=%s" % (
        sw("ID"), sw("Name"), sw("Open"), sw("Y"), sw("X"), sw("Z"), sw("Heading")))
    mq.echo("            (continued): defaultloc=%s, %s, %s defaultheading=%s" % (
        sw("DefaultY"), sw("DefaultX"), sw("DefaultZ"), sw("DefaultHeading")))
    mq.echo("            (continued): headingto=%s distance=%s" % (
        sw("HeadingTo"), sw("Distance")))
    mq.cmd("/keypress u hold")
    mq.delay(2000)
    mq.cmd("/keypress u")
    mq.delay(5000)
    mq.echo("            (after use): state=%s loc=%s, %s, %s heading=%s" % (
        sw("Open"), sw("Y"), sw("X"), sw("Z"), sw("Heading")))


main()
