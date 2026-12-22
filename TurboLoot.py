"""TurboLoot.macpy - Python port of TurboLoot.mac 3.7.2.

Usage (in game, after MQ2Python is loaded):
    /python run TurboLoot                 # loot nearby corpses
    /python run TurboLoot sell            # sell items marked SELL in ItemLimits
    /python run TurboLoot sell dryrun     # preview sales only
    /python run TurboLoot bank            # bank items marked BANK
    /python run TurboLoot report          # sell dry run (no merchant needed)
    /python run TurboLoot destroy         # destroy items marked DESTROY
    /python run TurboLoot help

Settings and per-item rules live in ../Config/turboloot.ini (relative to the
Macros directory), same sections/keys as the original macro.

E3Next integration is included: looting pauses E3 logic with /e3p on, pauses
/squelch /afollow and restores both in cleanup; a 10-minute safety check
resumes E3 if the loot loop overruns.  Announcements honour
announceDefaultTo, lootAnnounceMethod/announceMethod/announceLootTo and
bankSellTributeAnnounceMethod/announceBankSell, including /e3bc, with color
codes stripped for non-echo/e3bc destinations.  IsWildcardItem prefixes
(SPELL:, SKILL:, SONG:, TOME , TOME OF ) are supported for looting plus the
sellWildcards and bankWildcards settings.  The "tribute" and "unload" modes
are not ported - use bank, sell, and destroy separately.
"""

import mq
import re
import time

TL_TAG = "\\at[turboLoot]"
INI_FILE = "../Config/turboloot.ini"

PLUGIN_DELAY = 100  # ms between commands / polls


# --------------------------------------------------------------------------
# TLO helpers
# --------------------------------------------------------------------------
def tlo(expr: str) -> str:
    try:
        return mq.parse_tlo(expr)
    except Exception:
        return ""


def tlo_int(expr: str) -> int:
    try:
        return int(float(tlo(expr).strip()))
    except (TypeError, ValueError):
        return 0


def tlo_true(expr: str) -> bool:
    return tlo(expr).strip().upper() == "TRUE"


def ini(section: str, key: str) -> str:
    v = tlo(f"${{Ini[{INI_FILE},{section},{key}]}}")
    if v.strip().upper() == "NULL":
        return ""
    return trim_spaces(strip_ini_comment(v))


def ini_bool(section: str, key: str, default: bool = False) -> bool:
    v = ini(section, key).upper()
    if not v:
        return default
    return v in ("1", "TRUE", "ON", "YES", "Y")


def ini_int(section: str, key: str, default: int = 0) -> int:
    v = ini(section, key)
    try:
        return int(float(v)) if v else default
    except ValueError:
        return default


def say(msg: str) -> None:
    mq.cmd("/echo " + msg)


def debug(msg: str) -> None:
    if S.show_debug:
        say(msg)


def cmd(c: str) -> None:
    mq.cmd(c)


def delay(tenths: float) -> None:
    """MQ /delay N is N tenths of a second."""
    if tenths > 0:
        mq.delay(int(tenths * 100))


def wait_until(cond, tenths: int = 50) -> bool:
    """Poll cond every 1/10s up to `tenths` tenths.  Returns cond()."""
    for _ in range(max(1, tenths)):
        if cond():
            return True
        mq.delay(100)
    return bool(cond())


def window_open(name: str) -> bool:
    return tlo_true(f"${{Window[{name}].Open}}")


def cursor_id() -> int:
    return tlo_int("${Cursor.ID}")


# --------------------------------------------------------------------------
# Message formatting / announcements (E3Next helpers)
# --------------------------------------------------------------------------
EQ_COLOR_RE = re.compile(r"\\a.")


def strip_color_codes(text: str) -> str:
    return EQ_COLOR_RE.sub("", str(text or ""))


def strip_ini_comment(text: str) -> str:
    raw = str(text or "")
    pos = raw.find(";")
    return raw[:pos] if pos >= 0 else raw


def trim_spaces(text: str) -> str:
    return str(text or "").strip(" \t\r\n")


def normalize_announce_method(value: str) -> str:
    """Canonicalize an announce destination, tolerating quotes and a leading /."""
    result = trim_spaces(value).strip('"').strip("'")
    if result.startswith("/"):
        result = result[1:]
    upper = result.upper()
    if upper.startswith("E3BC"):
        return "e3bc"
    if upper.startswith("ECHO"):
        return "echo"
    if upper.startswith("SAY"):
        return "say"
    if (len(upper) == 1 and upper == "G") or upper.startswith("GSAY"):
        return "gsay"
    if (len(upper) == 2 and upper == "RS") or upper.startswith("RSAY"):
        return "rsay"
    return result


