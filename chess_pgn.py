"""PGN files stored alongside the application's settings."""

from contextlib import contextmanager
from datetime import datetime
from itertools import count
from pathlib import Path
from shutil import copyfile
from tempfile import NamedTemporaryFile


@contextmanager
def staged_file(directory, prefix=".pgn-"):
    with NamedTemporaryFile(dir=directory, prefix=prefix, delete=False) as output:
        temporary = Path(output.name)
    try:
        yield temporary
    finally:
        temporary.unlink(missing_ok=True)


class GameLibrary:
    def __init__(self, pgn, directory):
        self.pgn = pgn
        self.directory = directory

    def files(self):
        try:
            return sorted(
                (path for path in self.directory.iterdir() if path.suffix.lower() == ".pgn" and path.is_file()),
                reverse=True,
            )
        except FileNotFoundError:
            return []

    def read(self, path):
        class Reader(self.pgn.GameBuilder):
            def begin_game(self):
                super().begin_game()
                self.recognized = False

            def visit_header(self, tagname, tagvalue):
                self.recognized = True
                super().visit_header(tagname, tagvalue)

            def visit_result(self, result):
                self.recognized = True
                super().visit_result(result)

            def visit_move(self, board, move):
                self.recognized = True
                if not move:
                    self.handle_error(ValueError("Null moves are unsupported."))
                super().visit_move(board, move)

            def handle_error(self, error):
                self.game.errors.append(error)

        if not path.is_file():
            raise OSError("Choose a readable PGN file.")
        games = []
        with path.open(encoding="utf-8-sig") as source:
            while True:
                reader = Reader()
                game = self.pgn.read_game(source, Visitor=lambda: reader)
                if game is None:
                    break
                number = len(games) + 1
                if game.errors:
                    raise ValueError(f"Game {number}: {game.errors[0]}")
                if not reader.recognized:
                    raise ValueError(f"Game {number} is not recognized as PGN.")
                board = game.board()
                if board.uci_variant != "chess" or board.chess960:
                    raise ValueError(f"Game {number} uses an unsupported chess variant.")
                if not board.is_valid():
                    raise ValueError(f"Game {number} has an invalid starting position.")
                games.append(game)
        if not games:
            raise ValueError("The file contains no PGN games.")
        return games

    def import_pgn(self, source):
        if not source.is_file():
            raise OSError("Choose a readable PGN file.")
        self.directory.mkdir(parents=True, exist_ok=True)
        with staged_file(self.directory) as temporary:
            copyfile(source, temporary)
            self.read(temporary)
            for number in count(1):
                stem = source.stem if number == 1 else f"{source.stem}-{number}"
                destination = self.directory / f"{stem}.pgn"
                try:
                    destination.hardlink_to(temporary)
                except FileExistsError:
                    continue
                return destination

    def export_pgn(self, source, destination):
        if destination.is_dir():
            destination = destination / source.name
        with staged_file(destination.parent) as temporary:
            copyfile(source, temporary)
            try:
                destination.hardlink_to(temporary)
            except FileExistsError:
                raise ValueError(f"Destination already exists: {destination}") from None
        return destination

    def save(self, board, result, white, black, *, computer_is_white=None, revert_points=None, rewind_floor=0):
        game = self.pgn.Game.from_board(board)
        game.headers.update({
            "Date": datetime.now().strftime("%Y.%m.%d"),
            "Result": result,
            "White": white,
            "Black": black,
            "WhiteType": "program" if computer_is_white is True else "human",
            "BlackType": "program" if computer_is_white is False else "human",
        })
        if revert_points is not None:
            game.headers["RevertPoints"] = str(revert_points)
        if rewind_floor:
            game.headers["RewindFloor"] = str(rewind_floor)
        self.directory.mkdir(parents=True, exist_ok=True)
        prefix = datetime.now().strftime("game-%Y%m%d-%H%M%S-")
        with staged_file(self.directory, f".{prefix}") as temporary:
            with temporary.open("w", encoding="utf-8") as output:
                game.accept(self.pgn.FileExporter(output))
            destination = temporary.with_name(f"{temporary.name[1:]}.pgn")
            destination.hardlink_to(temporary)
            return destination
