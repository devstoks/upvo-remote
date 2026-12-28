"""Copy the brand masters, drawn by source/brand/make.py, into the app."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / 'assets/brand'
    web = ROOT / 'app/web/brand'
    web.mkdir(parents=True, exist_ok=True)
    for name in ('orbit-mark.png', 'orbit-play-wordmark.png', 'bitpress-background.png'):
        shutil.copy2(source / name, web / name)
    fonts = ROOT / 'app/web/fonts'
    fonts.mkdir(parents=True, exist_ok=True)
    for name in ('Outfit.ttf', 'OFL.txt'):
        shutil.copy2(ROOT / 'assets/fonts' / name, fonts / name)
    shutil.copy2(source / 'orbit-play-icon.png', web / 'icon.png')
    print('Exported shared brand assets and Mac icon.')


if __name__ == '__main__':
    main()
