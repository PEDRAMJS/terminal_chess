#!/usr/bin/env python3
"""Play terminal chess against a chess engine or another person."""

import argparse
import sys
import time
from pathlib import Path
from unicodedata import east_asian_width

from chess_engine import engine_path, open_engine
from chess_pgn import GameLibrary
from chess_settings import (
    DEFAULT_BOARD_COLORS,
    DEFAULT_PIECE_SYMBOLS,
    DEFAULT_THEME,
    DIFFICULTIES,
    PIECE_NAMES,
    ConfigError,
    Options,
    SettingsFile,
    is_piece_symbol,
    parse_hex_color,
    parse_thinking_seconds,
)
from terminal_ui import choose, choose_paged, colors_enabled, interactive_terminal, paint, square_style


PROJECT = Path(__file__).resolve().parent


def load_chess():
    # The launcher has the same name as the installed chess package.
    original_path = sys.path[:]
    try:
        sys.path[:] = [entry for entry in sys.path if Path(entry).resolve() != PROJECT]
        import chess
        import chess.engine
        import chess.pgn

        return chess
    finally:
        sys.path[:] = original_path


def piece_override(value):
    piece, _, symbol = value.partition("=")
    if piece not in DEFAULT_PIECE_SYMBOLS or not is_piece_symbol(symbol):
        raise argparse.ArgumentTypeError("Use PIECE=CHAR with one visible character, such as K=♔ or k=♚.")
    return piece, symbol


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    strength = parser.add_mutually_exclusive_group()
    strength.add_argument(
        "--difficulty", choices=DIFFICULTIES, help="initial skill preset for compatible engines"
    )
    strength.add_argument(
        "--elo", type=int, help="override the target Elo within the engine's supported range"
    )
    parser.add_argument(
        "--thinking-seconds", metavar="SECONDS",
        help=f"override the engine's search time per move (default: {Options.thinking_seconds:g})",
    )
    parser.add_argument("--color", choices=("white", "black"), default="white", help="your side")
    parser.add_argument("--engine", help="override the UCI engine executable")
    parser.add_argument("--quick-play", action="store_true", help="start a computer game immediately")
    parser.add_argument("--config", type=Path, default=PROJECT / "config.json", help="settings file path")
    parser.add_argument(
        "--piece", dest="pieces", action="append", type=piece_override, default=[], metavar="PIECE=CHAR",
        help="replace a board symbol (repeatable, uppercase for White and lowercase for Black)",
    )
    return parser, parser.parse_args()


def character_width(symbol):
    return 2 if east_asian_width(symbol) in {"W", "F"} else 1


def print_board(board, player_is_white, theme):
    piece_symbols = theme.piece_symbols
    board_colors = theme.board_colors
    direction = 1 if player_is_white else -1
    rows = str(board).splitlines()[::direction]
    ranks = range(8, 0, -1)[::direction]
    files = "abcdefgh"[::direction]
    rank_gap = " " * 4
    cell_width = max(map(character_width, piece_symbols.values()), default=1)
    colorful = colors_enabled()
    styles = tuple(square_style(board_colors[square]) for square in ("light", "dark")) if colorful else ()

    def pad(cell):
        return cell + " " * (cell_width - character_width(cell))

    print()
    for row_index, (rank, row) in enumerate(zip(ranks, rows)):
        squares = row.split()[::direction]
        cells = [pad(piece_symbols.get(piece, piece)) for piece in squares]
        if colorful:
            for column, piece in enumerate(squares):
                style = styles[(row_index + column) % 2]
                if piece.isupper():
                    style += ";1"
                cells[column] = paint(f" {cells[column]} ", style)
        line = "".join(cells) if colorful else " ".join(cells).rstrip()
        print(f"{paint(str(rank), '36')}{rank_gap}{line}")
    labels = "".join(f" {pad(file)} " for file in files) if colorful else " ".join(map(pad, files))
    print(f"\n {rank_gap}{paint(labels.rstrip(), '36')}\n")