def resolve_announce_method(primary: str, legacy: str, alias: str, default: str) -> str:
    """Resolve new key -> legacy key -> alias -> announceDefaultTo."""
    for raw, is_alias in ((primary, False), (legacy, False), (alias, True)):
        if not raw:
            continue
        upper = trim_spaces(raw).upper().replace(" ", "")
        if upper in ("0", "OFF", "FALSE", "NO"):
            if is_alias:
                continue
            return "OFF"
        if upper in ("1", "ON", "TRUE", "YES"):
            if is_alias:
                return default
        method = normalize_announce_method(raw)
        if method:
            return method
    return default


def format_message(msg: str, method: str) -> str:
    """Keep tags/colors for ECHO and E3BC; strip them for other destinations."""
    method_upper = normalize_announce_method(method).upper()
    if method_upper in ("ECHO", "E3BC"):
        return str(msg)
    result = strip_color_codes(str(msg))
    result = result.replace("[turboLoot] ", "").replace("[turboLoot]", "")
    return result


def announce(method: str, msg: str) -> None:
    """Send msg to the configured destination, with /squelch for echo/e3bc."""
    method = normalize_announce_method(method) or "echo"
    upper = method.upper()
    if upper in ("0", "OFF", "FALSE", "NO", "NONE", "NULL"):
        return
    if upper in ("ECHO", "E3BC"):
        cmd(f"/squelch /{method} {msg}")
    else:
        cmd(f"/{method} {format_message(msg, method)}")


def announce_bank_sell(msg: str) -> None:
    announce(S.announce_bank_sell, msg)


def is_wildcard_item(name: str) -> bool:
    upper = str(name or "").upper()
    return upper.startswith(("SPELL:", "SKILL:", "SONG:", "TOME ", "TOME OF "))


# --------------------------------------------------------------------------
# E3Next pause/resume and AFollow state
# --------------------------------------------------------------------------
def advpath_loaded() -> bool:
    return tlo_int("${Plugin[MQ2AdvPath].Name.Length}") > 0


def pause_e3_logic() -> None:
    """Pause E3Next, remember AFollow state, stop following and casting."""
    if S.e3_paused:
        return
    cmd("/e3p on")
    delay(1)
    if advpath_loaded():
        S.afollow_was_paused = tlo_true("${AdvPath.Following}")
        if S.show_debug:
            if S.afollow_was_paused:
                debug("[turboLoot] PauseAFollow: Pausing /afollow (was active)")
            else:
                debug("[turboLoot] PauseAFollow: /afollow was not active, not tracking")
    else:
        # MQ2AdvPath not loaded: assume AFollow may be active, as the macro does.
        S.afollow_was_paused = True
        debug("[turboLoot] PauseAFollow: MQ2AdvPath not loaded, assuming /afollow might be active")
    cmd("/squelch /afollow off")
    delay(1)
    cmd("/stopcast")
    delay(1)
    S.e3_paused = True
    S.e3_deadline = time.monotonic() + S.e3_safety_seconds


def resume_e3_logic() -> None:
    """Resume E3Next and restore AFollow unless feigned or it was not active."""
    if not S.e3_paused:
        return
    cmd("/e3p off")
    delay(10)
    if S.afollow_was_paused:
        if tlo_true("${Me.Feigning}"):
            debug("[turboLoot] UnpauseAFollow: Skipping (currently FD)")
        else:
            debug("[turboLoot] UnpauseAFollow: Restoring /afollow (was paused by macro)")
            leader_id = tlo_int("${Group.Leader.ID}")
            if tlo_true("${Me.Grouped}") and leader_id and not tlo_int("${Target.ID}"):
                cmd(f"/target id {leader_id}")
                delay(2)
            cmd("/squelch /afollow on")
            delay(1)
        S.afollow_was_paused = False
    else:
        debug("[turboLoot] UnpauseAFollow: Skipping (afollow was not active when macro started)")
    S.e3_paused = False
    S.e3_deadline = 0.0


def e3_safety_expired() -> bool:
    return bool(S.e3_paused and S.e3_deadline and time.monotonic() >= S.e3_deadline)


