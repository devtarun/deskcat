# Contributing to deskcat

Thanks for helping. Bug reports, ideas, new coats and new tricks are all welcome.

## Reporting a bug

Open an [issue](https://github.com/devtarun/deskcat/issues) and say:

- what you did, what the cat did, and what you expected
- your version of Windows, or of Linux and its desktop, and your display scaling and number of monitors if it's about where the cat appears
- what is in `%APPDATA%\deskcat\error.log`, or `~/.config/deskcat/error.log` on Linux, if it crashed

Read the log before you post it, and take out anything private, such as names in file paths. A screenshot helps when something looks wrong.

## Suggesting a feature

Open an issue before writing anything big, so we can agree on it first. The cat should stay small, polite and easy to switch off.

## Setting up

You need Windows or Linux, and Python 3.14, on Linux with its Tk (`python3-tk` on Ubuntu). There is nothing else to install.

1. Fork the repository and clone your fork.
2. Say goodbye to any cat already running (right-click it, **Goodbye**), as only one runs at a time.
3. Start yours with `python -m deskcat`, which shows errors in the console.

[AGENTS.md](AGENTS.md) explains how the code fits together. Read it before changing how the cat behaves.

## Making a change

- **Standard library only.** Please don't add packages.
- **Keep `brain.py` and `sprites.py` free of Tk and system calls.** The tests and the landing page depend on it.
- **Ask the system only through `deskcat/desktop`.** That is what lets the cat live on both Windows and Linux. If you can only try one of them, say so in the pull request.
- **Keep pranks reversible**, and give them a switch in the menu.
- **Never take the user's typing.** The cat must not keep the keyboard focus.
- **Nothing leaves the PC** unless the user has chosen it.
- **Call it "the cat" or "it"**, never she or he. Whether yours is one or the other is up to you.
- Add a test for new behaviour, and for any bug you fix.

If you changed `sprites.py`, draw every pose and look at the picture, as the tests can't tell whether the cat looks right:

```
python tools/preview.py out.png all
```

If you changed anything in `deskcat`, bring the landing page up to date and commit what it changes in `docs`:

```
python tools/site.py
```

## Sending a pull request

1. Make a branch from `main`, with one change in it.
2. Run all the tests, which takes about a minute: `python -m unittest`.
3. Open the pull request, and say what changed and why. Add a screenshot or recording if it can be seen.

Be kind to the people here, too.

## Licence

deskcat is under the [MIT licence](LICENSE).

By contributing, you confirm that the work is yours to give, and you agree that it is shared under that licence, like the rest of deskcat.

You keep the copyright to your work. If you can't agree to this, please open an issue instead of a pull request.
