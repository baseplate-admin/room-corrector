import sys

import webview

from .api import Api
from .settings import entry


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
    window.events.closing += api.stop
    try:
        webview.start(gui="edgechromium", debug="--dev" in sys.argv, http_server=True)
    finally:
        api._shutdown()