# --------------------------------------------------------------------------
# Shared state
# --------------------------------------------------------------------------
class Settings:
    def __init__(self) -> None:
        self.show_debug = ini_bool("Settings", "debug") or ini_bool("Settings", "ShowDebug")
        self.loot_distance = ini_int("Settings", "lootRadiusFeet", 50) or 50
        self.final_sweep = ini_bool("Settings", "finalSweep", False)
        self.final_sweep_radius = ini_int("Settings", "finalSweepRadiusFeet", 0)
        self.enable_high_value = ini_bool("Settings", "EnableHighValue")
        self.min_loot_value = ini_int("Settings", "MinLootValue", 0)
        self.high_value_all = False
        self.loot_stackable = ini_bool("Settings", "LootStackable")
        self.min_stackable_value = ini_int("Settings", "MinStackableValue", 0)
        self.no_drop_prompt = ini("Settings", "lootNoDropPrompt")
        self.no_drop_prompt_reset = ini("Settings", "lootNoDropPromptReset")
        self.stop_when_attacked = ini_bool("Settings", "StopLootWhenAttacked")
        self.enable_sell_stackable = ini_bool("Settings", "EnableSellStackable")
        self.min_sell_stackable_value = ini_int("Settings", "MinSellStackableValue", 0)
        self.announce_looted = not ini_bool("Settings", "MuteAnnouncements", False)
        self.sell_wildcards = ini_bool("Settings", "sellWildcards")
        self.bank_wildcards = ini_bool("Settings", "bankWildcards")

        # Announce destinations (E3Next-compatible keys and aliases).
        default_method = normalize_announce_method(ini("Settings", "announceDefaultTo"))
        if not default_method or default_method.upper() in ("0", "OFF", "NULL"):
            default_method = "echo"
        self.announce_default_to = default_method
        self.announce_method = resolve_announce_method(
            ini("Settings", "lootAnnounceMethod"),
            ini("Settings", "announceMethod"),
            ini("Settings", "announceLootTo") or ini("Settings", "announceDestroyTo"),
            default_method,
        )
        self.announce_bank_sell = resolve_announce_method(
            ini("Settings", "bankSellTributeAnnounceMethod"),
            ini("Settings", "announceBankSell"),
            ini("Settings", "announceBankSellTributeTo"),
            default_method,
        )

        # E3Next / AFollow pause state.
        self.e3_paused = False
        self.afollow_was_paused = False
        self.e3_deadline = 0.0
        self.e3_safety_seconds = 600.0

        # counters / runtime flags
        self.did_loot = False
        self.did_loot_this_corpse = False
        self.skip = False
        self.lore_blocked = False
        self.lore_blocked_name = ""
        self.lore_attempt_name = ""
        self.lore_denied_names: set[str] = set()
        self.items_looted = 0
        self.items_skipped = 0
        self.items_ignored = 0
        self.items_destroyed = 0
        self.items_sold = 0
        self.items_banked = 0
        self.corpses_processed = 0
        self.sell_total_copper = 0
        self.platinum_gain = 0
        self.alert_index = 1
        self.max_loot_retries = 10
        self.loot_slot = 0
        self.loot_name = ""
        self.item_limit = ""
        self.item_limit_upper = ""
        self.item_value = 0


S = Settings()


# --------------------------------------------------------------------------
# Events
# --------------------------------------------------------------------------
EVENTS = [
    ("Unlootable", "You may not loot this corpse at this time."),
    ("TooFar", "You are too far away to loot that corpse."),
    ("CursorOccupied", "You may not loot an item while you have an item on your cursor."),
    ("LoreAlreadyPossess", "You cannot pick up #1# because it is a lore item you already possess#*#"),
    ("LoreAlreadyPossessNoName", "You already possess that item#*#"),
    ("LoreAlreadyHaveOne", "You cannot loot this Lore Item. You already have one#*#"),
    ("LoreAlreadyHaveOneExact", "You cannot loot this Lore Item. You already have one."),
    ("LoreDeniedGeneric", "You cannot loot this Lore Item#*#"),
]


def on_lore_blocked(*args) -> None:
    S.lore_blocked = True
    name = ""
    for a in args:
        if a and str(a).strip():
            name = str(a).strip().rstrip(".,!?;:")
            break
    if name:
        S.lore_blocked_name = name
        S.lore_attempt_name = name
        S.lore_denied_names.add(name.upper())


def on_cursor_occupied(*_args) -> None:
    force_clear_cursor()


def on_unlootable(*_args) -> None:
    debug(f"{TL_TAG} \\arCorpse is not lootable yet.")


def on_too_far(*_args) -> None:
    debug(f"{TL_TAG} \\arToo far from corpse.")


def register_events() -> None:
    for name, pattern in EVENTS:
        try:
            cb = on_cursor_occupied if name == "CursorOccupied" else on_too_far if name == "TooFar" else on_unlootable if name == "Unlootable" else on_lore_blocked
            mq.register_event(name, pattern, cb)
        except Exception as exc:
            debug(f"{TL_TAG} event {name} not registered: {exc}")


def unregister_events() -> None:
    for name, _ in EVENTS:
        try:
            mq.unregister_event(name)
        except Exception:
            pass


