"""Discover and play against a UCI chess engine."""

import asyncio
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from os.path import expanduser
from pathlib import Path

from chess_settings import DIFFICULTIES, parse_elo


def engine_path(executable):
    if executable:
        expanded = expanduser(executable)
        return str(Path(shutil.which(expanded) or expanded).absolute())
    bundled = Path(__file__).with_name(".stockfish") / "stockfish"
    for candidate in (bundled, "stockfish", "/usr/games/stockfish"):
        if found := shutil.which(candidate):
            return found
    raise FileNotFoundError("Stockfish executable not found. Choose an engine in Options or pass --engine.")


def option_range(option):
    if option and option.type == "spin" and option.min is not None and option.max is not None and option.min <= option.max:
        return option.min, option.max
    return None


@dataclass(frozen=True)
class EngineInfo:
    name: str
    elo_range: tuple[int, int] | None
    skill_range: tuple[int, int] | None

    def saved_elo(self, rating):
        if self.elo_range is None:
            return None
        low, high = self.elo_range
        return min(high, max(low, low if rating is None else rating))

    def parse_rating(self, value):
        if self.elo_range is None:
            raise ValueError("Native Elo is unavailable for this engine.")
        low, high = self.elo_range
        rating = parse_elo(value)
        if not low <= rating <= high:
            raise ValueError(f"Enter an Elo from {low} to {high}.")
        return rating

    def supports_preset(self, name):
        if self.skill_range is None or name not in DIFFICULTIES:
            return False
        low, high = self.skill_range
        return low <= DIFFICULTIES[name] <= high


class EnginePlayer:
    def __init__(self, api, runner, protocol, thinking_seconds):
        self.api = api
        self.runner = runner
        self.protocol = protocol
        self.thinking_seconds = thinking_seconds
        name = "".join(char for char in protocol.id.get("name", "") if char.isprintable()).strip()
        self.info = EngineInfo(
            name or "Chess engine",
            option_range(protocol.options.get("UCI_Elo")),
            option_range(protocol.options.get("Skill Level")),
        )
        self.strength = "engine default"

    def configure_strength(self, options):
        if options.difficulty and (options._strict_strength or self.info.supports_preset(options.difficulty)):
            self.set_strength("difficulty", options.difficulty)
        elif options._strict_strength:
            self.set_strength("elo", options.elo)
        elif (rating := self.info.saved_elo(options.elo)) is not None:
            self.set_strength("elo", rating)

    def set_strength(self, mode, value):
        if mode == "difficulty":
            if value not in DIFFICULTIES:
                raise ValueError(f"Choose a difficulty from {', '.join(DIFFICULTIES)}.")
            if not self.info.supports_preset(value):
                raise ValueError(f"The {value} preset is unavailable for this engine.")
            skill = DIFFICULTIES[value]
            config = {"Skill Level": skill}
            label = f"{value} (skill {skill})"
        else:
            rating = self.info.parse_rating(value)
            config = {"UCI_Elo": rating}
            label = f"{rating} Elo"
        if "UCI_LimitStrength" in self.protocol.options:
            config["UCI_LimitStrength"] = mode == "elo"
        self.runner.run(asyncio.wait_for(self.protocol.configure(config), timeout=10))
        self.strength = label

    def move(self, board):
        for seconds in (self.thinking_seconds, 3):
            try:
                search = self.protocol.play(board, self.api.Limit(time=seconds))
                move = self.runner.run(asyncio.wait_for(search, timeout=seconds + 10)).move
            except self.api.EngineTerminatedError:
                raise
            except (TimeoutError, self.api.EngineError) as error:
                failure = error
            else:
                if move is not None and move in board.legal_moves:
                    return move
                failure = None
        raise RuntimeError(f"{self.info.name} returned no legal move after a three-second retry.") from failure


@contextmanager
def open_engine(api, executable, thinking_seconds):
    try:
        with asyncio.Runner() as runner:
            start = api.popen_uci(engine_path(executable))
            transport, protocol = runner.run(asyncio.wait_for(start, timeout=10))
            try:
                yield EnginePlayer(api, runner, protocol, thinking_seconds)
                runner.run(asyncio.wait_for(protocol.quit(), timeout=10))
            finally:
                transport.close()
    except TimeoutError:
        raise RuntimeError("The chess engine did not respond in time.") from None