def save_game(library, board, result, white, black, computer_is_white):
    try:
        path = library.save(board, result, white, black, computer_is_white=computer_is_white)
    except OSError as error:
        print(f"Could not save PGN — {plain(str(error))}")
        return False
    print(f"Saved PGN to {plain(str(path))}")
    return True


def play_game(board, options, library, *, computer=None, player_is_white=True):
    rotate_pvp = computer is None and options.rotate_pvp
    theme = options.theme
    computer_is_white = None if computer is None else not player_is_white
    white = computer.info.name if computer and not player_is_white else "Human"
    black = computer.info.name if computer and player_is_white else "Human"

    def finish(result, reason):
        print(paint(f"{result} ({reason}).", "1;32"))
        while input("Save final PGN? [y/N]> ").strip().lower() in {"y", "yes"}:
            if save_game(library, board, result, white, black, computer_is_white):
                pause_menu()
                break

    if computer:
        player, opponent = ("White", "Black") if player_is_white else ("Black", "White")
        print(f"\nYou play {player}. {computer.info.name} ({opponent}).")
        print(f"Strength is {computer.strength}. Type help for commands.")
    else:
        print("\nLocal two-player chess. Type help for commands.")

    player_moved = False
    while True:
        orientation = board.turn if rotate_pvp else player_is_white
        if outcome := board.outcome():
            print_board(board, orientation, theme)
            reason = outcome.termination.name.lower().replace("_", " ")
            finish(outcome.result(), reason)
            return

        if computer and board.turn != player_is_white:
            if player_moved:
                print_board(board, orientation, theme)
                sys.stdout.flush()
                reply_at = time.monotonic() + 1
            move = computer.move(board)
            if player_moved:
                time.sleep(max(0, reply_at - time.monotonic()))
            print(paint(f"{computer.info.name} plays {board.san(move)}.", "36"))
            board.push(move)
            player_moved = False
            continue

        print_board(board, orientation, theme)
        side = "White" if board.turn else "Black"
        if board.is_check():
            print(paint(f"{side} is in check.", "1;33"))

        prompt = "Your move> " if computer else f"{side} to move> "
        while True:
            entry = input(paint(prompt, "1;36")).strip()
            if not entry:
                continue
            command, *args = entry.split(maxsplit=1)
            command = command.lower()
            if command in {"quit", "exit"}:
                print("Game ended.")
                return
            if command == "save":
                save_game(library, board, "*", white, black, computer_is_white)
            elif command == "help":
                print("Enter a move like e4, Nf3, O-O, e2e4, or e7e8q.")
                print("Type save, settings, claim, help, or quit.")
                if computer and computer.info.elo_range:
                    print("Set the engine's target rating with elo RATING.")
                if computer and computer.info.skill_range:
                    print("Choose a skill preset with difficulty LEVEL.")
            elif command == "settings":
                if computer:
                    print(f"Strength is {computer.strength}.")
                    if computer.info.elo_range:
                        low, high = computer.info.elo_range
                        print(f"Native Elo range is {low}–{high}.")
                    else:
                        print("Native Elo is unavailable for this engine.")
                    print(f"Thinking time is {computer.thinking_seconds:g} seconds.")
                else:
                    print(f"Rotate PvP board: {str(rotate_pvp).lower()}")
            elif computer and command in {"difficulty", "elo"}:
                try:
                    value = args[0].lower() if args else ""
                    computer.set_strength(command, value)
                    print(f"Strength is now {computer.strength}.")
                except ValueError as error:
                    print(error)
            elif command == "claim":
                if board.can_claim_draw():
                    finish("1/2-1/2", "draw claimed")
                    return
                print("A draw cannot be claimed in this position.")
            else:
                try:
                    move = board.parse_san(entry)
                    if move:
                        if not computer:
                            print(paint(f"{side} plays {board.san(move)}.", "36"))
                        board.push(move)
                        player_moved = True
                        break
                except ValueError:
                    pass
                print(paint("Illegal move. Enter a move like e4, Nf3, or e2e4.", "1;33"))


