"""Use the bundled module on installation or its single source in a checkout."""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
if not (here / 'video_cards').is_dir():
    if not (here.parent.parent.parent / 'tools/video_cards').is_dir():
        text = 'The folder scripts/video_cards is missing from this skill. Install the skill again, then repeat the command.'
        sys.exit(text) if __name__ == '__main__' else None
        raise ImportError(text)
    sys.path.insert(0, str(here.parent.parent.parent / 'tools'))

import needs
if __name__ == '__main__' and needs.report(tools=False):
    sys.exit(needs.report())

import video_cards

if __name__ == '__main__':
    from video_cards.cli import entry
    entry()
