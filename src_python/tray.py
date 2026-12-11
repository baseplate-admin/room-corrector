import pystray
from PIL import Image, ImageDraw


def create_tray(show, quit_app):
    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 4, 60, 60), radius=14, fill="#111118")
    for position, height in enumerate((10, 22, 34, 18, 40, 26, 14)):
        x = 12 + position * 6
        draw.rounded_rectangle(
            (x, 32 - height // 2, x + 4, 32 + height // 2), radius=2, fill="#78c8ff"
        )
    menu = pystray.Menu(
        pystray.MenuItem("Show Room Corrector", show, default=True),
        pystray.MenuItem("Quit", quit_app),
    )
    return pystray.Icon("room_corrector", image, "Room Corrector", menu)
