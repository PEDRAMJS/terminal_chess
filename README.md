# CLI Chess

Play chess against a UCI engine or share a terminal with another player. Stockfish is the default engine.

## Play

```sh
.venv/bin/python chess.py
```

Use Up and Down to move, Enter to select, and Esc to go back or exit from the main menu. Number keys select entries directly. In numbered prompts, you can also type `back` or `exit` when that action is listed. Set `NO_COLOR=1` to disable colors.

**Play** lets you start a game against the selected engine or another person. Enter moves in standard algebraic notation (`e4`, `Nf3`, `O-O`) or coordinate notation (`e2e4`, `e7e8q`).

In an interactive terminal, the board redraws in place. Move errors appear below the board and clear after three seconds, including while you're typing. The full board and prompt fit in a terminal at least 19 columns wide and 11 rows high.

Use `--quick-play` to skip the menus and start a computer game. `--engine`, `--elo`, `--color`, `--difficulty`, and `--thinking-seconds` also work when starting through the menu.

```sh
.venv/bin/python chess.py --quick-play --difficulty easy
.venv/bin/python chess.py --quick-play --elo 1500 --color black --thinking-seconds 2.5
```

| In-game command | Action |
| --- | --- |
| `difficulty easy` | Choose `easy`, `medium`, `hard`, or `max` on a compatible engine |
| `elo 1500` | Set a target Elo within the engine's native range |
| `settings` | Show engine strength, thinking time, and remaining revert points, or PvP board rotation |
| `save` | Save a PGN snapshot and keep playing |
| `load` | Browse saved games, or use `load PATH` to open a PGN file directly |
| `revert` | Go back one of your turns against the computer, including its reply |
| `forward` | Replay one reverted turn and the same engine reply |
| `claim` | Claim a draw when eligible |
| `help` | Show move examples and commands |
| `quit` | End the game and return to the Play menu, or exit a quick game |

The presets set Stockfish skill levels 0, 6, 13, and 20. Choosing a preset or a target Elo switches the active strength setting.

## Guide

### How to play

Choose **Play → New game vs computer** to face the engine or **Play → New game vs human** to share the terminal. White moves first, then the sides alternate. The goal is checkmate. A king is in check when an enemy piece attacks it, and the player must use their turn to get out of check. If every reply leaves the king in check, the other side wins.

Read the file letter and rank number on the edges of the board to find a square such as `e4`. The labels follow the board when it rotates. The default symbols use uppercase letters for White and lowercase letters for Black. Use standard move letters for either side, or enter the starting and ending squares together. For example, `e4` and `e2e4` both move the White pawn from e2 to e4 in the starting position.

Pieces normally capture by landing on an enemy piece's square. A move must leave your own king safe, and all pieces except the knight need a clear path to their destination.

| Piece | How it moves |
| --- | --- |
| King (`K`) | One square in any direction to a safe square. See castling below for the two-square move. |
| Queen (`Q`) | Any distance along a rank, file, or diagonal. |
| Rook (`R`) | Any distance along a rank or file. |
| Bishop (`B`) | Any distance along a diagonal. |
| Knight (`N`) | Two squares in one direction and one at a right angle. It can jump over pieces. |
| Pawn | One square straight ahead into an empty square, or two from its starting square if both are empty. It captures one square diagonally forward. White advances toward rank 8 and Black toward rank 1. |

### Special moves and notation

| Situation | Rule and CLI example |
| --- | --- |
| Promotion | A pawn reaching the last rank must become a queen, rook, bishop, or knight. Use `e8=Q` or `e7e8q` for a straight promotion. |
| Capture with promotion | With White pawns on b3 and b7 and an enemy piece on c8, use `bxc8=Q` or `b7c8q` to capture with the b7 pawn and promote to a queen. The pawn on b3 stays in place. To promote to a knight, use `bxc8=N` or `b7c8n`. |
| En passant | If an enemy pawn advances two squares and lands beside yours, you can capture it on the square it crossed on your very next move. If your White pawn is on e5 and Black just played `d7d5`, type `exd6` or `e5d6`. Your pawn lands on d6 and the pawn on d5 is removed. |
| Castling | Enter `O-O` for kingside or `O-O-O` for queenside, using the letter O. The king and chosen rook must both be unmoved, the squares between them must be empty, and the king must be safe on its starting, crossing, and landing squares. |
| Two pieces can reach the same square | Include the starting file or rank to identify the piece. If knights on b1 and f3 can both reach d2, enter `Nbd2` for the b1 knight or `Nfd2` for the f3 knight. Coordinates such as `b1d2` also work. |

### Draws and the end of a game

Stalemate is a draw. It happens when the side to move has no legal move and its king is safe. The CLI also ends games in a draw for insufficient mating material, fivefold repetition, or 75 moves by each side without a pawn move or capture. Checkmate takes precedence if the final move also reaches the 75-move limit.

Type `claim` on your turn to claim a draw by threefold repetition or after 50 moves by each side without a pawn move or capture. The CLI also accepts a claim when a legal move available to you would meet either condition. For repetition, the same side must be to move with the same pieces on the same squares, the same castling rights, and the same legal en passant options.

When the game ends, the CLI shows the result and offers to save it as a PGN. To save during play, type `save`. Use `load` to open a saved game.

## Options

