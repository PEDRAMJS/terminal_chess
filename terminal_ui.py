"""Menus, live board display, and colors for the chess CLI."""

import codecs
import os
import sys
import time
from select import select
from unicodedata import category, east_asian_width

try:
    import curses
except ImportError:
    curses = None

try:
    import termios
    import tty
except ImportError:
    termios = None


def interactive_terminal():
    return sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM") not in (None, "dumb", "")


def colors_enabled():
    return interactive_terminal() and "NO_COLOR" not in os.environ


def paint(text, style):
    return f"\x1b[{style}m{text}\x1b[0m" if colors_enabled() else text


def square_style(hex_color):
    rgb = bytes.fromhex(hex_color[1:])
    srgb = (channel / 255 for channel in rgb)
    linear = (
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in srgb
    )
    luminance = sum(channel * weight for channel, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    # Black and white have equal contrast at a relative luminance of about 0.179.
    ink = 0 if luminance > 0.179 else 255
    background = ";".join(map(str, rgb))
    return f"48;2;{background};38;2;{ink};{ink};{ink}"


def terminal_cell_width(character):
    if category(character) in {"Mn", "Me", "Cf"}:
        return 0
    return 2 if east_asian_width(character) in {"W", "F"} else 1


def fit_terminal_text(text, width):
    if width <= 0:
        return ""
    used = 0
    cut = None
    for index, character in enumerate(text):
        cells = terminal_cell_width(character)
        if not cells:
            continue
        used += cells
        if used >= width and cut is None:
            cut = index
        if used > width:
            return text[:cut] + "…"
    return text


def input_escape(fd):
    sequence = b""
    for _ in range(16):
        if not select([fd], [], [], 0.05)[0]:
            break
        byte = os.read(fd, 1)
        if not byte:
            break
        sequence += byte
        if sequence[:1] not in {b"[", b"O"} or (len(sequence) > 1 and byte[0] >= 0x40):
            break
    return sequence


class BoardView:
    def __init__(self):
        self.live = termios is not None and interactive_terminal()
        self.draw_board = None
        self.details = ()
        self.notice = None
        self.expires = None

    def position(self, draw_board, *details):
        self.draw_board = draw_board
        self.details = tuple(detail for detail in details if detail)
        self.notice = self.expires = None
        if not self.live:
            *ranks, files = draw_board(None)
            print("\n" + "\n".join(ranks) + f"\n\n{files}\n")
            for detail in self.details:
                print(detail)

    def say(self, text, *, color="", error=False):
        color = "1;33" if error else color
        if self.live:
            self.notice = text, color
            self.expires = time.monotonic() + 3 if error else None
        else:
            print(paint(text, color) if color else text)

    def explain(self, *lines):
        if self.live:
            sys.stdout.write("\x1b[H\x1b[J")
        print("\n".join(lines))
        if self.live:
            input("Press Enter to return. ")

    def refresh(self, size=None):
        if not self.live:
            return
        columns, height = size or os.get_terminal_size()
        if not columns or not height:
            columns, height = 80, 24
        width = max(1, columns - 1)
        if height >= 11 and width >= 18:
            rows = list(self.draw_board(width))
            prompt_row = min(height, 14)
            room = prompt_row - len(rows) - 1
            detail_rows = room - bool(self.notice)
            for detail in self.details[:detail_rows]:
                rows.append(fit_terminal_text(detail, width))
            if self.notice:
                rows.extend([""] * max(0, detail_rows - len(self.details)))
                text, color = self.notice
                text = fit_terminal_text(text, width)
                rows.append(paint(text, color) if color else text)
        else:
            prompt_row = height
            text = self.notice[0] if self.notice else "Resize to see the board"
            rows = [fit_terminal_text(text, width)] if height > 1 else []
        sys.stdout.write("\x1b[H\x1b[J" + "\r\n".join(rows) + f"\x1b[{prompt_row};1H")
        sys.stdout.flush()
        return prompt_row, width

    def read(self, prompt):
        if not self.live:
            return input(paint(prompt, "1;36"))

        fd = sys.stdin.fileno()
        saved = termios.tcgetattr(fd)
        decoder = codecs.getincrementaldecoder(sys.stdin.encoding or "utf-8")(errors="replace")
        tty.setcbreak(fd, termios.TCSANOW)
        try:
            return self.read_live(fd, decoder, prompt)
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, saved)

    def read_live(self, fd, decoder, prompt):
        entry = ""
        cursor = 0
        size = None
        redraw_input = True
        while True:
            current_size = os.get_terminal_size()
            expired = self.expires is not None and time.monotonic() >= self.expires
            if expired:
                self.notice = self.expires = None
            if expired or current_size != size:
                size = current_size
                row, width = self.refresh(size)
                redraw_input = True
            if redraw_input:
                label = fit_terminal_text(prompt, width - 4)
                label_width = sum(map(terminal_cell_width, label))
                available = width - label_width
                start = cursor
                offset = 0
                while start:
                    cells = terminal_cell_width(entry[start - 1])
                    if offset + cells >= available:
                        break
                    start -= 1
                    offset += cells
                visible = fit_terminal_text(entry[start:], available)
                column = label_width + offset + 1
                sys.stdout.write(f"\x1b[{row};1H\x1b[2K{paint(label, '1;36')}{visible}\x1b[{column}G")
                sys.stdout.flush()
                redraw_input = False
            if not select([fd], [], [], 0.1)[0]:
                continue
            byte = os.read(fd, 1)
            if not byte:
                raise EOFError
            char = decoder.decode(byte)
            if not char:
                continue
            if char in {"\r", "\n"}:
                return entry
            if char == "\x1b":
                key = input_escape(fd)
                if key in {b"[D", b"OD"}:
                    cursor = max(0, cursor - 1)
                elif key in {b"[C", b"OC"}:
                    cursor = min(len(entry), cursor + 1)
                elif key in {b"[H", b"OH", b"[1~"}:
                    cursor = 0
                elif key in {b"[F", b"OF", b"[4~"}:
                    cursor = len(entry)
                elif key == b"[3~":
                    entry = entry[:cursor] + entry[cursor + 1:]
            elif char in {"\x7f", "\b"} and cursor:
                entry = entry[:cursor - 1] + entry[cursor:]
                cursor -= 1
            elif char == "\x15":
                entry, cursor = entry[cursor:], 0
            elif char == "\x04":
                if not entry:
                    raise EOFError
                entry = entry[:cursor] + entry[cursor + 1:]
            elif char.isprintable():
                entry = entry[:cursor] + char + entry[cursor:]
                cursor += len(char)
            redraw_input = True


