"""Every row of every settings tab can be seen in a window of the smallest size: a tab taller
than the window scrolls (20261201.4: the Display tab with the codec list needed about 790
pixels and its bottom half was cut off on a 13-inch Mac)."""
import tkinter as tk


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def test_every_row_reachable(make_ui):
    ui = make_ui()
    root = ui.winfo_toplevel()
    root.geometry("760x640")  # main()'s smallest size
    root.update()
    for tab in ui.tabs.tabs():
        page = root.nametowidget(tab)
        ui.tabs.select(tab)
        root.update()
        for canvas in (w for w in descendants(page) if isinstance(w, tk.Canvas)):
            canvas.yview_moveto(1.0)
        root.update()
        rows = [w for w in descendants(page) if w.winfo_manager() == "grid" and w.winfo_ismapped()
                and not isinstance(w, tk.Canvas) and w.winfo_class() != "TScrollbar"]
        last = max(rows, key=lambda w: w.winfo_rooty() + w.winfo_height())
        bottom = page.winfo_rooty() + page.winfo_height()
        title = ui.tabs.tab(tab, "text")
        assert last.winfo_rooty() + last.winfo_height() <= bottom, (
            f"{title}: its last row ends at {last.winfo_rooty() + last.winfo_height()}, "
            f"the page at {bottom}")


def test_the_window_fits_the_screen(make_ui):
    """At its own size the window fits the screen it opens on, so the Running list's first row
    can be clicked (the client demo of next90: 20261201.4's window asked for 1131 pixels on a
    900-pixel runner screen, the list lay behind the taskbar, Disconnect ended nothing)."""
    from rdp_kit_client import app
    ui = make_ui()
    root = ui.winfo_toplevel()
    root.update()
    room = root.winfo_screenheight() - app.SCREEN_MARGIN
    assert root.winfo_reqheight() <= room or getattr(ui, "_page_cap", 0) == app.PAGE_MIN, (
        f"the window asks for {root.winfo_reqheight()} pixels, the screen leaves {room}")
    row = ui.running_list.winfo_rooty() + 20
    assert row <= root.winfo_screenheight() - 48, f"the Running list starts at {row}"
