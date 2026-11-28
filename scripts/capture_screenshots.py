"""Capture desktop screenshots used by the lab report and README.

Run from the project root::

    python scripts/capture_screenshots.py

The script drives the real Tkinter application, logs in as the demo accounts,
navigates to the main screens and saves PNG files under ``docs/images``.
It requires Pillow (only for screenshots, not for the application itself).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import Image, ImageGrab

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# pylint: disable=wrong-import-position
from campus_trade.config import AppConfig  # noqa: E402
from campus_trade.services.context import AppContext  # noqa: E402
from campus_trade.ui.app import MarketApp  # noqa: E402

OUTPUT_DIR = PROJECT_ROOT / "docs" / "images"


def capture(app: MarketApp, filename: str) -> Path:
    """Grab the current application window.

    Tk works in logical pixels while the screen grab returns physical pixels on
    high-DPI displays, so the window rectangle is scaled before cropping and
    the result is normalised to 1280x820 for the report.

    Args:
        app: Running application window.
        filename: Output file name.

    Returns:
        The path of the saved PNG.
    """
    app.update_idletasks()
    app.update()
    app.lift()
    app.focus_force()
    time.sleep(0.8)
    app.update()
    screen = ImageGrab.grab(all_screens=True)
    scale = screen.width / app.winfo_screenwidth()
    x = round(app.winfo_rootx() * scale)
    y = round(app.winfo_rooty() * scale)
    width = round(app.winfo_width() * scale)
    height = round(app.winfo_height() * scale)
    image = screen.crop((x, y, x + width, y + height))
    image = image.resize((1280, 780), Image.Resampling.LANCZOS)
    path = OUTPUT_DIR / filename
    image.save(path)
    print(f"saved {path} ({image.width}x{image.height})")
    return path


def main() -> int:  # pylint: disable=too-many-statements
    """Drive the demo and capture every screenshot."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    data_dir = PROJECT_ROOT / "data"
    config = AppConfig(
        data_dir=data_dir,
        db_path=data_dir / "campus_trade.db",
        use_demo_seed=True,
        dev_mode=True,
    )
    context = AppContext.build(config)
    app = MarketApp(context)
    app.geometry("1280x780+20+10")
    app.update()
    app.deiconify()
    app.attributes("-topmost", True)
    app.lift()
    app.focus_force()
    app.update()
    capture(app, "01-login.png")

    with context.db.reader() as connection:
        buyer = context.users_repo.get_by_phone(connection, "13800000002")
        seller = context.users_repo.get_by_phone(connection, "13800000001")
        admin = context.users_repo.get_by_phone(connection, "18800000000")
        product_row = connection.execute(
            "SELECT product_id FROM products WHERE title LIKE '%罗技%' LIMIT 1"
        ).fetchone()

    assert buyer and seller and admin and product_row
    app.on_logged_in(buyer)
    app.update()
    capture(app, "02-home.png")

    app.open_product(product_row["product_id"], back="home")
    app.update()
    capture(app, "03-product-detail.png")

    view = app.navigate("messages")
    app.update()
    conversations = getattr(view, "_conversations", [])
    if conversations:
        view.notebook.select(view.chat_tab)
        view.conversation_tree.selection_set(conversations[0].conversation_id)
        view._open_conversation(conversations[0].conversation_id)  # pylint: disable=protected-access
        app.update()
    capture(app, "04-chat.png")

    app.show_login()
    app.on_logged_in(seller)
    app.update()
    app.navigate("seller", seller_tab="products")
    app.update()
    capture(app, "05-seller-center.png")

    app.navigate("seller", seller_tab="reservations")
    app.update()
    capture(app, "06-seller-reservations.png")

    app.show_login()
    app.on_logged_in(admin)
    app.update()
    app.navigate("admin", admin_tab="dashboard")
    app.update()
    capture(app, "07-admin-dashboard.png")

    app.navigate("admin", admin_tab="reviews")
    app.update()
    capture(app, "08-admin-reviews.png")

    app.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
