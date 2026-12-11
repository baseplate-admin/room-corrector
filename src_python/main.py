from threading import Thread
import sys

import webview

from .api import Api
from .settings import entry
from .tray import create_tray


def run():
    api = Api()
    window = webview.create_window(
        "Room Corrector - Speaker distances",
        entry(),
        js_api=api,
        width=1180,
        height=760,
        min_size=(820, 540),
        background_color="#0b0b0f",
    )
    quitting = False

    def close():
        if quitting:
            return True
        api.stop()
        window.hide()
        return False

    def quit_app(icon, _item):
        nonlocal quitting
        quitting = True
        api._shutdown()
        icon.stop()
        window.destroy()

    def show_app(*_):
        window.show()
        window.restore()

    tray = create_tray(show_app, quit_app)
    window.events.closing += close
    Thread(target=tray.run, name="tray", daemon=True).start()
    try:
        webview.start(gui="edgechromium", debug="--dev" in sys.argv, http_server=True)
    finally:
        tray.stop()
        api._shutdown()
