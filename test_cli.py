import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


LAUNCHER = Path(__file__).with_name("chess.py")


class ChessCliTest(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = directory / "config.json"

    def run_cli(self, *args, input="", timeout=15):
        return subprocess.run(
            [sys.executable, str(LAUNCHER), "--config", str(self.config), *args],
            input=input,
            text=True,
            capture_output=True,
            timeout=timeout,
        )

    def make_engine(self, *, elo_options="", first_reply="e7e5", later_replies=()):
        engine = self.config.with_name("Test Engine")
        log = self.config.with_name("uci.log")
        engine.write_text(f"""#!{sys.executable}
import sys

searches = 0
for command in sys.stdin:
    with open({str(log)!r}, "a") as log:
        log.write(command)
    if command == "uci\\n":
        print("id name Test Engine", flush=True)
        if {elo_options!r}:
            print({elo_options!r}, flush=True)
            print("option name UCI_LimitStrength type check default false", flush=True)
        print("uciok", flush=True)
    elif command == "isready\\n":
        print("readyok", flush=True)
    elif command.startswith("go "):
        searches += 1
        replies = {(first_reply, *later_replies)!r}
        move = replies[searches - 1] if searches <= len(replies) else "e7e5"
        print("bestmove " + move, flush=True)
    elif command == "quit\\n":
        break
""")
        engine.chmod(0o755)
        return engine, log

    def test_selects_another_engine_and_uses_its_native_elo_range(self):
        engine, log = self.make_engine(
            elo_options="option name UCI_Elo type spin default 2000 min 1700 max 2100",
        )
        self.config.write_text('{"elo": 1000, "thinking_seconds": 0.25}')
        selected = self.run_cli(input=(
            f"2\n1\n1\n{engine}.missing\n1\n{engine}\n2\n1699\n2101\n2100\nback\n3\n"
            "1\n1\ne4\nsettings\nsave\nquit\n5\n4\n"
        ))
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertIn("Engine error", selected.stderr)
        self.assertIn("Elo: 1700 (1700–2100)", selected.stdout)
        self.assertEqual(selected.stdout.count("Enter an Elo from 1700 to 2100."), 2)
        self.assertIn("Test Engine plays e5.", selected.stdout)
        self.assertIn("Native Elo range is 1700–2100.", selected.stdout)
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved["engine"], str(engine))
        self.assertEqual(saved["elo"], 2100)
        commands = log.read_text().splitlines()
        self.assertIn("setoption name UCI_Elo value 2100", commands)
        self.assertEqual([line for line in commands if line.startswith("go ")], ["go movetime 250"])

        resumed = self.run_cli(input="1\n3\n1\nquit\n5\n4\n")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("You play White. Test Engine (Black).", resumed.stdout)

        rejected = self.run_cli("--quick-play", "--elo", "1699")
        self.assertEqual(rejected.returncode, 2, rejected.stderr)
        self.assertIn("Enter an Elo from 1700 to 2100.", rejected.stderr)

        restored = self.run_cli(input="2\n1\n1\ndefault\nback\n3\n4\n")
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertIsNone(json.loads(self.config.read_text())["engine"])

    def test_retries_a_missing_or_illegal_move_with_three_more_search_seconds(self):
        for reply in ("(none)", "e2e5"):
            with self.subTest(reply=reply):
                engine, log = self.make_engine(
                    elo_options="option name UCI_Elo type spin default 2000 min 1700 max 2100",
                    first_reply=reply,
                )
                log.write_text("")
                game = self.run_cli(
                    "--quick-play", "--engine", str(engine), "--thinking-seconds", "0.25",
                    input="e4\nquit\n",
                )
                self.assertEqual(game.returncode, 0, game.stderr)
                self.assertIn("Test Engine plays e5.", game.stdout)
                commands = log.read_text().splitlines()
                self.assertEqual([line for line in commands if line.startswith("go ")], [
                    "go movetime 250", "go movetime 3000",
                ])
                self.assertEqual([line for line in commands if line.startswith("setoption name UCI_Elo")], [
                    "setoption name UCI_Elo value 1700",
                ])

    def test_plays_against_an_engine_without_strength_controls(self):
        engine, _ = self.make_engine()
        game = self.run_cli("--quick-play", "--engine", str(engine), input="settings\ne4\nquit\n")
        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertIn("Test Engine plays e5.", game.stdout)
        self.assertIn("Native Elo is unavailable for this engine.", game.stdout)

    def test_revert_and_forward_preserve_points_until_a_replacement_move(self):
        engine, log = self.make_engine(later_replies=("b8c6", "d7d5"))
        self.config.write_text('{"revert_points": 1}')
        game = self.run_cli(
            "--quick-play", "--engine", str(engine),
            input=(
                "revert\ne4\nNf3\nrevert\nrevert\nforward\nforward\nforward\n"
                "revert\nrevert\ninvalid\nsettings\nd4\nforward\nrevert\nsettings\nsave\nquit\n"
            ),
        )
        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertEqual(game.stdout.count("Turn reverted."), 4)
        self.assertEqual(game.stdout.count("Turn restored."), 2)
        self.assertEqual(game.stdout.count("There is no reverted turn to restore."), 2)
        self.assertIn("There is no previous turn to revert.", game.stdout)
        self.assertIn("No revert points remaining.", game.stdout)
        self.assertIn("Revert points remaining: 1.", game.stdout)
        self.assertIn("Revert points remaining: 0.", game.stdout)
        self.assertEqual(log.read_text().count("go movetime"), 3)
        saved, = self.config.with_name("games").glob("*.pgn")
        self.assertIn('1. d4 d5 *', saved.read_text())
        resumed = self.run_cli("--engine", str(engine), input="1\n3\n1\nrevert\nquit\n5\n4\n")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("No revert points remaining.", resumed.stdout)

    def test_revert_is_unlimited_for_black_when_configured_and_unavailable_in_pvp(self):
        engine, _ = self.make_engine(first_reply="e2e4", later_replies=("g1f3", "d2d4"))
        game = self.run_cli(
            "--engine", str(engine), "--color", "black",
            input=(
                "2\n1\n4\n-2\n-1\nback\n3\n"
                "1\n1\nrevert\ne5\nrevert\nc5\nsettings\nquit\n2\nrevert\nforward\nquit\n5\n4\n"
            ),
        )
        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertEqual(json.loads(self.config.read_text())["revert_points"], -1)
        self.assertIn("Enter a whole number of revert points, or -1 for unlimited.", game.stdout)
        self.assertIn("There is no previous turn to revert.", game.stdout)
        self.assertIn("Turn reverted.", game.stdout)
        self.assertIn("Revert points remaining: Unlimited.", game.stdout)
        self.assertEqual(game.stdout.count("Revert and forward are only available against the computer."), 2)

    def test_theme_profiles_keep_separate_palettes_and_symbols(self):
        created = self.run_cli(input=(
            "2\n2\n2\n2\nForest\n4\n"
            "3\n1\n5\n♘\n7\n3\n4\n1\n#372\n3\n"
            "2\n2\nDusk\n4\n"
            "3\n1\n5\nX\n7\n3\n4\n1\n#abc\n3\n5\n3\n4\n"
        ))
        self.assertEqual(created.returncode, 0, created.stderr)
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved["active_theme"], "Dusk")
        self.assertEqual(set(saved["themes"]), {"Forest", "Dusk"})
        self.assertEqual(saved["themes"]["Forest"]["piece_symbols"]["N"], "♘")
        self.assertEqual(saved["themes"]["Forest"]["board_colors"]["light"], "#337722")
        self.assertEqual(saved["themes"]["Dusk"]["piece_symbols"]["N"], "X")
        self.assertEqual(saved["themes"]["Dusk"]["board_colors"]["light"], "#AABBCC")

        picked = self.run_cli(input="2\n2\n2\n1\n3\n4\n5\n3\n1\n2\nquit\n5\n4\n")
        self.assertIn("1    R ♘ B Q K B ♘ R", picked.stdout)
        self.assertEqual(json.loads(self.config.read_text())["active_theme"], "Forest")

        deleted = self.run_cli(input="2\n2\n2\n3\n2\ny\n4\n5\n3\n1\n2\nquit\n5\n4\n")
        self.assertIn("1    R N B Q K B N R", deleted.stdout)
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved["active_theme"], "Default")
        self.assertEqual(set(saved["themes"]), {"Dusk"})

    def test_legacy_theme_is_saved_as_custom_on_first_settings_change(self):
        self.config.write_text('{"piece_symbols":{"Q":"♕"},"board_colors":{"light":"#fff"}}')
        game = self.run_cli("--piece", "N=X", input="2\n2\n1\n5\n3\n1\n2\nquit\n5\n4\n")
        self.assertIn("1    R X B ♕ K B X R", game.stdout)
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved["active_theme"], "Custom")
        custom = saved["themes"]["Custom"]
        self.assertEqual(custom["piece_symbols"]["Q"], "♕")
        self.assertEqual(custom["piece_symbols"]["N"], "N")
        self.assertEqual(custom["board_colors"]["light"], "#FFFFFF")

    def test_default_name_is_reserved_and_profile_deletion_can_be_cancelled(self):
        run = self.run_cli(input=(
            "2\n2\n2\n2\ndefault\nForest\n2\nFOREST\n\n3\n1\nn\n4\n5\n3\n4\n"
        ))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Default is reserved", run.stdout)
        self.assertIn("A profile with that name already exists", run.stdout)
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved["active_theme"], "Forest")
        self.assertEqual(set(saved["themes"]), {"Forest"})

    def test_saves_snapshots_and_final_result(self):
        run = self.run_cli(input="1\n2\nf3\nsave\ne5\nsave\ng4\nQh4#\ny\n5\n4\n")
        saves = [path.read_text() for path in (self.config.parent / "games").glob("*.pgn")]
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(len(saves), 3, run.stdout)
        self.assertTrue(any("1. f3 *" in game for game in saves))
        self.assertTrue(any("1. f3 e5 *" in game for game in saves))
        self.assertTrue(any('[Result "0-1"]' in game and "Qh4# 0-1" in game for game in saves))

    def test_load_switches_opponents_and_saves_the_current_game_on_request(self):
        engine, _ = self.make_engine()
        directory = self.config.with_name("games")
        directory.mkdir()
        (directory / "computer.pgn").write_text(
            '[WhiteType "program"]\n[BlackType "human"]\n[RevertPoints "2"]\n\n1. d4 *\n',
        )
        local = self.config.with_name("Local game.pgn")
        local.write_text('[WhiteType "human"]\n[BlackType "human"]\n\n1. c4 *\n')

        run = self.run_cli(
            "--engine", str(engine),
            input=f"1\n2\ne4\nload\nback\nload\n1\ny\nsettings\nload {local}\nn\ne5\nsave\nquit\n5\n4\n",
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("You play Black. Test Engine (White).", run.stdout)
        self.assertIn("Revert points remaining: 2.", run.stdout)
        self.assertIn("Black plays e5.", run.stdout)
        self.assertEqual(run.stdout.count("Save current game before loading?"), 2)
        snapshots = [path.read_text() for path in directory.glob("game-*.pgn")]
        self.assertEqual(len(snapshots), 2)
        self.assertTrue(any("1. e4 *" in snapshot for snapshot in snapshots))
        self.assertTrue(any("1. c4 e5 *" in snapshot for snapshot in snapshots))

    def test_failed_or_cancelled_load_leaves_the_current_position_playable(self):
        blocked = self.config.with_name("games")
        blocked.write_text("existing data")
        local = self.config.with_name("local.pgn")
        local.write_text('[WhiteType "human"]\n[BlackType "human"]\n\n1. d4 *\n')
        computer = self.config.with_name("computer.pgn")
        computer.write_text('[WhiteType "human"]\n[BlackType "program"]\n\n1. c4 *\n')
        run = self.run_cli(
            "--engine", str(self.config.with_name("missing-engine")),
            input=(
                f"1\n2\ne4\nload {local}.missing\nload {local}\ncancel\n"
                f"load {local}\ny\ne5\nload {computer}\nn\nNf3\nquit\n5\n4\n"
            ),
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Could not open PGN", run.stdout)
        self.assertIn("Could not save PGN", run.stdout)
        self.assertIn("Could not start loaded game", run.stdout)
        self.assertIn("Black plays e5.", run.stdout)
        self.assertIn("White plays Nf3.", run.stdout)
        self.assertEqual(blocked.read_text(), "existing data")

    def test_load_opens_a_completed_game_from_a_collection_in_quick_play(self):
        engine, _ = self.make_engine()
        source = self.config.with_name("collection.pgn")
        source.write_text("1. e4 *\n\n1. f3 e5 2. g4 Qh4# 0-1\n")
        run = self.run_cli(
            "--quick-play", "--engine", str(engine),
            input=f"load {source}\n2\n1\nn\nnext\nback\n",
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Completed game — 0-1", run.stdout)
        self.assertIn("Position 1 | Black to move | Last move: f3", run.stdout)

    def test_import_and_export_preserve_pgn_collection(self):
        source = self.config.with_name("Opening collection.PGN")
        content = (
            '\ufeff1. e4 (1. d4 {Début}) *\r\n\r\n'
            '[WhiteType "human"]\r\n[BlackType "human"]\r\n\r\n1. c4 *\r\n'
        ).encode("utf-8")
        source.write_bytes(content)
        existing = self.config.with_name("existing.pgn")
        existing.write_bytes(b"keep this file")
        backup = self.config.with_name("Backup folder")
        backup.mkdir()

        run = self.run_cli(input=(
            f"1\n4\n1\n{source}\n1\n{source}\n2\n2\n{existing}\n2\n2\n{backup}\n"
            "4\n3\n2\n2\ne5\nquit\n5\n4\n"
        ))

        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.count("Game ended."), 1)
        self.assertEqual(run.stdout.count("Imported PGN"), 2)
        self.assertIn("Destination already exists", run.stdout)
        self.assertIn("Exported PGN", run.stdout)
        self.assertIn("Black plays e5.", run.stdout)
        directory = self.config.parent / "games"
        self.assertEqual(
            {path.name: path.read_bytes() for path in directory.iterdir()},
            {"Opening collection.pgn": content, "Opening collection-2.pgn": content},
        )
        self.assertEqual((backup / "Opening collection-2.pgn").read_bytes(), content)
        self.assertEqual(existing.read_bytes(), b"keep this file")
        self.assertEqual(source.read_bytes(), content)

    def test_manage_saves_rejects_bad_import_and_confirms_deletion(self):
        bad = self.config.with_name("invalid.pgn")
        bad.write_text("1. e4 *\n\n1. e5 *\n")
        source = self.config.with_name("source.pgn")
        source.write_text("1. d4 *\n")
        directory = self.config.parent / "games"

        run = self.run_cli(input=f"1\n4\n2\n1\n{bad}\n1\n{source}\n3\n1\n\n4\n5\n4\n")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("Game ended.", run.stdout)
        self.assertIn("No saved PGN games", run.stdout)
        self.assertIn("Could not import PGN — Game 2", run.stdout)
        self.assertEqual(list(directory.iterdir()), [directory / source.name])

        run = self.run_cli(input="1\n4\n3\n1\ny\n3\n4\n5\n4\n")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("Game ended.", run.stdout)
        self.assertIn("Deleted source.pgn", run.stdout)
        self.assertIn("No saved PGN games", run.stdout)
        self.assertEqual(list(directory.iterdir()), [])
        self.assertEqual(source.read_text(), "1. d4 *\n")

    def test_resume_preserves_history_for_draw_claim(self):
        first = self.run_cli(input="1\n2\nNf3\nNf6\nNg1\nNg8\nNf3\nNf6\nNg1\nsave\nquit\n5\n4\n")
        self.assertIn("Saved PGN", first.stdout)
        resumed = self.run_cli(input="1\n3\n1\nclaim\ny\n5\n4\n")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("Black to move>", resumed.stdout)
        self.assertIn("1/2-1/2 (draw claimed)", resumed.stdout)
        saves = [path.read_text() for path in (self.config.parent / "games").glob("*.pgn")]
        self.assertTrue(any('[Result "1/2-1/2"]' in game for game in saves))

    def test_resume_preserves_stockfish_side(self):
        saved = self.run_cli("--quick-play", "--color", "black", input="save\nquit\n")
        self.assertIn("Saved PGN", saved.stdout)
        resumed = self.run_cli(input="1\n3\n1\nquit\n5\n4\n")
        self.assertIn("You play Black", resumed.stdout)
        self.assertNotRegex(resumed.stdout, r"Stockfish[^\n]* plays ")
        self.assertIn("Your move>", resumed.stdout)

    def test_inspects_a_variation_and_saves_a_local_continuation(self):
        source = self.config.with_name("Opening lines.pgn")
        text = "1. e4 (1. d4 {Queen pawn} d5 (1... Nf6 {Indian})) e5 *\n"
        source.write_text(text)
        run = self.run_cli(input=(
            f"3\n1\n{source}\nprev\nline\n2\nline\n2\nplay\n2\nc4\nsave\nquit\n"
            "prev\nnext\nnext\nback\n3\n4\n"
        ))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Position 0 | White to move", run.stdout)
        self.assertIn("At the starting position.", run.stdout)
        self.assertIn("Queen pawn", run.stdout)
        self.assertEqual(run.stdout.count("Position 2 | White to move | Last move: Nf6"), 2)
        self.assertIn("Position 2 | White to move | Last move: d5", run.stdout)
        self.assertIn("At the end of this line.", run.stdout)
        self.assertIn("White plays c4.", run.stdout)
        save, = (self.config.parent / "games").glob("*.pgn")
        self.assertIn("1. d4 Nf6 2. c4 *", save.read_text())
        self.assertEqual(source.read_text(), text)

    def test_saving_a_rewound_inspect_continuation_keeps_its_start_and_points(self):
        source = self.config.with_name("opening.pgn")
        source.write_text("1. e4 e5 *\n")
        engine, _ = self.make_engine(first_reply="b8c6")
        run = self.run_cli(
            "--engine", str(engine),
            input=(
                f"3\n1\n{source}\nnext\nnext\nplay\n1\n1\nNf3\nrevert\nrevert\n"
                "save\nforward\nquit\nback\n3\n4\n"
            ),
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("There is no previous turn to revert.", run.stdout)
        self.assertIn("Turn restored.", run.stdout)
        save, = self.config.with_name("games").glob("*.pgn")
        self.assertIn("1. e4 e5 *", save.read_text())

        resumed = self.run_cli("--engine", str(engine), input="1\n3\n1\nrevert\nsettings\nquit\n5\n4\n")
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("There is no previous turn to revert.", resumed.stdout)
        self.assertIn("Revert points remaining: 3.", resumed.stdout)

    def test_inspects_custom_start_from_collection_and_can_play_stockfish(self):
        source = self.config.with_name("collection.pgn")
        fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR b KQkq - 0 12"
        source.write_text(f'1. e4 *\n\n[SetUp "1"]\n[FEN "{fen}"]\n\n12... e5 *\n')
        inputs = f"3\n1\n{source}\n2\nnext\nprev\nplay\n1\n1\n"
        run = self.run_cli(input=inputs + "save\nquit\nback\n3\n4\n")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Position 0 | Black to move", run.stdout)
        self.assertIn("Position 1 | White to move | Last move: e5", run.stdout)
        self.assertRegex(run.stdout, r"Stockfish[^\n]* plays ")
        save, = (self.config.parent / "games").glob("*.pgn")
        self.assertIn(f'[FEN "{fen}"]', save.read_text())
        failed = self.run_cli("--engine", "/missing/stockfish", input=inputs + "next\nback\n3\n4\n")
        self.assertIn("Engine error", failed.stderr)
        self.assertEqual(failed.stdout.count("Position 1 | White to move | Last move: e5"), 2)

    def test_inspect_library_can_page_and_reports_bad_files(self):
        directory = self.config.parent / "games"
        directory.mkdir()
        for index in range(10):
            (directory / f"{index}.pgn").write_text("1. d4 *\n" if index == 0 else "1. e4 *\n")
        bad = self.config.with_name("bad.pgn")
        bad.write_text("1. e5 *\n")
        empty = self.config.with_name("empty.pgn")
        empty.touch()
        run = self.run_cli(input=(
            f"3\n1\n{bad}\n1\n{empty}\n1\n{directory}/missing.pgn\n"
            "2\n7\n4\nnext\nback\n3\n4\n"
        ))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.count("Could not open PGN"), 3)
        self.assertIn("Position 1 | Black to move | Last move: d4", run.stdout)

    def test_completed_save_opens_for_inspection_and_blocks_terminal_play(self):
        directory = self.config.parent / "games"
        directory.mkdir()
        (directory / "finished.pgn").write_text("1. f3 e5 2. g4 Qh4# 0-1\n")
        run = self.run_cli(input="1\n3\n1\n1\nnext\nnext\nnext\nnext\nplay\nprev\nback\n5\n4\n")
        self.assertIn("Completed game — 0-1", run.stdout)
        self.assertIn("Position 4 | White to move | Last move: Qh4#", run.stdout)
        self.assertIn("This position has already ended.", run.stdout)
        self.assertIn("Position 3 | Black to move | Last move: g4", run.stdout)

    def test_save_failure_leaves_game_playable(self):
        blocked = self.config.parent / "games"
        blocked.write_text("existing data")
        run = self.run_cli(input="1\n2\nsave\ne4\nquit\n5\n4\n")
        self.assertIn("Could not save PGN", run.stdout)
        self.assertIn("White plays e4", run.stdout)
        self.assertEqual(blocked.read_text(), "existing data")

    def test_move_and_switch_strength_with_stockfish(self):
        game = self.run_cli(
            "--quick-play", "--difficulty", "easy",
            input="e2e5\ne4\nelo 1500\nNf3\ndifficulty hard\nquit\n",
        )

        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertIn("8    r n b q k b n r\n", game.stdout)
        self.assertIn("1    R N B Q K B N R\n\n     a b c d e f g h\n", game.stdout)
        self.assertIn("Illegal move", game.stdout)
        replies = list(re.finditer(r"Stockfish[^\n]* plays ", game.stdout))
        self.assertEqual(len(replies), 2)
        before_reply = game.stdout[:replies[0].start()]
        self.assertIn("4    . . . . P . . .\n", before_reply)
        self.assertIn("Strength is now 1500 Elo.", game.stdout)
        self.assertIn("Strength is now hard (skill 13).", game.stdout)
        self.assertIn("Game ended.", game.stdout)

    def test_custom_pieces_stay_aligned_from_blacks_side(self):
        game = self.run_cli(
            "--quick-play", "--color", "black", "--piece", "K=♔", "--piece", "k=王",
            input="quit\n",
        )

        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertRegex(game.stdout, r"(?m)^1    .{9}♔")
        self.assertIn("8    r  n  b  王 q  b  n  r\n\n     h  g  f  e  d  c  b  a\n", game.stdout)

    def test_rejects_invalid_piece_overrides(self):
        for override in ("X=♔", "K=", "K=king", "K=\t", "K=\u0301"):
            with self.subTest(override=override):
                game = self.run_cli("--piece", override, timeout=5)
                self.assertEqual(game.returncode, 2)
                self.assertIn("Use PIECE=CHAR", game.stderr)

    def test_computer_game_starts_from_the_menu_at_the_native_minimum_elo(self):
        game = self.run_cli(input="1\n1\nsettings\ne4\nquit\n5\n4\n")

        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertIn("New game vs computer", game.stdout)
        bounds = re.search(r"Native Elo range is (\d+)–\d+\.", game.stdout)
        self.assertIsNotNone(bounds, game.stdout)
        self.assertIn(f"Strength is {bounds[1]} Elo.", game.stdout)
        self.assertRegex(game.stdout, r"Stockfish[^\n]* plays ")

    def test_local_play_validates_moves_and_rotates_without_an_engine(self):
        game = self.run_cli(
            "--engine", "/missing/stockfish",
            input="1\n2\ne2e5\ne4\ne5\nquit\n5\n4\n",
            timeout=5,
        )

        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertIn("Illegal move", game.stdout)
        self.assertIn("White plays e4.", game.stdout)
        self.assertIn("Black plays e5.", game.stdout)
        self.assertEqual(game.stdout.count("     a b c d e f g h\n"), 2)
        self.assertEqual(game.stdout.count("     h g f e d c b a\n"), 1)

    @unittest.skipUnless(os.name == "posix", "requires a POSIX terminal")
    def test_live_board_clears_errors_without_scrolling_or_losing_input(self):
        import fcntl
        import pty
        import select
        import struct
        import termios

        try:
            import curses
        except ImportError:
            self.skipTest("curses unavailable")
        try:
            curses.setupterm(term="xterm")
        except curses.error:
            self.skipTest("xterm terminal description unavailable")
        master, terminal = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, terminal)
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 11, 27, 0, 0))
        env = dict(os.environ, TERM="xterm", NO_COLOR="1", LINES="11", COLUMNS="27")
        game = subprocess.Popen(
            [sys.executable, str(LAUNCHER), "--config", str(self.config)],
            stdin=terminal, stdout=terminal, stderr=terminal, env=env,
        )

        def finish_process():
            if game.poll() is None:
                game.kill()
                game.wait()

        self.addCleanup(finish_process)

        def read_until(expected):
            output = bytearray()
            deadline = time.monotonic() + 6
            while expected not in output:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                    self.fail(f"Missing {expected!r} in terminal output: {output!r}")
                output.extend(os.read(master, 8192))
            return output

        read_until(b"1. Play")
        os.write(master, b"1")
        read_until(b"New game vs human")
        os.write(master, b"2")
        initial = read_until(b"White to move> \x1b[")
        redraw = b"\x1b[H\x1b[J"
        self.assertIn(redraw + b"8", initial)

        os.write(master, b"bad\r")
        invalid = read_until(b"White to move> \x1b[")
        self.assertIn(b"Illegal move.", invalid)
        self.assertRegex(invalid, rb"Illegal move\.[^\r\n]*\x1b\[11;1H")
        os.write(master, b"e")
        read_until(b"White to move> e")
        cleared = read_until(b"White to move> e")
        self.assertIn(redraw + b"8", cleared)
        self.assertNotIn(b"Illegal move.", cleared)

        os.write(master, b"4\r")
        moved = read_until(b"Black to move> \x1b[")
        self.assertIn(redraw + b"1", moved)
        self.assertIn(b"4    . . . P . . . .", moved)
        os.write(master, b"quit\r")
        read_until(b"Resume saved game")
        os.write(master, b"5")
        read_until(b"Exit")
        os.write(master, b"4")
        self.assertEqual(game.wait(timeout=6), 0)

    def test_options_change_the_rating_and_hold_the_local_board_still(self):
        game = self.run_cli(
            input="2\n1\n2\n1500\nback\n2\n1\n5\n3\n1\n2\ne4\nquit\n1\ne4\nquit\n5\n4\n",
        )

        self.assertEqual(game.returncode, 0, game.stderr)
        for label in ("PvP rotation: On", "Elo: 1500", "PvP rotation: Off"):
            self.assertIn(label, game.stdout)
        self.assertNotIn("     h g f e d c b a\n", game.stdout)
        self.assertIn("Strength is 1500 Elo.", game.stdout)

    def test_options_save_thinking_seconds_for_the_next_computer_game(self):
        edited = self.run_cli(input="2\n1\n3\n0\nNaN\n0.25\nback\n3\n4\n")
        self.assertEqual(edited.returncode, 0, edited.stderr)
        self.assertEqual(edited.stdout.count("Enter a positive number of seconds."), 2)
        self.assertEqual(json.loads(self.config.read_text())["thinking_seconds"], 0.25)

        reopened = self.run_cli(input="2\n1\nback\n3\n1\n1\nsettings\ne4\nquit\n5\n4\n")
        self.assertEqual(reopened.returncode, 0, reopened.stderr)
        self.assertIn("Thinking time: 0.25 s", reopened.stdout)
        self.assertIn("Thinking time is 0.25 seconds.", reopened.stdout)
        self.assertRegex(reopened.stdout, r"Stockfish[^\n]* plays ")

    def test_board_options_can_be_changed_without_starting_the_engine(self):
        engine, log = self.make_engine()
        game = self.run_cli("--engine", str(engine), input="2\n2\n1\nback\nb\nexit\n")

        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertNotIn("Game ended.", game.stdout)
        self.assertIn("Options / Board & themes", game.stdout)
        self.assertIn("PvP rotation: Off", game.stdout)
        self.assertNotIn("Elo:", game.stdout)
        self.assertFalse(log.exists())
        self.assertFalse(json.loads(self.config.read_text())["rotate_pvp"])

    def test_piece_symbols_from_options_are_used_in_both_game_modes(self):
        game = self.run_cli(
            "--piece", "k=王",
            input=(
                "2\n2\n3\n1\n1\n♔\n5\nknight\n♘\n7\n"
                "2\n1\ndefault\n5\n♞\n7\n3\n5\n3\n"
                "1\n2\nquit\n1\nquit\n5\n4\n"
            ),
        )

        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertIn("Black king [王]", game.stdout)
        self.assertIn("Enter one visible character.", game.stdout)
        self.assertEqual(game.stdout.count("8    r ♞ b q k b ♞ r\n"), 2)
        self.assertEqual(game.stdout.count("1    R ♘ B Q ♔ B ♘ R\n"), 2)

    def test_board_color_options_validate_keep_and_reset_hex_codes(self):
        game = self.run_cli(
            input="2\n2\n4\n1\n#GGGGGG\n#fFf\n2\na1b2c3\n1\n\n2\ndefault\n3\n5\n3\n4\n",
            timeout=5,
        )

        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertIn("Enter a hex color with 3 or 6 digits", game.stdout)
        self.assertIn("Light squares [#FFFFFF]", game.stdout)
        self.assertIn("Dark squares [#A1B2C3]", game.stdout)
        after_reset = game.stdout.split("Dark squares [#A1B2C3]", 1)[1]
        self.assertIn("Dark   #4E4E4E\n  3. Back", after_reset)

    def test_creates_defaults_then_reloads_saved_options(self):
        first = self.run_cli(input="4\n")
        self.assertEqual(first.returncode, 0, first.stderr)
        defaults = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertIsNone(defaults["elo"])
        self.assertIsNone(defaults["engine"])
        self.assertEqual(defaults["thinking_seconds"], 1)
        self.assertEqual(defaults["revert_points"], 3)
        self.assertIs(defaults["rotate_pvp"], True)
        self.assertEqual(defaults["active_theme"], "Default")
        self.assertEqual(defaults["themes"], {})

        edited = self.run_cli(
            "--piece", "K=♔",
            input="2\n1\n2\n1500\nback\n2\n1\n3\n1\n5\n♘\n7\n3\n4\n1\n#F0D9B5\n3\n5\n3\n4\n",
        )
        self.assertEqual(edited.returncode, 0, edited.stderr)
        saved = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(saved["elo"], 1500)
        self.assertIs(saved["rotate_pvp"], False)
        self.assertEqual(saved["active_theme"], "Custom")
        custom = saved["themes"]["Custom"]
        self.assertEqual(custom["piece_symbols"]["N"], "♘")
        self.assertEqual(custom["piece_symbols"]["K"], "K")
        self.assertEqual(custom["board_colors"]["light"], "#F0D9B5")

        reopened = self.run_cli(input="2\n1\nback\n2\n4\n3\n5\n3\n1\n2\ne4\nquit\n5\n4\n")
        self.assertEqual(reopened.returncode, 0, reopened.stderr)
        self.assertIn("Elo: 1500", reopened.stdout)
        self.assertIn("PvP rotation: Off", reopened.stdout)
        self.assertIn("Light  #F0D9B5", reopened.stdout)
        self.assertIn("1    R ♘ B Q K B ♘ R", reopened.stdout)
        self.assertNotIn("     h g f e d c b a\n", reopened.stdout)

    def test_reads_partial_json_with_one_run_flag_overrides(self):
        source = '{"difficulty": "easy", "thinking_seconds": 2, "piece_symbols": {"K": "♔"}}\n'
        self.config.write_text(source, encoding="utf-8")
        game = self.run_cli(
            "--quick-play", "--elo", "1500", "--thinking-seconds", "0.5",
            "--piece", "N=♘", input="settings\nquit\n",
        )

        self.assertEqual(game.returncode, 0, game.stderr)
        self.assertIn("Strength is 1500 Elo.", game.stdout)
        self.assertIn("Thinking time is 0.5 seconds.", game.stdout)
        self.assertIn("1    R ♘ B Q ♔ B ♘ R", game.stdout)
        self.assertEqual(self.config.read_text(encoding="utf-8"), source)

    def test_reports_invalid_configuration_and_preserves_the_file(self):
        for invalid in (
            '{"elo":',
            '{"rotate_pvp": "true"}',
            '{"thinking_seconds": true}',
            '{"thinking_seconds": "2"}',
            '{"thinking_seconds": 1e309}',
            '{"revert_points": -2}',
            '{"revert_points": true}',
            '{"board_colors": {"light": "#GGG"}}',
            '{"themes": {"Default": {}}}',
            '{"active_theme": "Missing"}',
            '{"themes": {"Forest": {"board_colors": {"light": "#GGG"}}}}',
        ):
            with self.subTest(invalid=invalid):
                self.config.write_text(invalid, encoding="utf-8")
                game = self.run_cli(input="4\n")

                self.assertEqual(game.returncode, 1)
                self.assertIn("Configuration error", game.stderr)
                self.assertIn(str(self.config), game.stderr)
                self.assertEqual(self.config.read_text(encoding="utf-8"), invalid)
