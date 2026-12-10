# PGN saves, restore, and Inspect mode

## Save and resume games

- Add a `save` command to local, Stockfish, and quick-play games. It saves a snapshot and shows its path while play continues. When a game ends normally or by a draw claim, offer to save the final result before returning. `quit` keeps its current behavior.
- Store one UTF-8 `.pgn` per save in a `games/` directory next to the resolved configuration file. This gives the default install a project-local library and lets `--config` select a separate library. Create the directory on the first save, publish complete files atomically, and generate distinct names so earlier saves are preserved.
- Add **Play → Resume saved game**. Select a saved game and resume at the last recorded position with the saved opponent type and human side. Use the current Stockfish settings. Treat a recorded result or a terminal board as a completed save. Open completed saves in Inspect and let the player choose a playable position.

## Inspect a PGN

- Add **Chess → Inspect** with **Open PGN path** and **Browse saved games**. Accept relative paths, absolute paths, `~`, and spaces. For a file with multiple games, let the user select a game by its number and available player or event tags.
- Draw the PGN's starting position at move zero, before applying the first move. Honor the PGN's setup FEN, including a Black-to-move start. Use the configured piece symbols and board colors with White at the bottom. Show whose turn it is, the last move when there is one, and any comment attached to the current position.
- Provide `next` and `prev` to move one half-move at a time and redraw the board. Follow the main line by default. Where a position has alternate continuations, let the player choose one by its move. Keep the cursor at the first or last position when the user reaches an endpoint.
- Provide **Play from here** with a choice of local human or Stockfish. For Stockfish, let the player choose White or Black and let the side to move determine who goes first. A position where the chess rules have already ended play stays available for inspection. After the new game ends or the user quits, return to the same position in Inspect.

## Implementation decisions

- Use `chess.pgn` from the pinned `chess` package. Load it through `load_chess()` in `chess.py`, which already handles the launcher and installed package sharing a name. Keep PGN reading, writing, and library discovery in a focused `chess_pgn.py` module and reuse `print_board()` and the existing game loops.
- Export using `Game.from_board()` to preserve the starting position and move history. Pass the session result explicitly so a claimed draw saves as `1/2-1/2` and a mid-game save as `*`. Record the original opponent type and human side using PGN tags. If an imported unfinished game in the library lacks those tags, prompt for an opponent and side when resuming.
- Initialize the Inspect board with `game.board()` and pair it with the current PGN node. Push the chosen child move when advancing and pop when retreating. Pass a copy with its move stack to active play. Keeping the played prefix preserves castling and en passant rights, counters, and repetition history. Future moves recorded in the source stay in the source. A game started from Inspect receives its own result when saved.
- Give PGN errors to the menu that opened the file. Handle unreadable paths, invalid encoding or setup, parser-reported illegal moves, unsupported chess variants, and empty or unrecognized files. Keep the selectors usable when the library is empty and when there are more than nine entries. Render imported names and comments as plain terminal text with control characters removed.

## Verification

The current baseline passes all 11 tests with `.venv/bin/python -m unittest -v`. The [implementation checklist](todo.md) defines the acceptance criteria and verification for each step. The final regression run should cover the original launch and settings flows, both save and resume paths, and Inspect navigation through a custom start and an alternate line.

# Terminal evaluation bar

Show a compact horizontal bar below the board in Inspect and computer games. Add an **Evaluation bar** toggle under **Options → Board & themes** and default it to off. Display the score from White's perspective so `+1.2` always favors White, including when the board faces Black. Label both sides and use a signed score or a mate indicator when the terminal has room for only text.

## Position analysis

- Start with Inspect, where `next`, `prev`, and `line` already update the displayed position. Use the selected UCI engine's `analyse()` call with a short time limit and read the score from `info["score"].white()`. Use the game's result for terminal positions.
- Give analysis its own engine process at the engine's default strength. Run the search off the input thread and send a copied board with its move history. Keep the latest request and discard results for older positions so quick navigation never shows a score from another position.
- In computer games, request analysis when a new position is shown after a move, an engine reply, `revert`, `forward`, or `load`. Close the analyzer when leaving the game or Inspect. If the engine cannot report a score, show that evaluation is unavailable and keep navigation and play usable.

## Terminal rendering

- Scale the bar across a fixed range of centipawn scores and show the actual signed value beside it. Use a half-filled bar for an equal score and a fully filled side for forced mate. Distinguish White and Black with text labels and a plain-text fill that works with `NO_COLOR`.
- Add a dedicated evaluation row through `BoardView`. Use its input loop to apply ready results and redraw on the main thread, preserving the partially typed move and cursor. Shorten the row to a score on narrow terminals and omit it when the board and prompt already fill the screen.

Follow the ordered tasks in the [implementation checklist](todo.md#evaluation-bar-checklist).
