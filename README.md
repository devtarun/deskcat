# deskcat

[![Latest release](https://img.shields.io/github/v/release/devtarun/deskcat)](https://github.com/devtarun/deskcat/releases)
[![Runs on Windows and Linux](https://img.shields.io/badge/runs%20on-Windows%20%7C%20Linux-blue)](#get-a-cat)
[![Python 3.14](https://img.shields.io/badge/python-3.14-blue)](#from-the-source)
[![MIT licence](https://img.shields.io/github/license/devtarun/deskcat?label=licence)](#licence)

A pixel-art cat that lives on your desktop, on Windows and Linux. It naps, climbs your windows, brings your reminders, and tells you when your build is done.

[![The cat gallops along the taskbar, climbs a window and minimises it, fetches a ball, and says that npm test is done](docs/deskcat.gif)](https://devtarun.github.io/deskcat/)

**[Meet the cat in your browser](https://devtarun.github.io/deskcat/)**: the same cat, running on a web page, with nothing to install.

## Get a cat

Free and open source, under the [MIT licence](#licence). One file for each system, which needs nothing else.

Have your AI do it: paste [this prompt](docs/install.txt) into Claude Code or Codex. It installs the cat and connects it, and says what it changes. Or do it yourself:

### Windows

**[Download it for Windows](https://github.com/devtarun/deskcat/releases/latest/download/deskcat-stable.exe)**, put it somewhere it can stay, as **Start with Windows** remembers where it is, and open it.

It isn't signed yet, so Windows may say that it protected your PC. If you're happy to go on, choose **More info**, then **Run anyway**. If Smart App Control blocks it, run it from the source instead, as below.

### Linux

**[Download it for Linux](https://github.com/devtarun/deskcat/releases/latest/download/deskcat-linux)**, or do all of it in a terminal:

```
curl -LO https://github.com/devtarun/deskcat/releases/latest/download/deskcat-linux
chmod +x deskcat-linux
./deskcat-linux install
```

The cat comes out, and is among your apps from then on. It needs a 64-bit Intel or AMD processor and Ubuntu 22.04, Debian 12 or anything as new. It has been tried on Ubuntu 26.04, with GNOME and with Xfce.

- **On GNOME**, the cat can't see your windows at first, as Wayland keeps them from it. To let it climb them, switch on **See windows** under **Settings** in its menu, then sign out and in once. This adds a small GNOME extension, which tells any program you run where your windows and the cursor are, but not their titles or what is in them. It needs GNOME 50
- **On X11 desktops**, such as Xfce, it climbs from the start
- **On other Wayland desktops**, such as KDE, it hasn't been tried, and doesn't climb
- Dropping files on the cat and playing with taskbar icons are only for Windows so far

### From the source

With [Python 3.14](https://www.python.org/downloads/) and nothing else. On Linux, also install its Tk, which is `python3-tk` on Ubuntu.

```
git clone https://github.com/devtarun/deskcat.git
```

Then double-click `run.pyw`, or on Linux run `python3 run.pyw`.

### Every day

To see the cat off, right-click it and choose **Goodbye**. To have it there every day, switch on **Start with Windows** or **Start with Linux** there too.

## Playing with the cat

| Do this | And the cat |
|---|---|
| Move the cursor over the cat | enjoys being petted |
| Click it five times, quickly | rolls over for a belly rub |
| Drag it | dangles, and lands wherever you let go |
| Throw the ball | fetches it |
| Fling the ball hanging from the tree | joins in |
| Click a bowl to fill it | comes to eat or drink |
| Click the house | shows the files it is keeping for you |
| Double-click it | asks what it can do for you |
| Right-click it | shows its menu: coats, sizes, and everything you can switch off |

Left alone, the cat sleeps in its house, scratches its tree, chases your cursor, sits on your windows and now and then minimises one. It never closes a window, and leaves the one you're typing in alone. To stop the minimising, switch off **Minimise windows** under **Settings** in the menu.

Your cat can have a name, too. Double-click it and type "your name is Miso", or type it under **Looks** in the menu.

You can also build your own cat tree, with **Looks > Build a cat tree** in the menu. Put poles and platforms together, in as many layers as fit, and drag them into shape. The cat climbs onto any of the layers, and you can drop it on one yourself.

## Being useful

- **Reminders and focus.** Double-click the cat and type "call mum at 5" or "focus for 50 min".
- **Finished commands.** You are told when a command that took 30 seconds or more ends, in any terminal, and whether it worked. The same goes for Claude Code and Codex, if you like.
- **Claude's questions.** When Claude Code asks you to choose, its options appear as buttons in the cat's bubble, and a click answers without leaving the window you're in. Claude Code asks in its terminal as well, and the first answer counts. It is off at first: connect Claude Code, then switch on **Claude's questions** under **Tells you** in the menu. Several questions at once, or very long ones, stay in the terminal.
- **Permission to run commands.** When Claude Code or Codex wants to run a command while you're in another window, the bubble shows the whole command, with **Allow once** and **Deny**. The cat allows nothing unless you click, and leaves commands too long to show in full to the terminal. What the agent's own settings allow, or have Codex's automatic reviewer decide, runs without asking you, as it does without the cat. It is off at first, too: switch on **Claude's permissions** or **Codex's permissions** in the same place. For Codex, then type `/hooks` in it and trust deskcat's again.
- **Downloads.** You are told when a download that took 10 seconds or more is done, in Chrome, Edge or Brave, and on Linux in Firefox too. Click the message to see the file.
- **A place for files**, on Windows. Drop files on the cat, the tree or the house, and drag them out later somewhere else. The cat only remembers where they are; nothing is moved until you do it.
- **Your PC and you.** The cat pants when the processor is struggling and sits by the food bowl when the battery is low. The water bowl empties as a reminder to drink. Click it when you have. After an hour without a break, the cat shows you how to stretch.
- **Answers.** Off until you choose an AI under **Settings** in the menu: a model in Ollama or LM Studio, which stays on your PC, or Claude Code if you're signed in to it, which sends your question to Anthropic.

## From scripts and AI agents

Anything that can run a command can use the cat: a script, a scheduled job, an AI agent.

```
python C:\path\to\deskcat\run.pyw say "Backup done" "1,204 files in 3 minutes"
python C:\path\to\deskcat\run.pyw say "Deploy" "the tests don't pass" --failed
python C:\path\to\deskcat\run.pyw do ball
```

`say` shows a message until you dismiss it. Saying something new under the same title replaces the old one. `do` takes `come`, `nap`, `eat`, `drink`, `climb`, `icon`, `scratch` or `ball`, and skips what you have switched off in the menu. Both keep quiet while you focus.

With the download, the same words go straight after its name. In PowerShell, from the folder it is in:

```
.\deskcat-stable.exe say "Backup done"
```

If you installed it, with `install` or the prompt above, it is `& "$env:LOCALAPPDATA\Programs\deskcat\deskcat.exe"` instead, and on Linux `~/.local/share/deskcat/deskcat`.

Claude Code and Codex can be connected with one command each:

```
python C:\path\to\deskcat\run.pyw connect claude
python C:\path\to\deskcat\run.pyw connect codex
```

This adds three things to the agent, and prints where: an MCP server with `say` and `do`, a skill that tells it when to use them, and hooks, so that the cat says when it is done or needs you. Restart the agent afterwards. In Codex, also type `/hooks` and trust deskcat's. `disconnect` takes it all out again, and leaves everything else as it was.

Any other agent that speaks MCP can use `run.pyw mcp`.

The downloads have two more: `install` copies the cat to `%LOCALAPPDATA%\Programs\deskcat` or `~/.local/share/deskcat`, adds it to your apps and lets it out, and running a newer one's `install` updates it. `uninstall` undoes all of it, and disconnects your agents; only your settings stay. `autostart on` has the cat come out when you sign in. In PowerShell, add `| Out-String` to see what it says.

## Privacy

Unless you turn on Answers and choose Claude, nothing you do with the cat leaves your PC. Settings are in `%APPDATA%\deskcat\config.json`, or `~/.config/deskcat/config.json` on Linux. If it ever crashes, the reason is in `error.log` beside it.

## Working on deskcat

```
python -m deskcat            # run with a console, to see errors
python -m unittest           # all tests, about a minute
python tools/preview.py out.png   # a picture of every pose
python tools/site.py         # bring the landing page up to date
python tools/exe.py          # build dist/deskcat-stable.exe, which needs no Python (needs PyInstaller)
python tools/linux.py        # build dist/deskcat-linux (needs Docker)
```

Only one cat runs at a time, so say goodbye to yours before starting a changed one. It is all plain Python: tkinter, ctypes and the rest of the standard library. [AGENTS.md](AGENTS.md) explains how the code fits together.

The landing page is in `docs`. It runs the same Python in the browser, using a copy of [Pyodide](docs/pyodide/README.md) (MPL 2.0). Open `docs/index.html` to see it.

Want to help? See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

deskcat is free and open source, under the [MIT licence](LICENSE). You can use it, change it, share it and sell it, at home or at work, as long as copies keep the copyright notice and the licence.

The copy of Pyodide in `docs/pyodide` is not covered by this, and has [its own licences](docs/pyodide/README.md).
