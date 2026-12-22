"""Reads a Deriv Bot strategy file (XML) and says what its blocks do after a loss and what stops the bot.

Run:  python check_bot.py my-bot.xml
The file is only read. Nothing is run, changed, sent or downloaded.

The idea: set the current stake to 1 and the last contract to a loss of 1, then work out what the blocks make of the
next stake. The same check runs in the browser on https://algodevelop.com/deriv-bot-builder/"""
import math
import re
import sys
import xml.etree.ElementTree as ET

MAX_SIZE = 5_000_000
NAN = math.nan
# What people call their variables, in English, Portuguese and Spanish.
LOSS = re.compile(r"loss|lose|loose|perda|preju|p[eéÉ]rdida|\bsl\b|stop(?!.{0,6}(win|gain|lucro|profit|meta|ganho))", re.I | re.A)
RESULT = re.compile(r"total|lucro|profit|saldo|balance|banca|pnl|resultado", re.I)
STAKE_LIST = re.compile(r"\s*\d+(\.\d+)?(\s*[,;]\s*\d+(\.\d+)?){3,}\s*", re.A)
EVENTS = {"trade", "trade_definition", "before_purchase", "during_purchase", "after_purchase", "tick_analysis",
          "procedures_defreturn", "procedures_defnoreturn"}
# Block names in Deriv's public bot code, github.com/deriv-com/trading-bot-template, read on 22 December 2026.
BLOCKS = set("""
    accumulator_take_profit after_purchase ask_price balance barrier_offset bb_statement bba_statement before_purchase
    block_holder check_direction check_sell console contract_check_result controls_flow_statements controls_for controls_forEach
    controls_if controls_repeat controls_repeat_ext controls_whileUntil during_purchase ema_statement emaa_statement epoch
    fast_ema_period get_ohlc input_list is_candle_black lastDigitList last_digit lists_create_with lists_getIndex lists_getSublist
    lists_indexOf lists_isEmpty lists_length lists_repeat lists_setIndex lists_sort lists_split lists_statement loader
    logic_boolean logic_compare logic_negate logic_null logic_operation logic_ternary macda_statement math_arithmetic math_change
    math_constant math_constrain math_modulo math_number math_number_positive math_number_property math_on_list math_random_float
    math_random_int math_round math_single math_trig multiplier_stop_loss multiplier_take_profit notify notify_telegram ohlc
    ohlc_values ohlc_values_in_list payout period procedures_callnoreturn procedures_callreturn procedures_defnoreturn
    procedures_defreturn procedures_ifreturn purchase read_details read_ohlc read_ohlc_obj rsi_statement rsia_statement
    sell_at_market sell_price signal_ema_period slow_ema_period sma_statement smaa_statement stat stat_list
    std_dev_multiplier_down std_dev_multiplier_up text text_append text_changeCase text_charAt text_getSubstring text_indexOf
    text_isEmpty text_join text_length text_print text_prompt_ext text_statement text_trim tick tick_analysis tick_delay
    tick_string ticks ticks_string timeout todatetime total_profit total_profit_string total_runs totimestamp trade_again
    trade_definition trade_definition_accumulator trade_definition_candleinterval trade_definition_contracttype
    trade_definition_market trade_definition_multiplier trade_definition_restartbuysell trade_definition_restartonerror
    trade_definition_tradeoptions trade_definition_tradeoptions_payout trade_definition_tradetype useless_block variables_get
    variables_set
""".split())
OLD_BLOCKS = set("bb bba ema emaa macda market rsi rsia sma smaa trade tradeOptions".split())  # older format, converted on import


