# Deriv Bot XML checker

`check_bot.py` reads a Deriv Bot strategy file and tells you what its blocks do to the stake after a loss. It also shows which limits stop the bot, and which blocks can make the import fail. The file is only read. Nothing is run, changed or sent, and you don't need a Deriv account.

It needs Python 3 and no packages.

```
python check_bot.py example-bot.xml
```

```
Market R_100, first stake 1, 33 blocks

OK    No rule found that raises the stake after a loss.
OK    A limit on the total loss was found (loss limit = 5). It counts the next stake too, so the bot stops before the limit is passed.
OK    A profit target was found.

This reads the rules. It does not know whether they win, and it can miss a rule that is built in an unusual way.
```

| File | What it does |
|---|---|
| `check_bot.py` | The checker |
| `example-bot.xml` | A small bot for trying it out: fixed stake, profit target and loss limit |
| `test.py` | Checks the example and changed copies of it, with every network connection blocked |

The example bot imported into Deriv Bot without an error on 23 December 2026. We did not run it.

## How it finds the next stake

The checker sets the current stake to 1, treats the last contract as a loss of 1 and follows the blocks from there. If the answer is 2.1, a stake of 1 becomes 2.10 after one loss. When the stake grows, you also get a table with eight losses in a row.

It follows copies of the stake, functions, counters of losses, lists of stakes and multipliers that grow by themselves. For the limits it looks at every comparison in the file. Most bots compare the total after a contract has closed, and by then the last loss may already be too big. A better rule adds the next stake before it compares, and the report tells you which of the two it found.

## When the import fails

One unknown block name is enough for Deriv Bot to refuse a file. We renamed a single block in a working file on 22 December 2026, and the importer answered "Your import failed due to an invalid file". The checker lists such names. It compares them with [Deriv's public bot code](https://github.com/deriv-com/trading-bot-template) as it was on that day, so a block that Deriv adds later shows up as unknown too.

Files in the older format are converted on import. Deriv Bot leaves out what it does not know, so compare every setting afterwards.

## Use it in a script

The exit code is 0 if nothing is marked STOP, 1 if something is, and 2 if the file cannot be checked. STOP means one of these:

- the stake grows by half or more after a loss
- nothing in the file stops the bot on losses
- a block is unknown to Deriv Bot
- the file holds a Telegram token that everyone who gets the file can use

## What it cannot see

Values that you type in at the start are not in the file, and blocks loaded from another address can change after your check. So read the blocks yourself too, and run a new bot on a demo account first.

The [checker on our website](https://algodevelop.com/deriv-bot-builder/) works in the browser with the same rules. We ran both over 3,358 public bot files on 23 December 2026, and the results were the same.

## Read more

- [Deriv Bot builder guide](https://algodevelop.com/deriv-bot-builder/): how the blocks fit together, and what public bot files do after a loss
- [How to import a bot into Deriv Bot](https://deriv.com/help-centre-question/how-do-i-import-my-own-trading-bot-into-deriv-bot), from Deriv's help centre
- [How to control losses with Deriv Bot](https://deriv.com/help-centre-question/how-do-i-control-my-losses-with-deriv-bot), from Deriv's help centre

Written by [AlgoDevelop](https://algodevelop.com/), which is not part of Deriv. Trading is risky and these files are examples, so test on a demo account first. The code is under the MIT licence.
