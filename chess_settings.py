"""Read and save the CLI's settings with one-run overrides."""

import json
from dataclasses import asdict, dataclass, field, replace
from math import isfinite
from pathlib import Path
from string import hexdigits
from tempfile import NamedTemporaryFile
from unicodedata import category


DIFFICULTIES = {"easy": 0, "medium": 6, "hard": 13, "max": 20}
PIECE_NAMES = {"K": "King", "Q": "Queen", "R": "Rook", "B": "Bishop", "N": "Knight", "P": "Pawn"}
DEFAULT_PIECE_SYMBOLS = {piece: piece for piece in (*PIECE_NAMES, *map(str.lower, PIECE_NAMES))}
DEFAULT_BOARD_COLORS = {"light": "#005F5F", "dark": "#4E4E4E"}
DEFAULT_THEME = "Default"


@dataclass(frozen=True)
class ThemeProfile:
    piece_symbols: dict[str, str] = field(default_factory=DEFAULT_PIECE_SYMBOLS.copy)
    board_colors: dict[str, str] = field(default_factory=DEFAULT_BOARD_COLORS.copy)


@dataclass(frozen=True)
class Options:
    elo: int | None = None
    rotate_pvp: bool = True
    difficulty: str | None = None
    thinking_seconds: float = 1.0
    revert_points: int = 3
    engine: str | None = None
    active_theme: str = DEFAULT_THEME
    themes: dict[str, ThemeProfile] = field(default_factory=dict)
    _piece_overrides: dict[str, str] = field(default_factory=dict)
    _strict_strength: bool = False

    @property
    def theme(self):
        theme = ThemeProfile() if self.active_theme == DEFAULT_THEME else self.themes[self.active_theme]
        if self._piece_overrides:
            theme = replace(theme, piece_symbols=theme.piece_symbols | self._piece_overrides)
        return theme


class ConfigError(Exception):
    pass


def is_piece_symbol(symbol):
    return (
        isinstance(symbol, str) and len(symbol) == 1 and symbol.isprintable()
        and not symbol.isspace() and not category(symbol).startswith("M")
    )


