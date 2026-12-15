"""The system tray: a minimised TwoFace window is hidden in the tray, and comes back from it."""

from twoface.tray import Tray


class FakeWin:
    """Pretend Windows: hwnd -> state."""

    def __init__(self, **windows):
        self.w = {int(k[1:]): dict(v) for k, v in windows.items()}  # "h1" -> 1
        self.closed = []

    def twoface_windows(self):
        return [h for h, s in self.w.items() if s["visible"] and s["title"] == "TwoFace"]

    def exists(self, h):
        return h in self.w

    def minimised(self, h):
        return self.w[h]["min"]

    def hide(self, h):
        self.w[h]["visible"] = False

    def show(self, h):
        self.w[h].update(visible=True, min=False)

    def close(self, h):
        self.closed.append(h)


def make(**windows):
    calls = {"open": 0, "quit": 0}
    win = FakeWin(**windows)
    tray = Tray(lambda: calls.__setitem__("open", calls["open"] + 1),
                lambda: calls.__setitem__("quit", calls["quit"] + 1), win32=win)
    return tray, win, calls


def test_minimised_window_goes_to_tray():
    tray, win, _ = make(h1={"visible": True, "min": True, "title": "TwoFace"})
    tray.check()
    assert win.w[1]["visible"] is False and tray.hidden == {1}


def test_open_window_and_other_windows_are_left_alone():
    tray, win, _ = make(h1={"visible": True, "min": False, "title": "TwoFace"},
                        h2={"visible": True, "min": True, "title": "TwoFace - Microsoft Edge"})
    tray.check()
    assert win.w[1]["visible"] and win.w[2]["visible"] and not tray.hidden


def test_show_brings_it_back():
    tray, win, calls = make(h1={"visible": True, "min": True, "title": "TwoFace"})
    tray.check()
    tray.show()
    assert win.w[1] == {"visible": True, "min": False, "title": "TwoFace"}
    assert not tray.hidden and calls["open"] == 0


def test_show_opens_a_window_when_none_is_left():
    tray, _, calls = make()
    tray.show()
    assert calls["open"] == 1


def test_closed_window_is_forgotten():
    tray, win, _ = make(h1={"visible": True, "min": True, "title": "TwoFace"})
    tray.check()
    del win.w[1]
    tray.check()
    assert not tray.hidden


def test_quit_closes_windows_and_stops_twoface():
    tray, win, calls = make(h1={"visible": True, "min": True, "title": "TwoFace"},
                            h2={"visible": True, "min": False, "title": "TwoFace"})
    tray.check()
    tray.quit()
    assert sorted(win.closed) == [1, 2] and calls["quit"] == 1


def test_stop_never_leaves_a_window_hidden():
    tray, win, _ = make(h1={"visible": True, "min": True, "title": "TwoFace"})
    tray.check()
    tray.stop()
    assert win.w[1]["visible"] and not tray.hidden


def test_no_tray_off_windows():
    tray, _, _ = make()
    import sys
    if sys.platform != "win32":
        assert tray.start() is False
