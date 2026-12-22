"""combine-destroy.py - click Combine and destroy everything it makes.

Ported from combine-destroy.mac.  Use for skill-up combines whose products are
worthless.  Open TradeskillWnd with the recipe loaded, then:

    /python run combine-destroy

Stops when the client reports the recipe is out of components.
"""
import mq

state = {"stop": False}

def out_of_stuff(text=""):
    state["stop"] = True
    mq.echo("combine-destroy: out of components, stopping.")

def main():
    mq.register_event("OutOfStuff", "chat", "*Sorry, but you don't have everything you need for this recipe in your general inventory.*", out_of_stuff)
    while not state["stop"] and not mq.stopping():
        # Clear the cursor before clicking Combine so the result lands there.
        while True:
            try:
                cid = int(mq.parse("${Cursor.ID}") or 0)
            except (TypeError, ValueError):
                cid = 0
            if not cid:
                break
            mq.cmd("/destroy")
            mq.delay(1)
        mq.cmd("/notify TradeskillWnd CombineButton leftmouseup")
        mq.doevents()
        mq.delay(60)
        mq.delay(30)
        mq.cmd("/destroy")
        mq.delay(10)
        mq.doevents()

if __name__ == "__main__":
    main()