# --------------------------------------------------------------------------
# Window helpers
# --------------------------------------------------------------------------
def handle_quantity_window() -> None:
    if window_open("QuantityWnd"):
        cmd("/notify QuantityWnd QTYW_Accept_Button leftmouseup")
        wait_until(lambda: not window_open("QuantityWnd"), 10)


def handle_confirmation() -> None:
    """Accept the No Drop confirmation if it is up (rune/yes button)."""
    if window_open("ConfirmationDialogBox"):
        cmd("/notify ConfirmationDialogBox No_Button leftmouseup")


def force_clear_cursor() -> None:
    if not cursor_id():
        return
    if not window_open("InventoryWindow"):
        cmd("/keypress i")
        wait_until(lambda: window_open("InventoryWindow"), 10)
    if window_open("InventoryWindow"):
        cmd("/notify InventoryWindow IW_CharacterView leftmouseup")
        wait_until(lambda: not cursor_id(), 10)
    if cursor_id():
        cmd("/autoinventory")
        wait_until(lambda: not cursor_id(), 10)


def try_close_loot() -> None:
    if window_open("LootWnd"):
        cmd("/notify LootWnd DoneButton leftmouseup")


def close_bags() -> None:
    for _ in range(12):
        if not window_open("InventoryWindow"):
            break
        cmd("/notify InventoryWindow IW_CloseButton leftmouseup")
        mq.delay(100)
    if window_open("LootWnd"):
        try_close_loot()
        mq.delay(100)


# --------------------------------------------------------------------------
# Item rules
# --------------------------------------------------------------------------
def item_limit_for(name: str) -> str:
    """Look up ItemLimits for exact name, UPPER, then lower.  SKIP -> IGNORE."""
    limit = ""
    for key in (name, name.upper(), name.lower()):
        v = ini("ItemLimits", key)
        if v:
            limit = v
            break
    limit_upper = limit.upper().replace(" ", "")
    if limit_upper == "SKIP":
        limit_upper = "IGNORE"
    if not limit_upper or limit_upper == "NULL" or limit_upper == "0":
        return ""
    return limit


def count_have(name: str) -> int:
    return tlo_int(f"${{FindItemCount[={name}]}}") + tlo_int(f"${{FindItemBankCount[={name}]}}")


def corpse_item(slot: int, field: str = "Name") -> str:
    return tlo("${Corpse.Item[" + str(slot) + "]." + field + "}")


def corpse_item_id(slot: int) -> int:
    return tlo_int(f"${{Corpse.Item[{slot}].ID}}")


def item_link(slot: int) -> str:
    return corpse_item(slot, "ItemLink[CLICKABLE]")


def announce_loot(kind: str, slot: int) -> None:
    if not (S.show_debug or S.announce_looted):
        return
    method = S.announce_method
    if kind == "SELL":
        announce(method, f"{TL_TAG} \\ag[SELL] {item_link(slot)} \\at(ID: {tlo('${Target.ID}')})")
    elif kind == "BANK":
        announce(method, f"{TL_TAG} \\ap[BANK] {item_link(slot)} \\at(ID: {tlo('${Target.ID}')})")
    elif kind == "WILD":
        announce(method, f"{TL_TAG} \\at[WILD] {item_link(slot)} \\at(ID: {tlo('${Target.ID}')})")
    elif kind == "VALUE":
        pass
    else:
        announce(method, f"{TL_TAG} \\ag[LOOT] {item_link(slot)}")


# --------------------------------------------------------------------------
# Looting primitives
# --------------------------------------------------------------------------
def handle_lore_blocked(slot: int, name: str) -> None:
    S.lore_denied_names.add(name.upper())
    S.items_skipped += 1
    debug(f"{TL_TAG} \\ao[SKIP] {item_link(slot)} \\at(Lore block: {name})")
    S.lore_blocked = False
    S.lore_blocked_name = ""


def loot_item(slot: int, max_count: int = 999999) -> bool:
    """Click a corpse item into inventory.  Returns True if taken/attempted ok."""
    name = corpse_item(slot, "Name")
    if not name:
        return False
    S.lore_attempt_name = name
    for _ in range(S.max_loot_retries):
        if cursor_id():
            force_clear_cursor()
        cmd(f"/shiftkey /itemnotify loot{slot} leftmouseup")
        mq.do_events()
        if not corpse_item_id(slot):
            S.items_looted += 1
            return True
        wait_until(lambda: bool(cursor_id()) or not corpse_item_id(slot) or S.lore_blocked, 10)
        mq.do_events()
        if window_open("QuantityWnd"):
            handle_quantity_window()
        if window_open("ConfirmationDialogBox"):
            handle_confirmation()
        if S.lore_blocked:
            if S.lore_blocked_name and S.lore_blocked_name.upper() != name.upper():
                S.lore_blocked = False
                S.lore_blocked_name = ""
            else:
                handle_lore_blocked(slot, name)
                return False
        if not corpse_item_id(slot) or cursor_id():
            S.items_looted += 1
            mq.do_events()
            if cursor_id():
                force_clear_cursor()
            return True
    debug(f"{TL_TAG} \\arGave up looting {name} after {S.max_loot_retries} tries.")
    return False


