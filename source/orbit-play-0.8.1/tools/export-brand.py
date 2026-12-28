"""Copy the brand masters, drawn by source/brand/make.py, into the app."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / 'assets/brand'
    app = ROOT / 'app/assets/brand'
    app.mkdir(parents=True, exist_ok=True)
    for name in ('orbit-mark.png', 'orbit-play-wordmark.png', 'bitpress-background.png'):
        shutil.copy2(source / name, app / name)
    shutil.copy2(source / 'orbit-play-icon.png', app / 'icon.png')
    print('Exported shared brand assets and Mac icon.')


if __name__ == '__main__':
    main()
