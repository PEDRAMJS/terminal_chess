#!/usr/bin/env python3
"""Play terminal chess against a chess engine or another person."""

import argparse
import sys
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from os.path import samestat
from pathlib import Path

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
    format_revert_points,
    is_piece_symbol,
    parse_hex_color,
    parse_revert_points,
    parse_thinking_seconds,
)
from terminal_ui import (
    BoardView,
    choose,
    choose_paged,
    colors_enabled,
    interactive_terminal,
    paint,
    square_style,
    terminal_cell_width,
)


PROJECT = Path(__file__).resolve().parent


@dataclass
class Match:
    board: object
    computer: bool
    player_is_white: bool = True
    revert_points: int | None = None
    rewind_floor: int = 0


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


def board_lines(board, player_is_white, theme, columns):
    piece_symbols = theme.piece_symbols
    board_colors = theme.board_colors
    direction = 1 if player_is_white else -1
    rows = str(board).splitlines()[::direction]
    ranks = range(8, 0, -1)[::direction]
    files = "abcdefgh"[::direction]
    rank_gap = " " * 4
    cell_width = max(map(terminal_cell_width, piece_symbols.values()), default=1)
    colorful = colors_enabled()
    styles = tuple(square_style(board_colors[square]) for square in ("light", "dark")) if colorful else ()
    gap = 2 if colorful else 1
    if columns is not None and 5 + 8 * (cell_width + gap) > columns:
        rank_gap = " "
        gap = max(0, min(gap, (columns - 2) // 8 - cell_width))
    left = " " if gap == 2 else ""
    right = " " if gap else ""

    def pad(cell):
        return cell + " " * (cell_width - terminal_cell_width(cell))

    lines = []
    for row_index, (rank, row) in enumerate(zip(ranks, rows)):
        squares = row.split()[::direction]
        cells = [pad(piece_symbols.get(piece, piece)) for piece in squares]
        if colorful:
            for column, piece in enumerate(squares):
                style = styles[(row_index + column) % 2]
                if piece.isupper():
                    style += ";1"
                cells[column] = paint(f"{left}{cells[column]}{right}", style)
        line = "".join(cells) if colorful else right.join(cells).rstrip()
        lines.append(f"{paint(str(rank), '36')}{rank_gap}{line}")
    labels = "".join(f"{left}{pad(file)}{right}" for file in files) if colorful else right.join(map(pad, files))
    lines.append(f" {rank_gap}{paint(labels.rstrip(), '36')}")
    return lines


def save_game(view, library, match, result, white, black):
    try:
        path = library.save(
            match.board, result, white, black,
            computer_is_white=not match.player_is_white if match.computer else None,
            revert_points=match.revert_points if match.computer else None,
            rewind_floor=match.rewind_floor if match.computer else 0,
        )
    except OSError as error:
        view.say(f"Could not save PGN — {plain(str(error))}", error=True)
        return False
    view.say(f"Saved PGN to {plain(str(path))}")
    return True


def play_game(match, options, library, computer, load_match):
    view = BoardView()
    board = match.board
    player_is_white = match.player_is_white
    rotate_pvp = computer is None and options.rotate_pvp
    theme = options.theme
    white = computer.info.name if computer and not player_is_white else "Human"
    black = computer.info.name if computer and player_is_white else "Human"
    last_move = ""
    reverted_turns = []
    if match.revert_points is None:
        match.revert_points = options.revert_points

    if computer:
        player, opponent = ("White", "Black") if player_is_white else ("Black", "White")
        title = f"You play {player}. {computer.info.name} ({opponent})."
        if not view.live:
            print(f"\n{title}\nStrength is {computer.strength}. Type help for commands.")
    else:
        title = "Local two-player chess."
        if not view.live:
            print(f"\n{title} Type help for commands.")

    def show_position(orientation, *details):
        if view.live:
            details = (*details, last_move, title)
        view.position(lambda width: board_lines(board, orientation, theme, width), *details)

    def finish(result, reason):
        view.say(f"{result} ({reason}).", color="1;32")
        while view.read("Save final PGN? [y/N]> ").strip().lower() in {"y", "yes"}:
            if save_game(view, library, match, result, white, black):
                if interactive_terminal():
                    view.read("Press Enter to continue. ")
                break
        view.refresh()

    player_moved = False
    while True:
        orientation = board.turn if rotate_pvp else player_is_white
        if outcome := board.outcome():
            show_position(orientation)
            reason = outcome.termination.name.lower().replace("_", " ")
            finish(outcome.result(), reason)
            return

        if computer and board.turn != player_is_white:
            if player_moved or view.live:
                show_position(orientation)
            if view.live:
                view.say(f"{computer.info.name} is thinking…")
                view.refresh()
            if player_moved:
                sys.stdout.flush()
                reply_at = time.monotonic() + 1
            move = computer.move(board)
            if player_moved:
                time.sleep(max(0, reply_at - time.monotonic()))
            last_move = f"{computer.info.name} plays {board.san(move)}."
            if not view.live:
                view.say(last_move, color="36")
            board.push(move)
            player_moved = False
            continue

        side = "White" if board.turn else "Black"
        check = f"{side} is in check." if board.is_check() else ""
        show_position(orientation, check)

        prompt = "Your move> " if computer else f"{side} to move> "
        while True:
            entry = view.read(prompt).strip()
            if not entry:
                continue
            command, *args = entry.split(maxsplit=1)
            command = command.lower()
            if command in {"quit", "exit"}:
                view.say("Game ended.")
                view.refresh()
                return
            if command == "save":
                save_game(view, library, match, "*", white, black)
            elif command == "load":
                replacement = load_match(
                    view, args[0] if args else "", lambda: save_game(view, library, match, "*", white, black),
                )
                if replacement is not None:
                    return replacement
            elif command in {"revert", "forward"}:
                if not computer:
                    view.say("Revert and forward are only available against the computer.", error=True)
                    continue
                if command == "revert":
                    if match.revert_points == 0:
                        view.say("No revert points remaining.", error=True)
                        continue
                    if len(board.move_stack) < match.rewind_floor + 2:
                        view.say("There is no previous turn to revert.", error=True)
                        continue
                    reply = board.pop()
                    reverted_turns.append((board.pop(), reply))
                else:
                    if not reverted_turns:
                        view.say("There is no reverted turn to restore.", error=True)
                        continue
                    player_move, reply = reverted_turns.pop()
                    board.push(player_move)
                    board.push(reply)

                last_move = ""
                if len(board.move_stack) > match.rewind_floor:
                    reply = board.pop()
                    last_move = f"{computer.info.name} plays {board.san_and_push(reply)}."
                check = f"{side} is in check." if board.is_check() else ""
                show_position(orientation, check)
                if command == "revert":
                    view.say("Turn reverted. Type forward to restore it.")
                else:
                    view.say("Turn restored.")
            elif command == "help":
                lines = [
                    "Enter a move like e4, Nf3, O-O, e2e4, or e7e8q.",
                    "Type save, load, settings, claim, help, or quit.",
                    "Use load to browse saves or load PATH to open a PGN file.",
                ]
                if computer:
                    lines.extend((
                        "Use revert to go back one turn or forward to restore a reverted turn.",
                        "Playing a move from a rewound position spends one point unless points are unlimited.",
                    ))
                if computer and computer.info.elo_range:
                    lines.append("Set the engine's target rating with elo RATING.")
                if computer and computer.info.skill_range:
                    lines.append("Choose a skill preset with difficulty LEVEL.")
                view.explain(*lines)
            elif command == "settings":
                if computer:
                    rating = "Native Elo is unavailable for this engine."
                    if computer.info.elo_range:
                        low, high = computer.info.elo_range
                        rating = f"Native Elo range is {low}–{high}."
                    view.explain(
                        f"Strength is {computer.strength}.", rating,
                        f"Thinking time is {computer.thinking_seconds:g} seconds.",
                        f"Revert points remaining: {format_revert_points(match.revert_points)}.",
                    )
                else:
                    view.say(f"Rotate PvP board: {str(rotate_pvp).lower()}")
            elif computer and command in {"difficulty", "elo"}:
                try:
                    value = args[0].lower() if args else ""
                    computer.set_strength(command, value)
                    view.say(f"Strength is now {computer.strength}.")
                except ValueError as error:
                    view.say(str(error), error=True)
            elif command == "claim":
                if board.can_claim_draw():
                    finish("1/2-1/2", "draw claimed")
                    return
                view.say("A draw cannot be claimed in this position.", error=True)
            else:
                try:
                    move = board.parse_san(entry)
                    if move:
                        last_move = f"{side} plays {board.san(move)}."
                        if not computer and not view.live:
                            view.say(last_move, color="36")
                        board.push(move)
                        if reverted_turns:
                            reverted_turns.clear()
                            if match.revert_points > 0:
                                match.revert_points -= 1
                        player_moved = True
                        break
                except ValueError:
                    pass
                view.say("Illegal move. Enter a move like e4, Nf3, or e2e4.", error=True)


@contextmanager
def match_computer(chess, options, match):
    if match is not None and match.computer:
        with open_engine(chess.engine, options.engine, options.thinking_seconds) as computer:
            computer.configure_strength(options)
            yield computer
    else:
        yield None


def edit_side_symbols(side, settings):
    pieces = [(piece if side == "White" else piece.lower(), name) for piece, name in PIECE_NAMES.items()]
    selection = 0
    while True:
        symbols = settings.options.theme.piece_symbols
        entries = [f"{name}  {symbols.get(piece, piece)}" for piece, name in pieces]
        selection = choose(f"{side} pieces", [*entries, "Back"], selected=selection)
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
    selection = 0
    while True:
        selection = choose("Piece symbols", ("White pieces", "Black pieces", "Back"), selected=selection)
        if selection == 2:
            return
        edit_side_symbols(("White", "Black")[selection], settings)


def board_colors_menu(settings):
    squares = ("light", "dark")
    selection = 0
    while True:
        colors = settings.options.theme.board_colors
        entries = [f"{square.capitalize():5}  {colors[square]}" for square in squares]
        selection = choose("Board colors", [*entries, "Back"], selected=selection)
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
    action = 0
    while True:
        active = settings.saved.active_theme
        names = sorted(settings.saved.themes, key=str.casefold)
        action = choose(
            f"Theme profiles — {active}", ("Select profile", "Create profile", "Delete profile", "Back"),
            selected=action,
        )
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


def board_options_menu(settings):
    selection = 0
    while True:
        options = settings.options
        rotation = "On" if options.rotate_pvp else "Off"
        selection = choose("Options / Board & themes", (
            f"PvP rotation: {rotation}", f"Theme profiles: {options.active_theme}",
            "Piece symbols", "Board colors", "Back",
        ), selected=selection, toggle=0)
        if selection == 0:
            settings.update(rotate_pvp=not options.rotate_pvp)
        elif selection == 1:
            theme_profiles_menu(settings)
        elif selection == 2:
            piece_symbols_menu(settings)
        elif selection == 3:
            board_colors_menu(settings)
        else:
            return


def engine_options_menu(chess, settings):
    def read_engine(executable):
        with open_engine(chess.engine, executable, settings.options.thinking_seconds) as computer:
            return computer.info

    try:
        engine = read_engine(settings.options.engine)
    except (OSError, ValueError, RuntimeError):
        engine = None

    selection = 0
    while True:
        options = settings.options
        rating = "Elo: unavailable"
        if engine and engine.elo_range:
            low, high = engine.elo_range
            rating = f"Elo: {engine.saved_elo(options.elo)} ({low}–{high})"
            if engine.supports_preset(options.difficulty):
                rating += f" ({options.difficulty} preset active)"
        selection = choose("Options / Engine", (
            f"Executable: {engine.name if engine else 'unavailable'}", rating,
            f"Thinking time: {options.thinking_seconds:g} s",
            f"Revert points: {format_revert_points(options.revert_points)}", "Back",
        ), selected=selection)
        if selection == 4:
            return
        if selection == 0:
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
        if selection == 2:
            while value := input(f"Thinking seconds [{options.thinking_seconds:g}]> ").strip():
                try:
                    seconds = parse_thinking_seconds(value)
                except ValueError as error:
                    print(error)
                else:
                    settings.update(thinking_seconds=seconds)
                    break
            continue
        if selection == 3:
            while value := input(f"Revert points (-1 for unlimited) [{options.revert_points}]> ").strip():
                try:
                    points = parse_revert_points(value)
                except ValueError as error:
                    print(error)
                else:
                    settings.update(revert_points=points)
                    break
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


def options_menu(chess, settings):
    selection = 0
    while True:
        selection = choose("Options", ("Engine", "Board & themes", "Back"), selected=selection)
        try:
            if selection == 0:
                engine_options_menu(chess, settings)
            elif selection == 1:
                board_options_menu(settings)
            else:
                return
        except ConfigError as error:
            print(f"Configuration error — {plain(str(error))}", file=sys.stderr)
            pause_menu()


def pause_menu():
    if interactive_terminal():
        input("Press Enter to continue. ")


def plain(text):
    return "".join(character for character in text if character.isprintable())


def pick_saved(library, title="Saved games"):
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
    index = choose_paged(title, [plain(path.name) for path in files])
    return files[index] if index is not None else None


def manage_saves_menu(library):
    action = 0
    while True:
        action = choose("Manage saves", ("Import PGN", "Export PGN", "Delete save", "Back"), selected=action)
        if action == 3:
            return
        operation = ("import", "export", "delete")[action]
        try:
            if action == 0:
                entry = input("PGN path (Enter to cancel)> ").strip()
                if not entry:
                    continue
                destination = library.import_pgn(Path(entry).expanduser())
                print(f"Imported PGN to {plain(str(destination))}")
            else:
                path = pick_saved(library, f"{operation.capitalize()} saved game")
                if path is None:
                    continue
                if action == 1:
                    entry = input("Export path (Enter to cancel)> ").strip()
                    if not entry:
                        continue
                    destination = library.export_pgn(path, Path(entry).expanduser())
                    print(f"Exported PGN to {plain(str(destination))}")
                else:
                    selected = path.lstat()
                    if input(f"Delete {plain(path.name)}? [y/N]> ").strip().lower() not in {"y", "yes"}:
                        continue
                    if not samestat(selected, path.lstat()):
                        raise OSError("The selected save changed. Choose it again to delete it.")
                    path.unlink()
                    print(f"Deleted {plain(path.name)}")
        except (OSError, ValueError, RuntimeError) as error:
            print(f"Could not {operation} PGN — {plain(str(error))}")
        pause_menu()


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


def run_match(chess, options, library, match):
    with ExitStack() as active_engine:
        computer = active_engine.enter_context(match_computer(chess, options, match))
        while True:
            with ExitStack() as next_engine:
                def load_match(view, path, save_current):
                    selected = pick_resume(library, Path(path) if path else None)
                    if selected is None:
                        return None
                    while True:
                        answer = view.read("Save current game before loading? [y/n/cancel]> ").strip().lower()
                        if answer in {"", "c", "cancel"}:
                            return None
                        if answer in {"y", "yes", "n", "no"}:
                            break
                        view.say("Enter y to save, n to load without saving, or cancel.", error=True)
                    if answer in {"y", "yes"} and not save_current():
                        return None

                    game, next_match = selected
                    try:
                        opponent = next_engine.enter_context(match_computer(chess, options, next_match))
                    except (OSError, RuntimeError, ValueError) as error:
                        view.say(f"Could not start loaded game — {plain(str(error))}", error=True)
                        return None
                    return game, next_match, opponent

                replacement = play_game(match, options, library, computer, load_match)
                if replacement is None:
                    return
                active_engine.close()
                active_engine.enter_context(next_engine.pop_all())
            game, match, computer = replacement
            if match is None:
                inspect_game(chess, options, library, game)
                return


def launch_match(chess, options, library, match):
    try:
        run_match(chess, options, library, match)
    except (OSError, RuntimeError, ValueError) as error:
        print(paint(f"Engine error — {plain(str(error))}", "1;33"), file=sys.stderr)
        pause_menu()


def pick_match(board, *, rewind_floor=0):
    opponent = choose("Opponent", ("Chess engine", "Local human", "Back"))
    if opponent == 2:
        return None
    side = choose("Your side", ("White", "Black", "Back")) if opponent == 0 else 0
    if side == 2:
        return None
    return Match(board, opponent == 0, side == 0, rewind_floor=rewind_floor)


def inspect_game(chess, options, library, game):
    view = BoardView()
    node = game
    board = game.board()
    theme = options.theme
    moves = []
    commands = "Inspect commands: next, prev, line (choose a continuation), play, back."
    if not view.live:
        print(commands)
    while True:
        side = "White" if board.turn else "Black"
        last_move = f" | Last move: {moves[-1]}" if moves else ""
        position = f"Position {len(moves)} | {side} to move{last_move}"
        comment = plain(" ".join(node.comment.split())) if node.comment else ""
        view.position(lambda width: board_lines(board, True, theme, width), position, comment)
        while True:
            command = view.read("Inspect> ").strip().lower()
            if command in {"back", "quit", "exit"}:
                view.refresh()
                return
            if command == "prev" and node.parent is not None:
                node = node.parent
                board.pop()
                moves.pop()
                break
            if command == "prev":
                view.say("At the starting position.", error=True)
            elif command in {"next", "line"}:
                if not node.variations:
                    view.say("At the end of this line.", error=True)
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
                    view.say("This position has already ended. Move back to a playable position.", error=True)
                    continue
                match = pick_match(board.copy(stack=True), rewind_floor=len(moves))
                if match is not None:
                    launch_match(chess, options, library, match)
                break
            elif command == "comment":
                if comment:
                    view.explain(comment)
                else:
                    view.say("No comment at this position.")
            elif command == "help":
                view.explain(commands, "Type comment to read the full PGN comment.")
            elif command:
                view.say("Unknown command. Type help for Inspect commands.", error=True)


def inspect_menu(chess, options, library):
    selection = 0
    while True:
        selection = choose("Inspect", ("Open PGN path", "Browse saved games", "Back"), selected=selection)
        if selection == 2:
            return
        if selection == 0:
            entry = input("PGN path (Enter to cancel)> ").strip()
            path = Path(entry) if entry else None
        else:
            path = pick_saved(library)
        if path is not None and (game := pick_game(library, path)) is not None:
            inspect_game(chess, options, library, game)


def pick_resume(library, path=None):
    if path is None:
        path = pick_saved(library)
    if path is None or (game := pick_game(library, path)) is None:
        return None
    board = game.end().board()
    if game.headers["Result"] != "*" or board.is_game_over():
        result = game.headers["Result"] if game.headers["Result"] != "*" else board.result()
        if choose(f"Completed game — {plain(result)}", ("Inspect this game", "Back")) == 0:
            return game, None
        return None
    players = game.headers.get("WhiteType"), game.headers.get("BlackType")
    if players in {("human", "human"), ("human", "program"), ("program", "human")}:
        match = Match(board, "program" in players, players[0] == "human")
        if match.computer:
            try:
                match.revert_points = parse_revert_points(game.headers["RevertPoints"])
            except (KeyError, ValueError):
                pass
            try:
                floor = int(game.headers["RewindFloor"])
                if 0 <= floor <= len(board.move_stack):
                    match.rewind_floor = floor
            except (KeyError, ValueError):
                pass
    else:
        match = pick_match(board)
        if match is None:
            return None
    return game, match


def resume_game(chess, options, library):
    selected = pick_resume(library)
    if selected is None:
        return
    game, match = selected
    if match is None:
        inspect_game(chess, options, library, game)
    else:
        launch_match(chess, options, library, match)


def play_menu(chess, args, options, library):
    selection = 0
    while True:
        selection = choose("Play", (
            "New game vs computer", "New game vs human", "Resume saved game", "Manage saves", "Back",
        ), selected=selection)
        if selection == 4:
            return
        if selection == 2:
            resume_game(chess, options, library)
        elif selection == 3:
            manage_saves_menu(library)
        else:
            launch_match(
                chess, options, library, Match(chess.Board(), selection == 0, selection != 0 or args.color == "white"),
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
            run_match(chess, settings.options, library, Match(chess.Board(), True, args.color == "white"))
        else:
            selection = 0
            while True:
                selection = choose("Chess", ("Play", "Options", "Inspect", "Exit"), selected=selection)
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