def loot_and_destroy(slot: int, name: str) -> None:
    for _ in range(S.max_loot_retries):
        if not corpse_item_id(slot):
            return
        cmd(f"/shiftkey /itemnotify loot{slot} leftmouseup")
        wait_until(lambda: bool(cursor_id()), 10)
        if window_open("ConfirmationDialogBox"):
            handle_confirmation()
        if cursor_id():
            cmd("/destroy")
            wait_until(lambda: not cursor_id(), 10)
            S.items_destroyed += 1
            return
    debug(f"{TL_TAG} \\ar[DESTROY] {name} - failed after {S.max_loot_retries} tries.")


def handle_high_value(slot: int, name: str) -> None:
    """Loot an item purely because of its vendor value / stackable setting."""
    if name.upper() in S.lore_denied_names and tlo_true(f"${{Corpse.Item[{slot}].Lore}}"):
        S.items_skipped += 1
        return
    announce_loot("VALUE", slot)
    loot_item(slot)


def should_high_value(slot: int) -> bool:
    if not S.enable_high_value:
        return False
    stackable = tlo_true(f"${{Corpse.Item[{slot}].Stackable}}")
    if stackable:
        if not S.loot_stackable:
            return False
        return S.item_value >= S.min_stackable_value
    return S.high_value_all or (S.min_loot_value > 0 and S.item_value >= S.min_loot_value)


# --------------------------------------------------------------------------
# Item processing loop (mirrors :processItems)
# --------------------------------------------------------------------------
def process_items() -> None:
    total = tlo_int("${Corpse.Items}")
    for slot in range(1, total + 1):
        mq.do_events()
        if S.lore_blocked:
            debug(f"{TL_TAG} Lore block carried over at slot {slot}")
            S.lore_blocked = False
            S.lore_blocked_name = ""
        if not corpse_item_id(slot):
            continue
        S.loot_slot = slot
        name = corpse_item(slot, "Name")
        if not name or name.upper() == "NULL":
            continue
        S.loot_name = name
        S.item_value = tlo_int(f"${{Corpse.Item[{slot}].Value}}") // 1000
        S.item_limit = item_limit_for(name)
        S.item_limit_upper = S.item_limit.upper().replace(" ", "")
        if S.item_limit_upper == "SKIP":
            S.item_limit_upper = "IGNORE"

        if S.item_limit_upper == "IGNORE":
            debug(f"{TL_TAG} \\aw[IGNORE] {item_link(slot)} \\at(ID: {tlo('${Target.ID}')})")
            S.items_ignored += 1
            continue

        if S.item_limit_upper == "DESTROY":
            if S.show_debug:
                say(f"{TL_TAG} \\ar[DESTROY] {item_link(slot)} \\at(ID: {tlo('${Target.ID}')})")
            loot_and_destroy(slot, name)
            if S.skip:
                break
            if not corpse_item_id(slot):
                S.did_loot_this_corpse = True
            continue

        # Lore check: already have one?
        if tlo_true(f"${{Corpse.Item[{slot}].Lore}}"):
            if count_have(name) >= 1:
                S.items_skipped += 1
                debug(f"{TL_TAG} \\ao[SKIP] {item_link(slot)} \\at(Already have)")
                continue

        # Wildcard items (SPELL:, SKILL:, SONG:, TOME, TOME OF) are always
        # looted unless explicitly IGNORE/DESTROY (handled above), like the
        # original macro.
        if is_wildcard_item(name):
            S.item_limit = "ALL"
            S.item_limit_upper = "WILD"
            debug(f"[DEBUG] Wildcard item detected: {name} - itemLimit from INI: \"{S.item_limit}\"")
            announce_loot("WILD", slot)
            loot_item(slot)
            if S.skip:
                break
            if not corpse_item_id(slot):
                S.did_loot_this_corpse = True
            continue

        # High value / stackable auto-loot
        if should_high_value(slot):
            handle_high_value(slot, name)
            if S.skip:
                break
            if not corpse_item_id(slot):
                S.did_loot_this_corpse = True
            continue

        upper = S.item_limit_upper
        if upper in ("ALL", "SELL", "KEEP", "BANK"):
            announce_loot(upper if upper in ("SELL", "BANK") else "LOOT", slot)
            loot_item(slot)
            if S.skip:
                break
            if not corpse_item_id(slot):
                S.did_loot_this_corpse = True
            continue

        if upper.isdigit() and int(upper) > 0:
            have = count_have(name)
            if have >= int(upper):
                S.items_skipped += 1
                debug(f"{TL_TAG} \\ar*** LIMIT REACHED ***\\aw {have}/{upper} {name}")
                continue
            announce_loot("LOOT", slot)
            loot_item(slot)
            if S.skip:
                break
            if not corpse_item_id(slot):
                S.did_loot_this_corpse = True
            continue

        # Not listed in ItemLimits and not high value -> skip.
        S.items_skipped += 1
        debug(f"{TL_TAG} \\ao[SKIP] {item_link(slot)} \\at(Not in ItemLimits)")


