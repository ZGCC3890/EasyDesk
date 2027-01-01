"""Native shell entry points for the desktop application's local window."""
import os
from pathlib import Path
import sys
from devices import WIN
from keyboard_layout import ASSETS


def run(host, launch):
    def quit_app():
        host.local({"op": "quit"})

    def watch():
        if host.pending and not host.elevated and not watch.opened:
            launch()
        watch.opened = host.pending

    watch.opened = False
    if WIN:
        import pystray
        from PIL import Image

        asset = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "EasyDesk.ico"
        name = "EasyDesk · 管理员" if host.elevated else "EasyDesk"
        icon = pystray.Icon("EasyDesk", Image.open(asset), name, pystray.Menu(
            pystray.MenuItem("打开 EasyDesk", launch, default=True),
            pystray.MenuItem(lambda _: host.status, None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出 EasyDesk", quit_app),
        ))

        def setup(item):
            item.visible = True
            while not host.stop.wait(0.7):
                watch()
                title = name + " · " + host.status
                if title != item.title:
                    item.title = title
                    item.update_menu()
            item.stop()

        icon.run(setup=setup)
        return

    if not os.environ.get("DISPLAY"):
        host.stop.wait()
        return
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    if not Gtk.init_check()[0]:
        host.stop.wait()
        return
    menu = Gtk.Menu()
    status = Gtk.MenuItem(label=host.status)
    status.set_sensitive(False)
    menu.append(status)
    for title, action in (("打开 EasyDesk", launch), ("退出 EasyDesk", quit_app)):
        item = Gtk.MenuItem(label=title)
        item.connect("activate", lambda _, cb=action: cb())
        menu.append(item)
    menu.show_all()
    logo = str(ASSETS / "logo.svg")
    try:
        gi.require_version("AyatanaAppIndicator3", "0.1")
        from gi.repository import AyatanaAppIndicator3 as Indicator
    except (ValueError, ImportError):
        tray = Gtk.StatusIcon.new_from_file(logo)
        tray.set_tooltip_text("EasyDesk")
        tray.connect("activate", lambda _: launch())
        tray.connect("popup-menu", lambda _, button, when: menu.popup(None, None, None, None, button, when))
        tray.set_visible(True)
    else:
        tray = Indicator.Indicator.new("easydesk", logo, Indicator.IndicatorCategory.APPLICATION_STATUS)
        tray.set_title("EasyDesk")
        tray.set_menu(menu)
        tray.set_status(Indicator.IndicatorStatus.ACTIVE)

    def poll():
        if host.stop.is_set():
            Gtk.main_quit()
            return False
        watch()
        if status.get_label() != host.status:
            status.set_label(host.status)
        return True

    GLib.timeout_add(700, poll)
    Gtk.main()
