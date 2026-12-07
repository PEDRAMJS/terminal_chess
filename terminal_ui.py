"""Terminal menus and colors for the chess CLI."""

import os
import shutil
import sys

try:
    import curses
except ImportError:
    curses = None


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


def choose_with_keys(screen, title, entries):
    selected = 0
    screen.clearok(True)
    accent = curses.A_BOLD
    if colors_enabled() and curses.has_colors():
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        accent |= curses.color_pair(1)

    heading = "CHESS" if title == "Chess" else f"CHESS  /  {title.upper()}"
    while True:
        height, width = screen.getmaxyx()
        if height < 7 + len(entries) or width < 40:
            raise curses.error("Terminal is too small for the arrow-key menu.")
        screen.erase()
        screen.addstr(1, 2, heading, accent)
        screen.addstr(2, 2, "─" * 32, curses.A_DIM)
        for index, entry in enumerate(entries):
            focused = index == selected
            marker = "›" if focused else " "
            style = accent | curses.A_REVERSE if focused else curses.A_NORMAL
            screen.addnstr(4 + index, 2, f"{marker}  {index + 1}  {entry}  ", width - 3, style)
        controls = f"↑↓ Move   Enter Select   1–{len(entries)} Jump"
        screen.addnstr(5 + len(entries), 2, controls, width - 3, curses.A_DIM)
        screen.refresh()

        key = screen.getch()
        if key == curses.KEY_UP:
            selected = (selected - 1) % len(entries)
        elif key == curses.KEY_DOWN:
            selected = (selected + 1) % len(entries)
        elif key in (curses.KEY_ENTER, 10, 13):
            return selected
        elif ord("1") <= key < ord("1") + len(entries):
            return key - ord("1")
        elif key == 27:
            return len(entries) - 1


def choose(title, entries):
    if curses is not None and interactive_terminal():
        size = shutil.get_terminal_size()
        if size.columns >= 40 and size.lines >= 7 + len(entries):
            try:
                return curses.wrapper(choose_with_keys, title, entries)
            except curses.error:
                pass

    print(paint(f"\n{title}", "1;36"))
    for number, entry in enumerate(entries, start=1):
        print(f"  {number}. {entry}")
    while True:
        selection = input(f"Select [1-{len(entries)}]> ").strip()
        if selection.isascii() and selection.isdecimal() and len(selection) == 1:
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