# --------------------------------------------------------------------------
# Main corpse loop
# --------------------------------------------------------------------------
def spawn_count(corpses: bool = True, radius: int = 0, exclude_alert: bool = False) -> int:
    r = radius or S.loot_distance
    base = "npccorpse"
    if corpses and exclude_alert:
        return tlo_int(f"${{SpawnCount[{base} noalert 1 radius {r}]}}")
    return tlo_int(f"${{SpawnCount[{base} radius {r}]}}")


def find_and_open_corpse(radius: int) -> bool:
    cmd(f"/target npccorpse noalert {S.alert_index} radius {radius}")
    mq.do_events()
    if not tlo_int("${Target.ID}") or not tlo_true("${Target.Type.Equal[Corpse]}"):
        return False
    if tlo_int("${Target.Distance}") > radius:
        cmd("/target clear")
        return False

    # Walk closer if needed.
    tries = 0
    while tlo_int("${Target.Distance}") > 10:
        if tlo_true("${Me.Feigning}"):
            say(f"{TL_TAG} \\ar[FEIGNED] Currently FD and not looting")
            return False
        tries += 1
        if tries > 30:
            if tlo_int("${Target.Distance}") > 15:
                cmd(f"/alert add {S.alert_index} id {tlo('${Target.ID}')}")
            cmd("/target clear")
            return False
        cmd("/face fast")
        cmd("/keypress forward hold")
        mq.delay(500)
        cmd("/keypress forward")
        mq.delay(100)

    cmd("/face fast")
    corpse_id = tlo("${Target.ID}")
    cmd("/loot")
    wait_until(lambda: window_open("LootWnd"), 10)
    mq.do_events()
    if not window_open("LootWnd"):
        debug(f"{TL_TAG} Loot window failed to open for corpse {corpse_id}, retrying...")
        cmd("/keypress forward hold")
        delay(2)
        cmd("/keypress forward")
        delay(1)
        cmd("/loot")
        wait_until(lambda: window_open("LootWnd"), 10)
        mq.do_events()
    if not window_open("LootWnd"):
        say(f"{TL_TAG} \\arLoot window still failed for corpse {corpse_id}; trying later.")
        cmd("/target clear")
        return False

    if S.no_drop_prompt:
        cmd(f"/lootnodrop {S.no_drop_prompt}")
    return True


def inventory_free() -> bool:
    # Me.FreeInventory is TRUE when at least one free top-level slot exists.
    return tlo_true("${Me.FreeInventory}")


