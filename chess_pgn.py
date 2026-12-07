"""PGN files stored alongside the application's settings."""

from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile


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

    def save(self, board, result, white, black, *, computer_is_white=None):
        game = self.pgn.Game.from_board(board)
        game.headers.update({
            "Date": datetime.now().strftime("%Y.%m.%d"),
            "Result": result,
            "White": white,
            "Black": black,
            "WhiteType": "program" if computer_is_white is True else "human",
            "BlackType": "program" if computer_is_white is False else "human",
        })
        self.directory.mkdir(parents=True, exist_ok=True)
        prefix = datetime.now().strftime("game-%Y%m%d-%H%M%S-")
        temporary = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.directory, prefix=f".{prefix}", delete=False,
            ) as output:
                temporary = Path(output.name)
                game.accept(self.pgn.FileExporter(output))
            destination = temporary.with_name(f"{temporary.name[1:]}.pgn")
            destination.hardlink_to(temporary)
            return destination
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