def choose_with_keys(screen, title, entries, selected, back, toggle):
    curses.set_escdelay(100)
    accent = curses.A_BOLD
    if colors_enabled() and curses.has_colors():
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        accent |= curses.color_pair(1)

    first = 0
    while True:
        height, width = screen.getmaxyx()
        if height < 6 or width < 26:
            raise curses.error("Terminal is too small for the arrow-key menu.")
        visible = min(len(entries), height - 5)
        first = max(min(first, selected, len(entries) - visible), selected - visible + 1)
        end = first + visible

        def draw(row, label, style):
            screen.addstr(row, 2, fit_terminal_text(label, width - 3), style)

        screen.erase()
        draw(0, title, accent)
        if visible < len(entries):
            draw(1, f"{first + 1}–{end} of {len(entries)}", curses.A_DIM)
        for index in range(first, end):
            focused = index == selected
            marker = "›" if focused else " "
            style = accent | curses.A_REVERSE if focused else curses.A_NORMAL
            draw(2 + index - first, f"{marker} {index + 1}. {entries[index]} ", style)
        draw(3 + visible, "↑↓ Move · Enter select", curses.A_DIM)
        shortcut = "←→ Toggle" if selected == toggle else f"1–{min(9, len(entries))} Jump"
        if back is not None:
            shortcut = f"Esc {entries[back].lower()} · {shortcut}"
        draw(4 + visible, shortcut, curses.A_DIM)
        screen.refresh()

        key = screen.getch()
        if key == curses.KEY_UP:
            selected = (selected - 1) % len(entries)
        elif key == curses.KEY_DOWN:
            selected = (selected + 1) % len(entries)
        elif key in (curses.KEY_ENTER, 10, 13):
            return selected
        elif key in (curses.KEY_LEFT, curses.KEY_RIGHT) and selected == toggle:
            return selected
        elif ord("1") <= key < ord("1") + min(9, len(entries)):
            return key - ord("1")
        elif key == 27 and back is not None:
            return back


def choose(title, entries, *, selected=0, toggle=None):
    last = entries[-1].lower()
    back = len(entries) - 1 if last in {"back", "exit"} else None
    if curses is not None and interactive_terminal():
        try:
            return curses.wrapper(choose_with_keys, title, entries, selected, back, toggle)
        except curses.error:
            pass

    print(paint(f"\n{title}", "1;36"))
    for number, entry in enumerate(entries, start=1):
        print(f"  {number}. {entry}")
    while True:
        selection = input(f"Select [1-{len(entries)}]> ").strip().lower()
        if back is not None and selection in {last, "b" if last == "back" else "q"}:
            return back
        if selection.isascii() and selection.isdecimal() and len(selection) <= len(str(len(entries))):
            index = int(selection) - 1
            if 0 <= index < len(entries):
                return index
        print("Choose one of the listed numbers.")


def choose_paged(title, labels):
    offset = 0
    page_size = 6
    while True:
        page = list(labels[offset:offset + page_size])
        actions = [offset + index for index in range(len(page))]
        if offset:
            page.append("Previous page")
            actions.append("previous")
        if offset + page_size < len(labels):
            page.append("Next page")
            actions.append("next")
        selection = choose(title, (*page, "Back"))
        if selection == len(page):
            return None
        action = actions[selection]
        if action == "previous":
            offset -= page_size
        elif action == "next":
            offset += page_size
        else:
            return action
