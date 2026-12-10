# PGN implementation checklist

## 1. Save a playable game as PGN

**Work.** Add library storage and call it from the shared game loop for the `save` command and the game-over save prompt. Document the command and library location as part of the change.

**Acceptance**

- [x] A save during either game mode writes a readable `.pgn` with the full move history, `*` result, and opponent metadata. Success reports the path, and a write failure leaves the game playable.
- [x] Final saves record the actual result, including a draw claim. Repeated saves create distinct files, and a failed write leaves existing saves readable.

**Verification.** Use temporary config directories in `test_cli.py` and parse the saved PGNs after a local game, a Stockfish game, a checkmate, and a claimed draw. Run `.venv/bin/python -m unittest -v`.

**Dependencies.** None.

**Likely files.** `chess_pgn.py`, `chess.py`, `.gitignore`, `README.md`, `test_cli.py`. Medium.

## 2. Resume a saved game from the library

**Work.** Add a shared library picker, read the selected game, replay its main line, and pass the resulting board to local play or Stockfish. Let the existing Stockfish entry point receive a starting board and human side.

**Acceptance**

- [x] A separate launch can resume an unfinished save at the final position, with the original opponent and human side when available. Gameplay starts on the recorded turn and keeps the move history.
- [x] The library reports missing or unusable saves and allows going back. A completed save displays its result. Task 3 connects it to Inspect.
- [x] The picker can select entries beyond the first nine through pages that work with arrow-key and numbered menus.

**Verification.** Save and resume each mode across CLI launches. Check the first resumed prompt or Stockfish move and exercise a threefold draw claim that depends on moves made before the save. Run the existing CLI suite with updated menu selections.

**Dependencies.** Task 1.

**Likely files.** `chess_pgn.py`, `chess.py`, `README.md`, `test_cli.py`. Medium.

### Checkpoint after task 2

- [x] The save and resume round trip works for both opponents, and the full CLI suite passes.

## 3. Inspect a PGN from either source

**Work.** Add the Inspect entry point, reuse the library picker, accept an external path, and display a board at the root of the PGN. Route completed saves here from Resume.

**Acceptance**

- [x] Both sources open an ordinary PGN at move zero and a setup PGN at its FEN position. `next` and `prev` update the board, side to move, and position information and stop cleanly at either end.
- [x] A PGN that cannot be read or parsed produces a clear error and returns to a usable menu. The external source file stays byte-for-byte unchanged.

**Verification.** Script both entry points with a standard game, a Black-to-move setup, a path containing spaces, and missing, empty, and illegal-move files. Check the rendered board before and after forward and backward navigation.

**Dependencies.** Task 2.

**Likely files.** `chess.py`, `chess_pgn.py`, `README.md`, `test_cli.py`. Medium.

## 4. Inspect PGN collections and alternate lines

**Work.** Add game selection for multi-game PGNs and continuation selection when a position has alternate moves.

**Acceptance**

- [x] A multi-game file lets the user open any listed game, and each selection starts at that game's own root.
- [x] The user can follow an alternate line, step back to its branch point, and continue along another line. Comments and the last move reflect the selected position.

**Verification.** Use a multi-game fixture with distinct starts, plus a line with a nested variation and comments. Check game selection, branch switching, and the invalid-choice and endpoint prompts.

**Dependencies.** Task 3.

**Likely files.** `chess.py`, `chess_pgn.py`, `README.md`, `test_cli.py`. Medium.

### Checkpoint after task 4

- [x] Both Inspect sources work, including custom starts and alternate continuations. The full CLI suite passes.

## 5. Play the inspected position

**Work.** Add the opponent picker to Inspect and launch the selected mode using an independent copy of the current board and its move history.

**Acceptance**

- [x] Local and Stockfish games start from the inspected position with its recorded side to move. The player can choose either side against Stockfish, and an unavailable engine leaves Inspect usable.
- [x] An already terminal chess position stays inspectable. Finishing or quitting a playable continuation returns to the same Inspect position. Saving that continuation records the selected prefix and new moves in a new file.

**Verification.** Start against a human from an earlier position and against Stockfish from a Black-to-move position. Exercise play from a variation, an unavailable engine, and a checkmated position. Reopen a saved continuation and verify its starting FEN, played prefix, and next side to move. Verify that the original PGN is unchanged. Run `.venv/bin/python -m unittest -v` and smoke-test the interactive and numbered menus.

**Dependencies.** Tasks 2 and 4.

**Likely files.** `chess.py`, `README.md`, `test_cli.py`. Medium.

### Final checkpoint

- [x] A user can save, restart the app, resume, inspect either PGN source, and start a playable continuation against either opponent. The README documents the controls and the full CLI suite passes.

# Evaluation bar checklist

## 1. Display position scores in Inspect

- [ ] Add the opt-in setting and show a bar or text score in Inspect. Support centipawn scores, mate scores, and positions with a recorded board outcome.
- [ ] Keep keyboard input responsive while the engine analyzes. Advance or retreat quickly and verify that only the score for the current position appears.
- [ ] Use a scripted UCI engine to verify positive, negative, equal, mate, and missing scores. Resize an interactive terminal and verify the fallback at narrow widths and with `NO_COLOR=1`.

Likely files are `chess.py`, `chess_engine.py`, `chess_settings.py`, `terminal_ui.py`, and `test_cli.py`.

## 2. Display position scores in computer games

- [ ] Reuse the Inspect bar in computer games and refresh it after a move, an engine reply, a rewind, a replay, or a successful load. Confirm score signs stay consistent when playing Black.
- [ ] Verify that the opponent's configured strength and normal move timing work with the bar enabled. Verify that analysis failures leave the game playable and that leaving or loading another game closes the analyzer.
- [ ] Exercise the two engine processes using a scripted UCI engine and run `.venv/bin/python -m unittest -v`.

This task depends on task 1. Likely files are `chess.py`, `test_cli.py`, and `README.md`.