# Small readers for Blockly XML. All of them accept None and then find nothing.
def kind(b): return "" if b is None else b.get("type", "")
def inner(el, tag): return [] if el is None else [e for e in el.iter(tag) if e is not el]
def kids(el, tag): return [] if el is None else [e for e in el if e.tag == tag]
def text_of(el): return "".join(el.itertext()).strip()
def own(b, name): return next((text_of(f) for f in kids(b, "field") if f.get("name") == name), "")
def deep(el, name): return next((text_of(f) for f in inner(el, "field") if f.get("name") == name), "")
def slot(b, name): return next((v for v in kids(b, "value") if v.get("name") == name), None)
def first(v): return next(iter(kids(v, "block") + kids(v, "shadow")), None)
def put(b, name): return first(slot(b, name))
def inside(b): return [] if b is None else [b, *inner(b, "block"), *inner(b, "shadow")]
def has(b, name): return any(kind(x) == name for x in inside(b))
def names(b): return [n for n in (own(x, "VAR") for x in inside(b)) if n]
def called(b): return next((m.get("name") for m in kids(b, "mutation")), None)


def number(text):
    """The number at the start of the text, or NaN."""
    m = re.match(r"[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?", text, re.I | re.A)
    return float(m[0]) if m else NAN


def check(text):
    """What the blocks do, as a dict, or {"error": reason}."""
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
        return {"error": "This is a web page or has a DOCTYPE, so it is not a bot file. Save the XML file itself."}
    try:
        root = ET.fromstring(text.lstrip("\ufeff").strip())
    except ET.ParseError:
        return {"error": "This is not complete XML. Copy the whole file, from the first tag to the last."}
    for e in root.iter():
        e.tag = e.tag.rsplit("}", 1)[-1]  # without the namespace
    up = {child: parent for parent in root.iter() for child in parent}
    blocks = inner(root, "block")
    if root.tag != "xml" or not any(kind(b) in ("trade", "trade_definition", "purchase") for b in blocks):
        return {"error": "No trade or purchase block found, so this does not look like a Deriv Bot strategy."}

    def around(b):
        """The blocks around b from the inside out, each with the slot that b sits in, and the block on top of the stack."""
        out = []
        while True:
            p = up.get(b)
            while p is not None and p.tag == "next":  # blocks chained with <next> share one holder
                b = up[p]
                p = up.get(b)
            if p is None or p.tag not in ("value", "statement") or p not in up:
                return out, b
            b = up[p]
            out.append((b, p.get("name", "")))

    def runs(b):  # switched-off blocks and loose stacks do nothing
        outer, top = around(b)
        return kind(top) in EVENTS and all(x.get("disabled") != "true" for x in [b] + [o for o, _ in outer])

    def event(b): return kind(around(b)[1])

    def branch(b):
        """'win' if the block only runs after a win, 'loss' if only after a loss, otherwise ''."""
        for outer, name in around(b)[0]:
            if kind(outer) == "controls_if":
                do = re.fullmatch(r"DO(\d+)", name)
                test = slot(outer, "IF" + (do[1] if do else "0"))
                asks_for = next((own(x, "CHECK_RESULT").lower() for x in inner(test, "block") if kind(x) == "contract_check_result"), None)
                if asks_for is not None:
                    won = ("win" in asks_for) != has(first(test), "logic_negate")
                    return "win" if won == bool(do) else "loss"
        return ""

    live = [b for b in blocks if runs(b)]
    def by(pattern): return [b for b in live if re.match(pattern, kind(b))]
    sets, changes = by("variables_set$"), by("(variables_set|math_change)$")
    options = [b for b in live if slot(b, "AMOUNT") is not None]
    functions = {own(b, "NAME"): put(b, "RETURN") for b in by("procedures_defreturn$")}

    # Plain numbers per variable, and the variables that hold the stake or a copy of it.
    numbers, copies, sums, stake, first_stake, asks = {}, [], set(), [], None, False

    def note(name, v):
        nonlocal asks
        if kind(v) == "math_number":
            numbers.setdefault(name, []).append(number(own(v, "NUM")))
        elif kind(v) == "math_single" and own(v, "OP") == "NEG" and kind(put(v, "NUM")) == "math_number":
            numbers.setdefault(name, []).append(-number(deep(v, "NUM")))
        elif kind(v) == "variables_get":
            copies.append((name, own(v, "VAR")))
        elif has(v, "text_prompt_ext"):
            asks = True
        elif LOSS.search(name) and has(v, "math_arithmetic"):
            sums.add(name)  # the money lost so far

    for b in sets:
        note(own(b, "VAR"), put(b, "VALUE"))
    for b in by("procedures_call"):  # values handed to a function
        for m in kids(b, "mutation"):
            for i, a in enumerate(kids(m, "arg")):
                note(a.get("name", ""), put(b, f"ARG{i}"))
    for name in numbers:
        numbers[name] = [x for x in numbers[name] if x == x]
    numbers = {name: found for name, found in numbers.items() if found}
    for b in options:
        amount = put(b, "AMOUNT")
        lists = [n for x in inside(amount) if kind(x).startswith("lists_get") for n in names(put(x, "AT"))]
        found = names(amount) + [n for x in inside(amount) if kind(x) == "procedures_callreturn" for n in names(functions.get(called(x)))]
        stake += [n for n in found if n not in lists]
        if kind(amount) == "math_number" and first_stake is None:
            first_stake = number(own(amount, "NUM"))
    grew = True
    while grew:
        grew = False
        for a, b in copies:
            if (a in stake) != (b in stake):
                stake.append(b if a in stake else a)
                grew = True
            if b in numbers and a not in numbers:
                numbers[a] = numbers[b]
                grew = True
    if not any(has(put(b, "AMOUNT"), "math_arithmetic") for b in options):
        at_start = [put(b, "VALUE") for b in sets if own(b, "VAR") in stake and event(b).startswith("trade")]
        found = [number(own(v, "NUM")) for v in at_start if kind(v) == "math_number"] + [numbers[n][0] for n in stake if n in numbers]
        if first_stake is None and found:
            first_stake = found[0]

    def result_of(b): return any(kind(x) == "read_details" and own(x, "DETAIL_INDEX") == "4" for x in inside(b))
    for b in changes:  # running totals of the results
        if own(b, "VAR") not in stake and result_of(b) and has(first(slot(b, "VALUE") if slot(b, "VALUE") is not None else slot(b, "DELTA")), "read_details"):
            sums.add(own(b, "VAR"))

    def value(b, depth=0):
        """The number that a block gives if the stake is 1 and the last contract lost 1. NaN if the file does not say."""
        t, op, name = kind(b), own(b, "OP"), own(b, "VAR")
        def part(slot_name): return value(put(b, slot_name), depth)
        if t in ("math_number", "math_number_positive"):
            return number(own(b, "NUM"))
        if t == "variables_get":
            return 1.0 if name in stake else NAN if name in sums else max(numbers.get(name, [NAN]))
        if t == "read_details":
            return {"4": -1.0, "2": 1.0}.get(own(b, "DETAIL_INDEX"), NAN)  # 4 is the result, 2 is the price paid
        if t == "procedures_callreturn":
            return value(functions.get(called(b)), depth + 1) if depth < 5 else NAN
        if t == "math_round":
            return part("NUM")
        if t == "math_constrain":
            return part("VALUE")
        if t == "math_single":
            return abs(part("NUM")) if op == "ABS" else -part("NUM") if op == "NEG" else NAN
        if t == "logic_ternary":
            known = [x for x in (part("THEN"), part("ELSE")) if x == x]
            return max(known) if len(known) == 2 or known and known[0] > 1.001 else NAN
        if t == "math_arithmetic":
            x, y = part("A"), part("B")
            if op == "POWER":  # a factor to the power of the number of losses: one more step
                return x if x > 1 else NAN
            return x + y if op == "ADD" else x - y if op == "MINUS" else x * y if op == "MULTIPLY" else x / y if y else NAN
        return NAN

    # What a loss does to the stake: the factors that were found, and whether there is a rule whose size stays open.
    factors, is_open = [], False

    def grows(g):
        nonlocal is_open
        if 1.001 < g < 1001:
            factors.append(g)
        elif g != g:
            is_open = True

    for b in changes:
        is_set = kind(b) == "variables_set"
        v = put(b, "VALUE" if is_set else "DELTA")
        if own(b, "VAR") not in stake or v is None:
            continue
        uses = inside(v)
        is_sum = has(v, "math_arithmetic")
        if branch(b) == "win":  # a win that starts to win back a sum of losses
            if is_set and is_sum and any(own(x, "OP") == "MULTIPLY" for x in uses) and any(LOSS.search(n) and n not in stake for n in names(v)):
                is_open = True
            continue
        linked = any(kind(x) in ("read_details", "total_profit") for x in uses) or any(n in stake or n in sums for n in names(v))
        if not is_set or is_sum and linked:
            grows(value(v) + (0 if is_set else 1))

    # Stakes written out as plain numbers, one for every loss, or picked by a counter that goes up after a loss.
    counters = set()
    for b in changes:
        name, is_change = own(b, "VAR"), kind(b) == "math_change"
        v = put(b, "DELTA" if is_change else "VALUE")
        if name not in stake and v is not None and branch(b) == "loss":
            if not 0 >= value(v) if is_change else has(v, "math_arithmetic") and name in names(v):
                counters.add(name)

    def by_counter(b):
        for outer, name in around(b)[0]:
            if kind(outer) == "controls_if":
                do = re.fullmatch(r"DO(\d+)", name)
                tests = [slot(outer, "IF" + do[1])] if do else kids(outer, "value")
                if any(n in counters for v in tests for n in names(first(v))):
                    return True
        return False

    def plain(v): return value(v) if v is not None and all(re.match("math_(number|arithmetic)", kind(x)) for x in inside(v)) else 0
    steps = [plain(put(b, "VALUE")) for b in sets if own(b, "VAR") in stake and branch(b) != "win"
             and (branch(b) == "loss" or event(b) == "after_purchase" or by_counter(b))]
    steps += [plain(put(b, "AMOUNT")) for b in options if by_counter(b)]
    steps = sorted({x for x in steps if x > 0})
    if len(steps) > 1:
        factors.append((steps[-1] / steps[0]) ** (1 / (len(steps) - 1)))
    elif steps and first_stake and steps[0] > first_stake > 0:
        factors.append(steps[0] / first_stake)

    # A multiplier that feeds the stake and multiplies itself after a loss.
    feed = list(stake)
    for name in feed:  # grows while it is read
        for b in sets:
            if own(b, "VAR") == name:
                for n in names(put(b, "VALUE") if put(b, "VALUE") is not None else b):
                    if n not in feed:
                        feed.append(n)
    for b in sets:
        name, v = own(b, "VAR"), put(b, "VALUE")
        if kind(v) == "math_arithmetic" and own(v, "OP") == "MULTIPLY" and name in names(v) and name in feed and name not in stake and branch(b) != "win":
            stake.append(name)
            grows(value(v))
            stake.pop()

    # Stakes in a list, written as text or as number blocks.
    lists = [[float(x) for x in re.split("[,;]", t)] for t in (own(b, "TEXT") for b in by("text$")) if STAKE_LIST.fullmatch(t)] if by("lists_split$") else []
    for b in by("lists_create_with$"):
        lists.append([number(own(first(v), "NUM")) if kind(first(v)) == "math_number" else NAN for v in kids(b, "value")])
    for row in lists:
        if len(row) > 3 and row[-1] > row[0] and all(a and 1 <= b / a < 1001 for a, b in zip(row, row[1:])):
            factors.append((row[-1] / row[0]) ** (1 / (len(row) - 1)))

    if not factors and not is_open:  # a stake worked out from a running total of losses
        owed = {own(b, "VAR") for b in by("math_change$") if LOSS.search(own(b, "VAR")) and own(b, "VAR") not in stake
                and put(b, "DELTA") is not None and not kind(put(b, "DELTA")).startswith("math_number")}
        is_open = any(own(b, "VAR") in stake and branch(b) != "win" and has(put(b, "VALUE"), "math_arithmetic")
                      and any(n in owed for n in names(put(b, "VALUE"))) for b in sets)
    away = any(kind(x) == "procedures_callreturn" and called(x) not in functions for b in options for x in inside(slot(b, "AMOUNT")))
    r = {"blocks": len(blocks), "symbol": deep(root, "SYMBOL_LIST"), "stake": first_stake, "asks": asks,
         "current": root.get("is_dbot") == "true" or any(kind(b) == "trade_definition" for b in blocks),
         "factor": round(max(factors), 3) if factors else None, "away": away, "open": is_open or away,
         "run": False, "one": False, "row": False, "goal": False, "ahead": False, "limit": "", "limit_value": 0}

    # When it stops: limits on the whole run, on one contract, or on losses in a row.
    def mine(b): return any(n in stake for n in names(b))
    def money_so_far(b): return has(b, "total_profit") or any((RESULT.search(n) or n in sums) and n not in stake for n in names(b))
    for b in by("logic_compare$"):
        if has(b, "logic_null"):
            continue
        used, uses = names(b), inside(b)
        about_loss = any(LOSS.search(n) or min(numbers.get(n, [0])) < 0 for n in used) or any(
            kind(x) == "math_number" and number(own(x, "NUM")) < 0
            or kind(x) == "math_single" and (own(x, "OP") == "NEG" or own(x, "OP") == "ABS" and has(x, "total_profit")) for x in uses)
        about_run = has(b, "total_profit") or any(RESULT.search(n) and not LOSS.search(n) and n not in stake for n in used)
        with_next_stake = any(kind(x) == "math_arithmetic" and own(x, "OP") in ("ADD", "MINUS")
                              and (mine(put(x, "A")) and money_so_far(put(x, "B")) or money_so_far(put(x, "A")) and mine(put(x, "B"))) for x in uses)
        if any(kind(put(b, k)) == "math_number" and number(own(put(b, k), "NUM")) == 0 for k in "AB"):
            with_next_stake = False
        if with_next_stake or about_run and about_loss:
            r["run"], r["ahead"] = True, r["ahead"] or with_next_stake
            for n in used:
                if LOSS.search(n) and numbers.get(n, [0])[0]:
                    r["limit"], r["limit_value"] = f"{n} = {numbers[n][0]:.15g}", abs(numbers[n][0])
            if not r["limit_value"]:
                r["limit_value"] = ([0] + [abs(number(own(x, "NUM"))) for x in uses if kind(x) == "math_number" and number(own(x, "NUM"))])[-1]
        elif about_run:
            r["goal"] = True
        elif used and about_loss and result_of(b):
            r["one"] = True
        elif any(LOSS.search(n) for n in used):
            r["row"] = True

    tokens = [slot(b, "TELEGRAM_ACCESS_TOKEN") if slot(b, "TELEGRAM_ACCESS_TOKEN") is not None else slot(b, "ACCESS_TOKEN") for b in by("notify_telegram$")]
    r["telegram"] = any(len(deep(v, "TEXT")) > 20 for v in tokens) or bool(re.search(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b", text, re.A))
    urls = [own(b, "URL") for b in blocks if kind(b) == "loader" and b.get("disabled") != "true"]
    r["remote"] = list(dict.fromkeys(u for u in urls if re.match("https?:", u, re.I)))
    r["types"] = list(dict.fromkeys(map(kind, blocks)))
    return r


def report(r):
    """The result in plain sentences, the serious ones first: a list of (level, text)."""
    says = []
    def say(level, *text): says.append((level, " ".join(text)))
    strange = [t for t in r["types"] if t not in BLOCKS and t not in OLD_BLOCKS]
    which = "Not in Deriv's public code: " + ", ".join(strange[:8]) + "."
    if strange and r["current"]:
        say("STOP", "Deriv Bot will probably refuse this file.", which)
    elif strange:
        say("CHECK", "Parts of this bot may get lost on import.", which, "Deriv Bot converts this older format and leaves out what it does not know.")
    elif not r["current"]:
        say("CHECK", "This is an older file format. Deriv Bot converts it on import, so compare every setting afterwards.")
    if r["factor"]:
        times = f"{r['factor']:.2f}".rstrip("0").rstrip(".")
        say("STOP" if r["factor"] >= 1.5 else "CHECK", f"The stake grows after a loss, about {times} times.", "The table shows what a losing run costs.")
    elif r["open"]:
        say("CHECK", "The stake changes after losses, but the size is not in the file.",
            "It comes from a function that is loaded from elsewhere." if r["away"] else "It depends on values you type in or on a running total.")
    else:
        say("OK", "No rule found that raises the stake after a loss.")
    if r["run"]:
        say("OK", "A limit on the total loss was found" + (f" ({r['limit']})." if r["limit"] else "."),
            "It counts the next stake too, so the bot stops before the limit is passed." if r["ahead"]
            else "It is compared after a contract closes, so the last loss can go past it.")
    elif r["one"] or r["row"]:
        say("CHECK", "No limit on the total loss was found.", "The bot only has a rule for a single loss, for losses in a row or for the stake. Many smaller losses can still add up.")
    else:
        say("STOP", "Nothing was found that stops this bot on losses.", "It runs until you press Stop or the balance is gone.")
    say("OK" if r["goal"] else "CHECK", "A profit target was found." if r["goal"] else "No profit target was found.")
    if r["telegram"]:
        say("STOP", "The file contains a Telegram bot token.", "Everyone who gets the file can post through that bot, so its owner should replace the token.")
    if r["remote"]:
        say("CHECK", "The file loads blocks from " + ", ".join(r["remote"][:3]) + ".", "The owner of that address can change them after your check.")
    if r["asks"]:
        say("CHECK", "The bot asks for values when it starts.", "Stake, factor and limits may come from your answers, so this check cannot see them.")
    return sorted(says, key=lambda s: ("STOP", "CHECK", "OK").index(s[0]))


def losing_run(r):
    """Eight losses in a row as (losses, lost so far, next stake), and the loss at which the limit in the file stops the bot."""
    stake, lost, limit, rows, stopped = r["stake"] or 1, 0, r["run"] and r["limit_value"], [], 0
    for i in range(1, 9):
        lost += stake
        stake *= r["factor"]
        rows.append((i, lost, stake))
        if limit and not stopped and (lost + stake > limit if r["ahead"] else lost >= limit):
            stopped = lost
    return rows, stopped


def main(path):
    """Prints the report. Returns 0, or 1 if something is marked STOP, or 2 if the file cannot be checked."""
    def show(text=""): print("".join(c if c.isprintable() or c == "\n" else "?" for c in text))  # names in the file may hold control characters
    def money(x): return f"{x:,.0f}" if x >= 1000 else f"{x:.2f}"
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_SIZE + 1)
        r = {"error": "This file is larger than 5 MB, so it is not a bot file."} if len(raw) > MAX_SIZE else check(
            raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace"))
    except OSError as e:
        r = {"error": e.strerror or "This file cannot be read."}
    except RecursionError:
        r = {"error": "The blocks are nested too deeply to follow."}
    if "error" in r:
        show(r["error"])
        return 2
    show(f"Market {r['symbol'] or 'not found'}, first stake {format(r['stake'], 'g') if r['stake'] else 'not found'}, {r['blocks']} blocks\n")
    says = report(r)
    for level, text in says:
        show(f"{level:6}{text}")
    if r["factor"]:
        rows, stopped = losing_run(r)
        show("\nLosses in a row  Lost so far  Next stake")
        for i, lost, stake in rows:
            show(f"{i:15}  {money(lost):>11}  {money(stake):>10}")
        show("Counted with " + ("the first stake in the file." if r["stake"] else "a first stake of 1.") + " Every loss costs the whole stake here, and no limit stops the bot."
             + (f"\nThe loss limit of {r['limit_value']:g} in this file would stop it at a loss of about {money(stopped)}." if stopped else ""))
    show("\nThis reads the rules. It does not know whether they win, and it can miss a rule that is built in an unusual way.")
    return int(any(level == "STOP" for level, _ in says))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("python check_bot.py my-bot.xml")
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1]))
