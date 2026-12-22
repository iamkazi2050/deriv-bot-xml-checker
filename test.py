"""python test.py : checks the example bot and changed copies of it. Every network connection is blocked while it runs."""
import contextlib, io, pathlib, socket, subprocess, sys, tempfile

here = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import check_bot


def blocked(*a, **k): raise AssertionError("the checker must not open a connection")
socket.socket.connect = socket.getaddrinfo = blocked

bot = (here / "example-bot.xml").read_text(encoding="utf-8")
TOKEN = "12345678" + ":" + "A" * 35      # not a real one, and put together here so that no scanner takes it for one
STAKE = '<field name="VAR">stake</field>'


def block(kind, content=""): return f'<block type="{kind}">{content}</block>'
def value(name, content): return f'<value name="{name}">{content}</value>'
def number(x): return block("math_number", f'<field name="NUM">{x}</field>')
def set_stake(content): return block("variables_set", STAKE + value("VALUE", content))
def times(content): return set_stake(block("math_arithmetic", '<field name="OP">MULTIPLY</field>' + value("A", block("variables_get", STAKE)) + value("B", content)))
def after(blocks): return bot.replace("</xml>", block("after_purchase", f'<statement name="AFTERPURCHASE_STACK">{blocks}</statement>') + "</xml>")
def after_a(result, then):
    asks = block("contract_check_result", f'<field name="CHECK_RESULT">{result}</field>')
    return after(block("controls_if", value("IF0", asks) + f'<statement name="DO0">{then}</statement>'))
def nested(depth): return ('<block type="math_round">' + '<value name="NUM">') * depth + number(2) + "</value></block>" * depth


def run(content):
    with tempfile.TemporaryDirectory() as t:
        f = pathlib.Path(t) / "bot.xml"; data = content if isinstance(content, bytes) else content.encode(); f.write_bytes(data)
        with contextlib.redirect_stdout(io.StringIO()) as out: code = check_bot.main(str(f))
        assert f.read_bytes() == data and len(list(f.parent.iterdir())) == 1, "the file is only read"
    return code, out.getvalue()


code, report = run(bot)
assert code == 0 and report.count("\nOK") == 3 and "(loss limit = 5). It counts the next stake too" in report, report
assert report.strip() in (here / "README.md").read_text(encoding="utf-8"), "the README shows another report"
cli = subprocess.run([sys.executable, "check_bot.py", "example-bot.xml"], cwd=here, capture_output=True, text=True)
assert (cli.returncode, cli.stdout) == (0, report), cli.stderr

cases = [      # changed bot, exit code, what the report must say, what it must not say
    (after_a("loss", times(number(2))), 1, ["STOP  The stake grows after a loss, about 2 times.", "8       255.00      256.00", "loss limit of 5 in this file would stop it at a loss of about 3.00."], []),
    (after_a("loss", times(number(1.2))), 0, ["CHECK The stake grows after a loss, about 1.2 times."], ["STOP"]),
    (after_a("win", times(number(2))), 0, ["No rule found that raises the stake after a loss."], ["grows"]),
    (after_a("loss", set_stake(number(3))), 1, ["about 3 times"], []),
    (after_a("loss", times(block("variables_get", '<field name="VAR">factor</field>'))), 0, ["the size is not in the file"], ["grows"]),
    (bot.replace('"logic_compare"', '"logic_boolean"'), 1, ["Nothing was found that stops this bot on losses.", "No profit target was found."], []),
    (bot.replace('"trade_again"', '"made_up_block"'), 1, ["Deriv Bot will probably refuse this file. Not in Deriv's public code: made_up_block."], []),
    (bot.replace(' is_dbot="true"', "").replace('"trade_definition"', '"trade"'), 0, ["This is an older file format."], ["STOP"]),
    (after(block("text", f'<field name="TEXT">{TOKEN}</field>')), 1, ["The file contains a Telegram bot token."], [TOKEN]),
    (bot.replace("</xml>", block("loader", '<field name="URL">https://example.com/blocks.xml</field>') + "</xml>"), 0, ["loads blocks from https://example.com/blocks.xml."], []),
    (after(set_stake(block("text_prompt_ext"))), 0, ["The bot asks for values when it starts."], []),
    (bot.replace("R_100", "R_100\x9b31m\u202e"), 0, ["Market R_100?31m?,"], ["\x9b", "\u202e"]),
    (bot.encode("utf-16"), 0, ["A profit target was found."], ["STOP"]),
    (bot[:-20], 2, ["not complete XML"], []), ("", 2, ["not complete XML"], []), ("<xml></xml>", 2, ["does not look like a Deriv Bot strategy"], []),
    ("<!DOCTYPE html><html></html>", 2, ["This is a web page"], []), ('<!DOCTYPE x [<!ENTITY a "aaaa">]><xml>&a;</xml>', 2, ["DOCTYPE"], []),
    (after_a("loss", times(nested(1200))), 2, ["nested too deeply"], []), (b" " * 5_000_001, 2, ["larger than 5 MB"], [])]
for i, (content, want, says, not_says) in enumerate(cases):
    code, report = run(content)
    assert code == want and all(s in report for s in says) and not any(s in report for s in not_says), f"case {i}: exit code {code}\n{report}"
print(f"all checks passed (the example and {len(cases)} changed files)")
