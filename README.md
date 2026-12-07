# CLI Chess

Play chess against Stockfish or share a terminal with another player.

## Play

```sh
.venv/bin/python chess.py
```

Use the arrow keys and Enter to select **Play**, **Options**, **Inspect**, or **Exit**. The number keys select entries directly. Terminals without arrow-key menus use a numbered prompt. Set `NO_COLOR=1` to disable colors.

**Play** lets you start a game against Stockfish or another person. Enter moves in standard algebraic notation (`e4`, `Nf3`, `O-O`) or coordinate notation (`e2e4`, `e7e8q`).

**Options** are saved in `config.json`. **Stockfish Elo** starts at 1000. Stockfish 11 offers native Elo settings from 1350 to 2850. Below the engine's native minimum, the game approximates the target by sometimes picking weaker moves from Stockfish's analysis. **Rotate PvP board** starts enabled and turns the board to face the player whose turn it is. Disable it for a fixed White-side view.

Use `--quick-play` to skip the menus and start a computer game. `--elo`, `--color`, and `--difficulty` also work when starting through the menu.

```sh
.venv/bin/python chess.py --quick-play --difficulty easy
.venv/bin/python chess.py --quick-play --elo 1500 --color black
```

| In-game command | Action |
| --- | --- |
| `difficulty easy` | Switch Stockfish to `easy`, `medium`, `hard`, or `max` |
| `elo 1500` | Switch Stockfish to a target Elo |
| `settings` | Show Stockfish strength or PvP board rotation |
| `save` | Save a PGN snapshot and keep playing |
| `claim` | Claim a draw when eligible |
| `help` | Show move examples and commands |
| `quit` | End the game and return to the Play menu, or exit a quick game |

The presets set Stockfish skill levels 0, 6, 13, and 20. Choosing a preset or a target Elo switches the active strength setting.

## Save and resume games

Type `save` during play or answer `y` when a finished game offers to save. Each save creates a PGN in the `games/` folder next to the active configuration file and shows the file path.

Choose **Play → Resume saved game** to resume an unfinished PGN from its last move. App saves remember the opponent and your side. Stockfish uses your current strength settings. Choose **Inspect this game** when you open a completed save.

## Inspect a PGN

Choose **Inspect → Open PGN path** or **Browse saved games**. You can enter a relative or absolute path, including paths with spaces or a leading `~`. If the file contains several games, choose one from the list. Inspect displays the starting position, including any setup FEN in the game.

| Inspect command | Action |
| --- | --- |
| `next` / `prev` | Step forward or back one move |
| `line` | Choose which continuation to follow |
| `play` | Start at this position against a local player or Stockfish |
| `back` | Return to the Inspect menu |

After you finish or quit a game started in Inspect, you return to the same position in the source game. Saving the new game creates a separate PGN with the moves leading to that position and the moves you played from there.

## Theme profiles

Use **Options → Theme profiles** to select, create, or delete a profile. A new profile copies the active profile's saved symbols and colors and becomes active. The built-in **Default** is always available. Editing it creates a custom profile. Deleting the active custom profile switches back to **Default**.

### Piece symbols

Open **Options → Piece symbols**, choose White or Black, and select a piece. Enter one visible character, such as `♘` for a White knight. Press Enter without typing to keep the current symbol, or type `default` to restore the standard letter.

To set initial symbols at launch, repeat `--piece PIECE=CHAR`. White uses `K Q R B N P` and Black uses `k q r b n p`.

```sh
.venv/bin/python chess.py --piece 'K=♔' --piece 'k=♚' --piece 'N=♘' --piece 'n=♞'
```

Enter moves using standard chess notation, such as `Nf3`, when a piece has a custom symbol.

### Board colors

Open **Options → Board colors** and set a hex code for **Light squares** and **Dark squares**. For example, try `#F0D9B5` and `#567A72`. Shorthand codes such as `#372` also work. Press Enter to keep the current color or type `default` to reset that square color.

The active theme applies to local games, Stockfish games, and Inspect. A true-color terminal displays the exact RGB colors. The board adjusts piece foregrounds for contrast with each square.

## Configuration file

On startup, the app loads `config.json` next to `chess.py` or creates it with defaults if it is missing. Change settings in **Options** to save them immediately, or edit the JSON file directly before launching. Omitted settings use their defaults.

```json
{
  "elo": 1500,
  "rotate_pvp": true,
  "difficulty": null,
  "active_theme": "Forest",
  "themes": {
    "Forest": {
      "piece_symbols": {"N": "♘", "n": "♞"},
      "board_colors": {"light": "#F0D9B5", "dark": "#567A72"}
    }
  }
}
```

Use `"active_theme": "Default"` to select the built-in theme. Omitted symbols and colors inherit the built-in values. Older configs with top-level symbols or colors load those customizations as **Custom** and adopt the profile format the next time settings are saved.

Set `difficulty` to `null` to use the configured Elo, or choose `easy`, `medium`, `hard`, or `max`. The `--elo`, `--difficulty`, and `--piece` flags override settings for one launch. Use `--config PATH` to select a different file.

## Set up a fresh copy

Use Python 3.11 or later.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

On Ubuntu, `sudo apt install stockfish` provides the engine. You can also get an executable from the [official Stockfish download page](https://stockfishchess.org/download/). Put it at `.stockfish/stockfish`, install it on your `PATH`, or select it with `python chess.py --engine /path/to/stockfish` from the activated virtual environment.

The engine installed locally in this workspace was built from the [official Stockfish 11 source](https://github.com/official-stockfish/Stockfish/tree/sf_11). Its license is at `.stockfish/Copying.txt`.
# terminal_chess