def play_computer(chess, options, library, board, player_is_white):
    with open_engine(chess.engine, options.engine, options.thinking_seconds) as computer:
        computer.configure_strength(options)
        play_game(board, options, library, computer=computer, player_is_white=player_is_white)


def edit_side_symbols(side, settings):
    pieces = [(piece if side == "White" else piece.lower(), name) for piece, name in PIECE_NAMES.items()]
    while True:
        symbols = settings.options.theme.piece_symbols
        entries = [f"{name}  {symbols.get(piece, piece)}" for piece, name in pieces]
        selection = choose(f"{side} pieces", [*entries, "Back"])
        if selection == len(pieces):
            return

        piece, name = pieces[selection]
        current = symbols.get(piece, piece)
        print("Press Enter to keep the current symbol, or type default to reset it.")
        while value := input(f"{side} {name.lower()} [{current}]> ").strip():
            if value.lower() == "default":
                value = DEFAULT_PIECE_SYMBOLS[piece]
            if is_piece_symbol(value):
                try:
                    settings.update_theme(piece_symbols={piece: value})
                except ValueError as error:
                    print(error)
                    pause_menu()
                break
            print(paint("Enter one visible character.", "1;33"))


def piece_symbols_menu(settings):
    while True:
        selection = choose("Piece symbols", ("White pieces", "Black pieces", "Back"))
        if selection == 2:
            return
        edit_side_symbols(("White", "Black")[selection], settings)


def board_colors_menu(settings):
    squares = ("light", "dark")
    while True:
        colors = settings.options.theme.board_colors
        entries = [f"{square.capitalize()} squares  {colors[square]}" for square in squares]
        selection = choose("Board colors", [*entries, "Back"])
        if selection == len(squares):
            return

        square = squares[selection]
        label = f"{square.capitalize()} squares"
        current = colors[square]
        print("Enter a hex color like #F0D9B5. Press Enter to keep it or type default to reset it.")
        while value := input(f"{label} [{current}]> ").strip():
            if value.lower() == "default":
                value = DEFAULT_BOARD_COLORS[square]
            try:
                color = parse_hex_color(value)
            except ValueError as error:
                print(paint(str(error), "1;33"))
            else:
                try:
                    settings.update_theme(board_colors={square: color})
                except ValueError as error:
                    print(error)
                    pause_menu()
                break


def theme_profiles_menu(settings):
    while True:
        active = settings.saved.active_theme
        names = sorted(settings.saved.themes, key=str.casefold)
        action = choose(f"Theme profiles — {active}", ("Select profile", "Create profile", "Delete profile", "Back"))
        if action == 3:
            return
        try:
            if action == 0:
                profiles = [DEFAULT_THEME, *names]
                labels = [f"{name} (active)" if name == active else name for name in profiles]
                index = choose_paged("Select profile", labels)
                if index is not None:
                    settings.select_theme(profiles[index])
            elif action == 1:
                while name := input(f"New profile name (copy {active}, Enter to cancel)> ").strip():
                    try:
                        settings.create_theme(name)
                    except ValueError as error:
                        print(error)
                    else:
                        break
            elif names:
                index = choose_paged("Delete profile", names)
                if index is not None:
                    name = names[index]
                    if input(f"Delete {name}? [y/N]> ").strip().lower() in {"y", "yes"}:
                        settings.delete_theme(name)
            else:
                print("There are no custom profiles to delete.")
                pause_menu()
        except ValueError as error:
            print(error)
            pause_menu()