def parse_elo(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError("Enter a whole-number Elo.") from None


def parse_thinking_seconds(value):
    message = "Enter a positive number of seconds."
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(message) from None
    if seconds <= 0 or not isfinite(seconds * 1000):
        raise ValueError(message)
    return seconds


def parse_revert_points(value):
    message = "Enter a whole number of revert points, or -1 for unlimited."
    if not isinstance(value, str) and type(value) is not int:
        raise ValueError(message)
    try:
        points = int(value)
    except ValueError:
        raise ValueError(message) from None
    if points < -1:
        raise ValueError(message)
    return points


def format_revert_points(points):
    return "Unlimited" if points == -1 else str(points)


def parse_hex_color(value):
    code = value.removeprefix("#") if isinstance(value, str) else ""
    if len(code) not in (3, 6) or any(digit not in hexdigits for digit in code):
        raise ValueError("Enter a hex color with 3 or 6 digits, such as #372 or #336622.")
    if len(code) == 3:
        code = "".join(digit * 2 for digit in code)
    return f"#{code.upper()}"


def validate_theme_name(name, themes):
    if not name or name != name.strip() or not name.isprintable():
        raise ValueError("Enter a visible profile name.")
    if name.casefold() == DEFAULT_THEME.casefold():
        raise ValueError("Default is reserved for the built-in profile.")
    if any(name.casefold() == existing.casefold() for existing in themes):
        raise ValueError("A profile with that name already exists.")


def decode_theme(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a theme object.")
    if data.keys() - {"piece_symbols", "board_colors"}:
        raise ValueError("Theme profiles support piece_symbols and board_colors.")
    symbols = data.get("piece_symbols", {})
    if not isinstance(symbols, dict) or any(
        piece not in DEFAULT_PIECE_SYMBOLS or not is_piece_symbol(symbol)
        for piece, symbol in symbols.items()
    ):
        raise ValueError("piece_symbols must map standard piece letters to individual visible characters.")

    colors = data.get("board_colors", {})
    if not isinstance(colors, dict) or colors.keys() - DEFAULT_BOARD_COLORS.keys():
        raise ValueError("board_colors must be an object with light and dark keys.")
    normalized_colors = {}
    for square, color in colors.items():
        try:
            normalized_colors[square] = parse_hex_color(color)
        except ValueError:
            raise ValueError(f"board_colors.{square} must be a hex color.") from None

    return ThemeProfile(DEFAULT_PIECE_SYMBOLS | symbols, DEFAULT_BOARD_COLORS | normalized_colors)


def decode_options(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")

    defaults = Options()
    legacy_keys = {"piece_symbols", "board_colors"}
    unknown = data.keys() - legacy_keys - {
        "elo", "rotate_pvp", "difficulty", "thinking_seconds", "revert_points", "engine", "active_theme", "themes",
    }
    if unknown:
        raise ValueError(f"Unknown settings {', '.join(sorted(unknown))}.")

    elo = data.get("elo", defaults.elo)
    if elo is not None and type(elo) is not int:
        raise ValueError("elo must be an integer or null.")
    rotate_pvp = data.get("rotate_pvp", defaults.rotate_pvp)
    if not isinstance(rotate_pvp, bool):
        raise ValueError("rotate_pvp must be true or false.")
    difficulty = data.get("difficulty")
    if difficulty is not None and (not isinstance(difficulty, str) or difficulty not in DIFFICULTIES):
        raise ValueError(f"difficulty must be null or one of {', '.join(DIFFICULTIES)}.")
    thinking_seconds = data.get("thinking_seconds", defaults.thinking_seconds)
    if type(thinking_seconds) not in (int, float):
        raise ValueError("thinking_seconds must be a positive number.")
    thinking_seconds = parse_thinking_seconds(thinking_seconds)
    revert_points = data.get("revert_points", defaults.revert_points)
    if type(revert_points) is not int:
        raise ValueError("revert_points must be an integer.")
    revert_points = parse_revert_points(revert_points)
    engine = data.get("engine")
    if engine is not None and (not isinstance(engine, str) or not engine.strip() or "\0" in engine):
        raise ValueError("engine must be an executable path or null.")

    themes = {}
    active = data.get("active_theme", DEFAULT_THEME)
    legacy = {key: data[key] for key in legacy_keys & data.keys()}
    if legacy:
        if data.keys() & {"themes", "active_theme"}:
            raise ValueError("Put piece_symbols and board_colors inside a theme profile.")
        theme = decode_theme(legacy)
        if theme != ThemeProfile():
            active = "Custom"
            themes[active] = theme
    else:
        profiles = data.get("themes", {})
        if not isinstance(profiles, dict):
            raise ValueError("themes must map profile names to theme objects.")
        for name, profile in profiles.items():
            validate_theme_name(name, themes)
            themes[name] = decode_theme(profile)
    if not isinstance(active, str) or (active != DEFAULT_THEME and active not in themes):
        raise ValueError("active_theme must name an existing profile.")
    return Options(
        elo=elo, rotate_pvp=rotate_pvp, difficulty=difficulty, thinking_seconds=thinking_seconds,
        revert_points=revert_points, engine=engine, active_theme=active, themes=themes,
    )


class SettingsFile:
    def __init__(self, path, overrides):
        self.path = path.expanduser().resolve()
        self.overrides = overrides.copy()
        self.piece_overrides = self.overrides.pop("piece_symbols", {}).copy()
        self.saved = self.read()
        if self.saved is None:
            self.saved = Options()
            self.write(self.saved)

    @property
    def options(self):
        return replace(
            self.saved, **self.overrides, _piece_overrides=self.piece_overrides,
            _strict_strength=bool(self.overrides.keys() & {"elo", "difficulty"}),
        )

    def update(self, **changes):
        self.commit(replace(self.read() or self.saved, **changes))
        for key in changes:
            self.overrides.pop(key, None)

    def commit(self, saved):
        self.write(saved)
        self.saved = saved

    def select_theme(self, name):
        saved = self.read() or self.saved
        if name != DEFAULT_THEME and name not in saved.themes:
            raise ValueError("That profile is no longer available.")
        self.commit(replace(saved, active_theme=name))

    def create_theme(self, name):
        saved = self.read() or self.saved
        validate_theme_name(name, saved.themes)
        self.commit(replace(saved, active_theme=name, themes=saved.themes | {name: saved.theme}))

    def delete_theme(self, name):
        saved = self.read() or self.saved
        if name not in saved.themes:
            raise ValueError("Choose an existing custom profile.")
        themes = saved.themes.copy()
        del themes[name]
        active = DEFAULT_THEME if name == saved.active_theme else saved.active_theme
        self.commit(replace(saved, themes=themes, active_theme=active))

    def update_theme(self, *, piece_symbols=None, board_colors=None):
        saved = self.read() or self.saved
        name = self.saved.active_theme
        if name != DEFAULT_THEME and name not in saved.themes:
            raise ValueError("That profile is no longer available.")
        theme = ThemeProfile() if name == DEFAULT_THEME else saved.themes[name]
        updated = replace(
            theme,
            piece_symbols=theme.piece_symbols | (piece_symbols or {}),
            board_colors=theme.board_colors | (board_colors or {}),
        )
        if updated != theme:
            if name == DEFAULT_THEME:
                used_names = {profile.casefold() for profile in saved.themes}
                name = "Custom"
                suffix = 2
                while name.casefold() in used_names:
                    name = f"Custom {suffix}"
                    suffix += 1
            self.commit(replace(saved, active_theme=name, themes=saved.themes | {name: updated}))
        for piece in piece_symbols or {}:
            self.piece_overrides.pop(piece, None)

    def read(self):
        try:
            with self.path.open(encoding="utf-8") as source:
                return decode_options(json.load(source))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise ConfigError(f"{self.path} — {error}") from None

    def write(self, options):
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent, prefix=f".{self.path.name}.", delete=False,
            ) as output:
                temporary = Path(output.name)
                data = asdict(options)
                del data["_piece_overrides"]
                del data["_strict_strength"]
                json.dump(data, output, ensure_ascii=False, indent=2)
                output.write("\n")
            temporary.replace(self.path)
        except OSError as error:
            raise ConfigError(f"{self.path} — {error}") from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
