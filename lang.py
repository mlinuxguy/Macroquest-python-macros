"""lang.py - send a group message every 5 seconds to test language/chat parsing.

Ported from lang.mac.

    /python run lang

Runs until /python stop.
"""
import mq


def main():
    while not mq.stopping():
        mq.cmd("/g bla")
        mq.delay(5000)


main()
