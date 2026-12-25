"""Bygg Unraid- och hemskärmsikonen från projektets SVG med Chromium."""
from base64 import b64decode
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    static = Path(__file__).resolve().parents[1] / "static"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        data = page.evaluate("""async svg => {
            const icon = new Image();
            icon.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
            await icon.decode();
            const canvas = document.createElement('canvas');
            canvas.width = canvas.height = 256;
            canvas.getContext("2d").drawImage(icon, 0, 0, 256, 256);
            return canvas.toDataURL("image/png").split(",")[1];
        }""", (static / "icon.svg").read_text(encoding="utf-8"))
        (static / "kronsynq.png").write_bytes(b64decode(data))
        browser.close()


if __name__ == "__main__":
    main()