def options_menu(chess, settings):
    def read_engine(executable):
        with open_engine(chess.engine, executable, settings.options.thinking_seconds) as computer:
            return computer.info

    try:
        engine = read_engine(settings.options.engine)
    except (OSError, ValueError, RuntimeError):
        engine = None

    while True:
        options = settings.options
        rating = "Engine Elo: unavailable"
        if engine and engine.elo_range:
            low, high = engine.elo_range
            rating = f"Engine Elo: {engine.saved_elo(options.elo)} ({low}–{high})"
            if engine.supports_preset(options.difficulty):
                rating += f" ({options.difficulty} preset active)"
        selection = choose("Options", (
            rating, f"Rotate PvP board: {str(options.rotate_pvp).lower()}",
            "Piece symbols", "Board colors", f"Theme profiles: {options.active_theme}",
            f"Engine thinking time: {options.thinking_seconds:g} seconds",
            f"Chess engine: {engine.name if engine else 'unavailable'}", "Back",
        ))
        if selection == 7:
            return
        if selection == 6:
            entry = input("UCI executable path ('default' for Stockfish, Enter to cancel)> ").strip()
            if entry:
                try:
                    executable = None if entry == "default" else engine_path(entry)
                    selected_engine = read_engine(executable)
                except (OSError, ValueError, RuntimeError) as error:
                    print(paint(f"Engine error — {plain(str(error))}", "1;33"), file=sys.stderr)
                    pause_menu()
                else:
                    settings.update(engine=executable)
                    engine = selected_engine
            continue
        if selection == 5:
            while value := input(f"Thinking seconds [{options.thinking_seconds:g}]> ").strip():
                try:
                    seconds = parse_thinking_seconds(value)
                except ValueError as error:
                    print(error)
                else:
                    settings.update(thinking_seconds=seconds)
                    break
            continue
        if selection == 4:
            theme_profiles_menu(settings)
            continue
        if selection == 3:
            board_colors_menu(settings)
            continue
        if selection == 2:
            piece_symbols_menu(settings)
            continue
        if selection == 1:
            settings.update(rotate_pvp=not options.rotate_pvp)
            continue
        if not engine or not engine.elo_range:
            print("Native Elo is unavailable for this engine.")
            pause_menu()
            continue
        low, high = engine.elo_range
        current = engine.saved_elo(options.elo)
        while value := input(f"Elo ({low}–{high}) [{current}]> ").strip():
            try:
                rating = engine.parse_rating(value)
            except ValueError as error:
                print(error)
            else:
                settings.update(elo=rating, difficulty=None)
                break


def pause_menu():
    if interactive_terminal():
        input("Press Enter to continue. ")


def plain(text):
    return "".join(character for character in text if character.isprintable())


def pick_saved(library):
    try:
        files = library.files()
    except OSError as error:
        print(f"Could not list saved games — {plain(str(error))}")
        pause_menu()
        return None
    if not files:
        print("No saved PGN games.")
        pause_menu()
        return None
    index = choose_paged("Saved games", [plain(path.name) for path in files])
    return files[index] if index is not None else None


def pick_game(library, path):
    try:
        games = library.read(path.expanduser())
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Could not open PGN — {plain(str(path))} — {plain(str(error))}")
        pause_menu()
        return None
    if len(games) == 1:
        return games[0]
    labels = [
        plain(f"{index}. {game.headers['White']} vs {game.headers['Black']} — {game.headers['Event']}")
        for index, game in enumerate(games, 1)
    ]
    index = choose_paged("Games in PGN", labels)
    return games[index] if index is not None else None


def launch_match(chess, options, library, board, *, computer, player_is_white=True):
    if not computer:
        play_game(board, options, library)
        return
    try:
        play_computer(chess, options, library, board, player_is_white)
    except (OSError, RuntimeError, ValueError) as error:
        print(paint(f"Engine error — {plain(str(error))}", "1;33"), file=sys.stderr)
        pause_menu()


def choose_match(chess, options, library, board):
    opponent = choose("Opponent", ("Chess engine", "Local human", "Back"))
    if opponent == 2:
        return
    side = choose("Your side", ("White", "Black", "Back")) if opponent == 0 else 0
    if side != 2:
        launch_match(chess, options, library, board, computer=opponent == 0, player_is_white=side == 0)


