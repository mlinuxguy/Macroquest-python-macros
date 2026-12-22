"""combine.py - click Combine on the open tradeskill window and keep the product.

Ported from combine.mac.  Opens nothing: open the tradeskill container, put the
recipe in it and leave TradeskillWnd showing, then:

    /python run combine

Destroy products with these item IDs (deprecated/trash recipes) before stashing
the rest.  Stops when the client reports the recipe is out of components.
Use /python stop (or the client's script stop command) to end it early.
"""
import mq

JUNK_IDS = {16925, 16933, 8238, 21612, 21614, 9686, 10269, 3061, 3059}

state = {"stop": False}

def out_of_stuff(text=""):
    state["stop"] = True
    mq.echo("combine: out of components, stopping.")

def cursor_id():
    try:
        return int(mq.parse("${Cursor.ID}") or 0)
    except (TypeError, ValueError):
        return 0

def main():
    mq.register_event("OutOfStuff", "chat", "*Sorry, but you don't have everything you need for this recipe in your general inventory.*", out_of_stuff)
    while not state["stop"] and not mq.stopping():
        while cursor_id():
            mq.cmd("/autoinventory")
            mq.delay(1)
        mq.cmd("/notify TradeskillWnd CombineButton leftmouseup")
        mq.doevents()
        mq.delay(60)
        if cursor_id() in JUNK_IDS:
            mq.cmd("/destroy")
        mq.delay(30)
        mq.cmd("/autoinventory")
        mq.delay(10)
        mq.doevents()

if __name__ == "__main__":
    main()