def begin_looting() -> None:
    cmd("/hidecorpse looted")
    cmd("/afollow off")
    S.did_loot = False
    sweep_distance = S.loot_distance
    if 0 < S.final_sweep_radius < sweep_distance:
        sweep_distance = S.final_sweep_radius
    final_sweep_done = False
    final_sweep_needed = False
    loot_radius = S.loot_distance
    iterations = 0

    while iterations < 5000:
        iterations += 1
        if e3_safety_expired():
            say(f"{TL_TAG} \\arSAFETY NET: Macro still running after 10 minutes - resuming E3Next (/e3p off).")
            resume_e3_logic()
            break
        cmd("/afollow off")
        mq.do_events()

        if S.stop_when_attacked and tlo_int(f"${{SpawnCount[npc radius {loot_radius} los playerstate 4]}}"):
            say(f"{TL_TAG} \\arStopping loot: mobs nearby.")
            break

        if spawn_count(radius=loot_radius) == 0:
            if not S.did_loot:
                cmd("/hidecorpse all")
                delay(1)
                cmd("/hidecorpse none")
                delay(1)
                cmd("#corpsefix")
                delay(1)
                if spawn_count(radius=loot_radius) > 0:
                    continue
            break

        if spawn_count(radius=loot_radius, exclude_alert=True) == 0:
            # Remaining corpses are marked "noalert" (e.g. unreachable).
            if S.final_sweep and final_sweep_needed and not final_sweep_done:
                final_sweep_done = True
                loot_radius = sweep_distance
                cmd(f"/alert clear {S.alert_index}")
                continue
            break

        if not inventory_free():
            say(f"{TL_TAG} \\arMy Inventory is full!! Exiting.")
            break

        if not find_and_open_corpse(loot_radius):
            continue

        total = tlo_int("${Corpse.Items}")
        if total <= 0:
            try_close_loot()
            delay(1)
            continue

        S.did_loot_this_corpse = False
        S.corpses_processed += 1
        process_items()
        S.did_loot = S.did_loot or S.did_loot_this_corpse
        S.skip = False
        S.lore_blocked = False
        S.lore_blocked_name = ""

        close_tries = 0
        while window_open("LootWnd") and close_tries < 10:
            close_tries += 1
            try_close_loot()
            delay(1)
            mq.do_events()
        if window_open("LootWnd"):
            say(f"{TL_TAG} \\arCould not close loot window; exiting.")
            break

    say(f"{TL_TAG} Looted {S.items_looted} items from {S.corpses_processed} corpses "
        f"(ignored {S.items_ignored}, skipped {S.items_skipped}, destroyed {S.items_destroyed}).")


def do_loot_mode() -> None:
    if tlo_true("${Me.Feigning}"):
        say(f"{TL_TAG} \\ar[FEIGNED] Currently FD and not looting")
        return
    if spawn_count() == 0:
        # Try a corpse refresh, same as the macro.
        for _ in range(2):
            cmd("/hidecorpse all")
            delay(1)
            cmd("/hidecorpse none")
            delay(1)
            cmd("#corpsefix")
            delay(1)
            if spawn_count() > 0:
                break
        if spawn_count() == 0:
            say(f"{TL_TAG} No lootable corpses nearby.")
            return
    pause_e3_logic()
    begin_looting()


# --------------------------------------------------------------------------
# Inventory mode scanning (sell / bank / destroy / report)
# --------------------------------------------------------------------------
def iter_inventory():
    """Yield (pack, slot, name, value_pp, stackable, item_id) for pack items.

    pack 0 is main inventory (23 slots); packs 1..10 are bag slots.
    """
    for slot in range(1, 24):
        name = tlo(f"${{Me.Inventory[{slot}].Name}}")
        if name and name.upper() != "NULL":
            yield (0, slot, name, tlo_int(f"${{Me.Inventory[{slot}].Value}}") // 1000,
                   tlo_true(f"${{Me.Inventory[{slot}].Stackable}}"), tlo_int(f"${{Me.Inventory[{slot}].ID}}"))
    for pack in range(1, 11):
        size = tlo_int(f"${{Me.Inventory[pack{pack}].Container}}")
        if size <= 0:
            continue
        for slot in range(1, min(size, 10) + 1):
            base = f"${{Me.Inventory[pack{pack}].Item[{slot}]"
            name = tlo(base + ".Name}")
            if name and name.upper() != "NULL":
                yield (pack, slot, name, tlo_int(base + ".Value}") // 1000,
                       tlo_true(base + ".Stackable}"), tlo_int(base + ".ID}"))


def pick_up_from_slot(pack: int, slot: int) -> bool:
    if cursor_id():
        force_clear_cursor()
    if pack == 0:
        cmd(f"/shiftkey /itemnotify {slot} leftmouseup")
    else:
        cmd(f"/shiftkey /itemnotify in pack{pack} {slot} leftmouseup")
    wait_until(lambda: bool(cursor_id()), 20)
    if window_open("QuantityWnd"):
        handle_quantity_window()
    return bool(cursor_id())