def inspect_game(chess, options, library, game):
    node = game
    board = game.board()
    theme = options.theme
    moves = []
    print("Inspect commands: next, prev, line (choose a continuation), play, back.")
    while True:
        print_board(board, True, theme)
        side = "White" if board.turn else "Black"
        last_move = f" | Last move: {moves[-1]}" if moves else ""
        print(f"Position {len(moves)} | {side} to move{last_move}")
        if node.comment:
            print(plain(" ".join(node.comment.split())))
        while True:
            command = input("Inspect> ").strip().lower()
            if command in {"back", "quit", "exit"}:
                return
            if command == "prev" and node.parent is not None:
                node = node.parent
                board.pop()
                moves.pop()
                break
            if command == "prev":
                print("At the starting position.")
            elif command in {"next", "line"}:
                if not node.variations:
                    print("At the end of this line.")
                    continue
                choice = 0
                if command == "line":
                    choice = choose_paged("Continuations", [board.san(child.move) for child in node.variations])
                    if choice is None:
                        break
                node = node.variations[choice]
                moves.append(board.san_and_push(node.move))
                break
            elif command == "play":
                if board.is_game_over():
                    print("This position has already ended. Move back to a playable position.")
                    continue
                choose_match(chess, options, library, board.copy(stack=True))
                break
            elif command:
                print("Type next, prev, line, play, or back.")


def inspect_menu(chess, options, library):
    while True:
        selection = choose("Inspect", ("Open PGN path", "Browse saved games", "Back"))
        if selection == 2:
            return
        if selection == 0:
            entry = input("PGN path (Enter to cancel)> ").strip()
            path = Path(entry) if entry else None
        else:
            path = pick_saved(library)
        if path is not None and (game := pick_game(library, path)) is not None:
            inspect_game(chess, options, library, game)


def resume_game(chess, options, library):
    path = pick_saved(library)
    if path is None or (game := pick_game(library, path)) is None:
        return
    board = game.end().board()
    if game.headers["Result"] != "*" or board.is_game_over():
        result = game.headers["Result"] if game.headers["Result"] != "*" else board.result()
        if choose(f"Completed game — {plain(result)}", ("Inspect this game", "Back")) == 0:
            inspect_game(chess, options, library, game)
        return
    players = game.headers.get("WhiteType"), game.headers.get("BlackType")
    if players in {("human", "human"), ("human", "program"), ("program", "human")}:
        launch_match(
            chess, options, library, board,
            computer="program" in players, player_is_white=players[0] == "human",
        )
    else:
        choose_match(chess, options, library, board)


def play_menu(chess, args, options, library):
    while True:
        selection = choose("Play", ("New game vs computer", "New game vs human", "Resume saved game", "Back"))
        if selection == 3:
            return
        if selection == 2:
            resume_game(chess, options, library)
        else:
            launch_match(
                chess, options, library, chess.Board(),
                computer=selection == 0, player_is_white=args.color == "white",
            )


def main():
    parser, args = arguments()
    try:
        chess = load_chess()
    except ModuleNotFoundError:
        print("Install the chess dependency with python -m pip install -r requirements.txt.", file=sys.stderr)
        return 1

    try:
        overrides = {"piece_symbols": dict(args.pieces)}
        if args.elo is not None:
            overrides.update(elo=args.elo, difficulty=None)
        elif args.difficulty is not None:
            overrides["difficulty"] = args.difficulty
        if args.thinking_seconds is not None:
            overrides["thinking_seconds"] = parse_thinking_seconds(args.thinking_seconds)
        if args.engine is not None:
            overrides["engine"] = args.engine
        settings = SettingsFile(args.config, overrides)
        library = GameLibrary(chess.pgn, settings.path.parent / "games")
        if args.quick_play:
            play_computer(chess, settings.options, library, chess.Board(), args.color == "white")
        else:
            while True:
                selection = choose("Chess", ("Play", "Options", "Inspect", "Exit"))
                if selection == 3:
                    return 0
                if selection == 1:
                    options_menu(chess, settings)
                elif selection == 2:
                    inspect_menu(chess, settings.options, library)
                else:
                    play_menu(chess, args, settings.options, library)
    except (EOFError, KeyboardInterrupt):
        print("\nGame ended.")
    except ValueError as error:
        parser.error(str(error))
    except ConfigError as error:
        print(f"Configuration error — {error}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError) as error:
        print(f"Engine error — {plain(str(error))}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