Under **Options → Engine**, choose **Executable** to enter a UCI executable path or a command on your `PATH`. Type `default` to restore Stockfish. **Elo** shows the selected engine's supported range. The default is its minimum, which is 1350 on the bundled Stockfish 11. Engines without native Elo controls use their default strength unless a compatible skill preset is selected.

**Thinking time** sets the initial search budget per move. It defaults to 1 second and accepts positive values such as `0.5` or `3`. If the engine returns no legal move, the game makes one more search with a three-second budget at the same strength. After your move appears, the engine searches during the one-second pause. A reply is shown once the search has finished and the pause has elapsed.

**Revert points** starts each computer game with 3 points by default. Set it to `0` to disable reverting or `-1` for unlimited points. Step through earlier turns with `revert` and back through the same moves with `forward`. Playing a legal move from a rewound position spends one point and discards the moves ahead. Saves keep the displayed position and the remaining points.

Under **Options → Board & themes**, **PvP rotation** turns the board to face the player whose turn it is. Use Enter or Left and Right on that row to toggle it. Switch it off for a fixed White-side view.

## Save and resume games

Type `save` during play or answer `y` when a finished game offers to save. Each save creates a PGN in the `games/` folder next to the active configuration file and shows the file path.

Choose **Play → Resume saved game** to resume an unfinished PGN from its last move. App saves remember the opponent type and your side. Computer games resume with your currently selected engine and strength. Choose **Inspect this game** when you open a completed save.

During play, type `load` to browse the same library. To open a file directly, type its path after `load`, including any spaces. Once you pick a game, answer `y` to save the current game first, `n` to switch without saving, or press Enter to cancel.

Open **Play → Manage saves** to manage files in the active library.

- **Import PGN** validates a PGN and copies it into `games/`. It adds a numbered suffix when the name is already in use.
- **Export PGN** copies a saved file to a new file path or into an existing directory. If the destination file already exists, choose another name.
- **Delete save** removes the selected file from the library after you confirm. For a PGN collection, this removes the entire library copy.

Import and export preserve every game in a collection, including comments and alternate lines. Imported games appear in **Resume saved game** and **Inspect → Browse saved games**.

## Inspect a PGN

Choose **Inspect → Open PGN path** or **Browse saved games**. You can enter a relative or absolute path, including paths with spaces or a leading `~`. If the file contains several games, choose one from the list. Inspect displays the starting position, including any setup FEN in the game.

| Inspect command | Action |
| --- | --- |
| `next` / `prev` | Step forward or back one move |
| `line` | Choose which continuation to follow |
| `play` | Start at this position against a local player or the selected engine |
| `comment` | Read the full comment for the current position |
| `help` | Show Inspect commands |
| `back` | Return to the Inspect menu |

After you finish or quit a game started in Inspect, you return to the same position in the source game. Saving the new game creates a separate PGN with the moves leading to that position and the moves you played from there.

## Theme profiles

Use **Options → Board & themes → Theme profiles** to select, create, or delete a profile. A new profile copies the active profile's saved symbols and colors and becomes active. The built-in **Default** is always available. Editing it creates a custom profile. Deleting the active custom profile switches back to **Default**.

### Piece symbols

Under **Board & themes → Piece symbols**, choose White or Black and select a piece. Enter one visible character, such as `♘` for a White knight. Press Enter without typing to keep the current symbol, or type `default` to restore the standard letter.

To set initial symbols at launch, repeat `--piece PIECE=CHAR`. White uses `K Q R B N P` and Black uses `k q r b n p`.

```sh
.venv/bin/python chess.py --piece 'K=♔' --piece 'k=♚' --piece 'N=♘' --piece 'n=♞'
```

Enter moves using standard chess notation, such as `Nf3`, when a piece has a custom symbol.

### Board colors

Under **Board & themes → Board colors**, set a hex code for the **Light** or **Dark** squares. For example, try `#F0D9B5` and `#567A72`. Shorthand codes such as `#372` also work. Press Enter to keep the current color or type `default` to reset that square color.

The active theme applies to local games, computer games, and Inspect. A true-color terminal displays the exact RGB colors. The board adjusts piece foregrounds for contrast with each square.

## Configuration file

On startup, the app loads `config.json` next to `chess.py` or creates it with defaults if it is missing. Change settings in **Options** to save them immediately, or edit the JSON file directly before launching. Omitted settings use their defaults.

```json
{
  "elo": 1500,
  "rotate_pvp": true,
  "difficulty": null,
  "thinking_seconds": 1.0,
  "revert_points": 3,
  "engine": null,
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

Set `engine` to an executable path or use `null` for Stockfish. Set `elo` to `null` for the engine's minimum. Saved values outside the active engine's range play at the nearest supported endpoint. Set `difficulty` to `null` to use the configured Elo, or choose `easy`, `medium`, `hard`, or `max` for compatible engines. The `--engine`, `--elo`, `--difficulty`, `--thinking-seconds`, and `--piece` flags override settings for one launch. Use `--config PATH` to select a different file.

## Set up a fresh copy

Use Python 3.11 or later.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

On Ubuntu, `sudo apt install stockfish` provides the engine. You can also get an executable from the [official Stockfish download page](https://stockfishchess.org/download/). Put it at `.stockfish/stockfish`, install it on your `PATH`, or select it with `python chess.py --engine /path/to/stockfish` from the activated virtual environment.

The engine installed locally in this workspace was built from the [official Stockfish 11 source](https://github.com/official-stockfish/Stockfish/tree/sf_11). Its license is at `.stockfish/Copying.txt`.
# terminal_chess
