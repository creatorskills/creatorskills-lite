"""Name what is missing on this machine and the next step, before anything is sent or paid for."""
from importlib.util import find_spec
import shutil
import sys

PACKAGES = {'numpy': 'numpy', 'PIL': 'pillow', 'cv2': 'opencv-python-headless', 'jsonschema': 'jsonschema'}
LABELS = {'numpy': 'NumPy', 'PIL': 'Pillow', 'cv2': 'OpenCV', 'jsonschema': 'jsonschema'}
TOOLS = ('ffmpeg', 'ffprobe')


def install(modules):
    return (f'"{sys.executable}" -m pip install '+' '.join(PACKAGES[m] for m in modules)+
            '\nIf pip refuses because this Python is managed by the system, make a private one: '
            f'"{sys.executable}" -m venv ~/.creatorskills/venv, then use its python for the install '
            'and for every command of this skill.')


def report(packages=True, tools=True):
    """Text that names each missing part and how to get it, or None when everything is here."""
    lines = []
    if sys.version_info < (3, 11):
        lines.append(f'Python 3.11 or newer is needed. This is {sys.version.split()[0]} at {sys.executable}.')
    gone = [m for m in PACKAGES if packages and find_spec(m) is None]
    if gone:
        lines.append('Missing Python packages: '+', '.join(LABELS[m] for m in gone)+'. Install them with:\n'+install(gone))
    gone = [t for t in TOOLS if tools and shutil.which(t) is None]
    if gone:
        lines.append('Missing programs: '+', '.join(gone)+'. Both come with FFmpeg: `brew install ffmpeg` on macOS, '
                     '`sudo apt install ffmpeg` on Debian or Ubuntu, `winget install Gyan.FFmpeg` on Windows. '
                     'Then open a new terminal.')
    return '\n'.join(lines+['Nothing was sent. Run the same command again afterwards.']) if lines else None


def explain(exc):
    """The same help for a package that turns out to be missing in the middle of a command."""
    module = (exc.name or '').split('.')[0]
    if module in PACKAGES:
        return f'Missing Python package: {LABELS[module]}. Install it with:\n{install([module])}\nThen run the same command again.'
    if module:
        return (f'Missing Python package: {module}. The local GPU engines need it. '
                'The packages are listed at the top of references/engines.md.')
    return str(exc)


if __name__ == '__main__':
    problem = report()
    sys.exit(problem) if problem else print('Everything this skill needs is installed.')
