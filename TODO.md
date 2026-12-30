# To do

- [x] A Windows `.exe`, so that deskcat runs without installing Python
- [x] Give power users and AI agents a dead-simple way to trigger the cat from scripts, cron jobs, or custom MCP servers
- [x] Gentle nudges to stretch or stand up: after a long time at the computer without a break, the cat stretches dramatically, or walks to the edge of the screen and looks at the user. In the spirit of the water bowl: it shows, and doesn't nag
- [x] The cat runs when it goes from one edge of the screen to the other
- [x] Fix the running animation from edge to edge: it should be a real run, with the cat stretching out and gathering up in bounds, not a trot
- [x] A different layout for the menu: try out another look for presenting the menu and its options, in place of the plain Windows one
- [x] Discard older messages from the same session or window when a newer one arrives, so that only the latest waits to be dismissed
- [x] Keep messages about failures until they are dismissed, even when a newer one arrives from the same session

## Installing with one prompt

A prompt that people paste into Claude Code or Codex. It downloads deskcat, connects it, and adds a skill so that the agent uses the cat when it is needed. It lists its own commands rather than pointing to a page of instructions, has the agent check the download's SHA-256, and never has it handle a password or token.

- [x] 1. Commands for it, in a new `connect.py`
  - `install` copies `deskcat.exe` to `%LOCALAPPDATA%\Programs\deskcat`, since autostart and the agents remember where it is, and lets the cat out. Running it again updates it
  - `connect claude` and `connect codex` add the MCP server, the skill and the hooks, and print everything they change. `disconnect` takes out only what is ours
  - `autostart on` and `off`, and `--version`
  - "Tell me when Codex is done" in the menu, as Codex's hooks send the same fields as Claude Code's. Codex only runs them once the user has trusted them with `/hooks`
  - The skill: speak up when long work ends, something fails or the user is needed, and never put secrets in a message
- [x] 2. The first release on GitHub, `uninstall`, and the prompt (`docs/install.txt`) on the page and in the readme
- [ ] Later: the Microsoft Store, which signs the app and so ends the warnings, and the plugin marketplaces of Claude and Codex
- [ ] 5. More ways to get it: PyPI (`uv tool install deskcat`), then winget

## Linux and macOS

- [x] 1. Separate the Windows code, behind `deskcat/desktop`
- [x] 2. Run the tests on Windows, Linux and macOS, and pass on all three
- [ ] 3. Try out the risky parts on each system: a see-through window, staying on top, letting clicks through, never taking the keyboard
- [ ] 4. A basic cat
- [ ] 5. Climbing windows, and alerts for commands and downloads
- [ ] 6. Release

To decide before step 3:

- Which comes first: macOS if there is a Mac to test on, otherwise Linux, with macOS marked experimental
- Whether a cat that can't climb windows is good enough for a first version on Wayland

## Launch pack

- [x] The GIF, and the script that films it (`tools/film.py`)
- [ ] The text for Product Hunt and Hacker News
- [x] Check the readme, as someone who has never seen deskcat would read it