def auto_sell(dry_run: bool = False) -> None:
    if not dry_run and not window_open("MerchantWnd"):
        say(f"{TL_TAG} \\arOpen a merchant window before running sell.")
        return
    S.items_sold = 0
    S.sell_total_copper = 0
    for pack, slot, name, value_pp, stackable, _ in iter_inventory():
        upper = item_limit_for(name).upper().replace(" ", "")
        should_sell = upper == "SELL"
        wildcard = is_wildcard_item(name)
        protected = upper in ("KEEP", "ALL", "IGNORE", "BANK", "TRIBUTE") or (
            upper.isdigit() and int(upper) > 0
        )
        if not should_sell and S.sell_wildcards and wildcard and not protected:
            should_sell = True
        if (not should_sell and S.enable_sell_stackable and stackable
                and (not wildcard or S.sell_wildcards)
                and value_pp >= S.min_sell_stackable_value):
            should_sell = True
        if not should_sell:
            continue
        if dry_run:
            announce_bank_sell(f"{TL_TAG} \\ay[SELL PREVIEW] {name} ({value_pp}pp)")
            S.items_sold += 1
            S.sell_total_copper += value_pp * 1000
            continue
        if not pick_up_from_slot(pack, slot):
            continue
        cmd("/notify MerchantWnd MW_Sell_Button leftmouseup")
        wait_until(lambda: not cursor_id() or tlo_true("${Window[ConfirmationDialogBox].Open}"), 20)
        if window_open("QuantityWnd"):
            handle_quantity_window()
        if window_open("ConfirmationDialogBox"):
            handle_confirmation()
        if cursor_id():
            force_clear_cursor()
        S.items_sold += 1
        S.sell_total_copper += value_pp * 1000
        announce_bank_sell(f"{TL_TAG} \\ag[SELL] {name} ({value_pp}pp)")
    pp = S.sell_total_copper // 1000
    while window_open("MerchantWnd"):
        cmd("/notify MerchantWnd MW_Done_Button leftmouseup")
        mq.delay(200)
        break
    announce_bank_sell(f"{TL_TAG} Sold {S.items_sold} items for about {pp}pp.")


def auto_bank() -> None:
    if not window_open("BigBankWnd"):
        say(f"{TL_TAG} \\arOpen your bank window before running bank.")
        return
    S.items_banked = 0
    for pack, slot, name, value_pp, stackable, _ in iter_inventory():
        upper = item_limit_for(name).upper().replace(" ", "")
        should_bank = upper == "BANK"
        if (not should_bank and S.bank_wildcards and is_wildcard_item(name)
                and upper not in ("KEEP", "ALL", "IGNORE", "SELL", "TRIBUTE")):
            should_bank = True
            debug(f"[AutoBank] Wildcard match: {name} -> BANK")
        if not should_bank:
            continue
        if not pick_up_from_slot(pack, slot):
            continue
        cmd("/notify BigBankWnd BIGB_AutoButton leftmouseup")
        wait_until(lambda: not cursor_id(), 20)
        if cursor_id():
            force_clear_cursor()
        else:
            S.items_banked += 1
            announce_bank_sell(f"{TL_TAG} \\ap[BANK] {name}")
    announce_bank_sell(f"{TL_TAG} Banked {S.items_banked} items.")


def auto_destroy() -> None:
    S.items_destroyed = 0
    for pack, slot, name, value_pp, stackable, _ in iter_inventory():
        if item_limit_for(name).upper().replace(" ", "") != "DESTROY":
            continue
        if not pick_up_from_slot(pack, slot):
            continue
        cmd("/destroy")
        wait_until(lambda: not cursor_id(), 20)
        if cursor_id():
            force_clear_cursor()
        else:
            S.items_destroyed += 1
            announce_bank_sell(f"{TL_TAG} \\ar[DESTROY] {name}")
    announce_bank_sell(f"{TL_TAG} Destroyed {S.items_destroyed} items.")


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def print_help() -> None:
    say(f"{TL_TAG} TurboLoot.macpy commands:")
    say("  /python run TurboLoot                - loot nearby corpses")
    say("  /python run TurboLoot sell [dryrun]  - sell SELL items (merchant open)")
    say("  /python run TurboLoot report         - preview sales without selling")
    say("  /python run TurboLoot bank           - bank BANK items (bank open)")
    say("  /python run TurboLoot destroy        - destroy DESTROY items")
    say("  /python run TurboLoot help           - this help")


def main() -> None:
    args = [a.upper() for a in mq.get_args()]
    mode = args[0] if args else ""
    dry_run = len(args) > 1 and args[1] in ("DRYRUN", "DRY", "PREVIEW", "--DRYRUN")

    register_events()
    try:
        if mode in ("HELP", "COMMANDS", "CMDS", "?"):
            print_help()
            return
        if mode == "SELL":
            auto_sell(dry_run)
            return
        if mode in ("REPORT", "DRYRUN", "DRY", "PREVIEW"):
            auto_sell(True)
            return
        if mode == "BANK":
            auto_bank()
            return
        if mode == "DESTROY":
            auto_destroy()
            return
        if mode == "TRIBUTE" or mode == "UNLOAD":
            say(f"{TL_TAG} \\arTribute/unload modes are not ported yet; use bank, sell, or destroy.")
            return
        do_loot_mode()
    finally:
        close_bags()
        resume_e3_logic()
        unregister_events()
        try:
            mq.cmd("/lootnodrop always")
        except Exception:
            pass


if __name__ == "__main__":
    main()
