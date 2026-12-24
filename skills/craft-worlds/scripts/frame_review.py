"""Stream all decoded frames into numbered, bounded-size review pages."""
import hashlib
import json
from pathlib import Path


MOTION_FLOOR = 3.0


def motion_flags(diffs):
    """Find held frames and single-frame jumps. Generators often pad a target end image as a still tail."""
    flags, run = [], 0
    for i, d in enumerate(diffs + [99.0]):
        if d < 0.5:
            run += 1
            continue
        if run >= 6:
            flags.append(dict(kind='freeze', first=i-run, last=i,
                              note=f'Frames {i-run} to {i} are held. Trim them or retake.'))
        run = 0
    ordered = sorted(diffs)
    median = ordered[len(ordered)//2] if ordered else 0
    for i, d in enumerate(diffs):
        # A cut is one frame that stands above both its neighbours. Fast action stays high for many frames.
        beside = max(diffs[i-1] if i else 0, diffs[i+1] if i+1 < len(diffs) else 0)
        if d > max(35.0, 2.5*median) or (d > 35.0 and d > 1.6*beside):
            flags.append(dict(kind='jump', frame=i+1, value=round(d, 1),
                              note=f'Frame {i+1} differs sharply from frame {i}. Check for a cut.'))
    return flags


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect(clip, seconds, require, detector=None):
    import cv2 as cv
    import numpy as np
    cap = cv.VideoCapture(str(clip))
    fps = cap.get(cv.CAP_PROP_FPS)
    pages, times, diffs = [], [], []
    previous = [None]
    tile_count = 16

    def frames():
        page = None
        def flush():
            number = len(pages) + 1
            target = clip.with_name(f'{clip.stem}-frames-{number:04d}.jpg')
            require(cv.imwrite(str(target), page, [cv.IMWRITE_JPEG_QUALITY, 93]),
                    'Cannot save frame review page.')
            pages.append(dict(file=target.name, first=(number-1)*tile_count,
                              last=len(times)-1, sha256=digest(target)))

        while True:
            ok, image = cap.read()
            if not ok:
                break
            n = len(times)
            h, w = image.shape[:2]
            if n % tile_count == 0:
                cw, ch = (320, 180) if w >= h else (180, 320)
                page = np.zeros(((ch+24)*4, cw*4, 3), np.uint8)
            scale = min(cw/w, ch/h)
            a, b = max(1, round(w*scale)), max(1, round(h*scale))
            x, y = n%4*cw, n%tile_count//4*(ch+24)
            left, top = x+(cw-a)//2, y+(ch-b)//2
            page[top:top+b, left:left+a] = cv.resize(image, (a,b), interpolation=cv.INTER_AREA)
            times.append(round(n/fps, 4))
            # Motion: mean absolute luma change between consecutive frames at 320 px width (0-255).
            grey = cv.cvtColor(cv.resize(image, (320, max(2, round(320*h/w))), interpolation=cv.INTER_AREA),
                               cv.COLOR_BGR2GRAY).astype(np.int16)
            if previous[0] is not None and previous[0].shape == grey.shape:
                diffs.append(float(np.abs(grey - previous[0]).mean()))
            previous[0] = grey
            cv.putText(page, f'#{n}  {n/fps:.3f}s', (x+4,y+ch+17),
                       cv.FONT_HERSHEY_SIMPLEX, .42, (255,255,255), 1, cv.LINE_AA)
            if len(times) % tile_count == 0:
                flush()
            yield n, image
        if len(times) % tile_count:
            flush()

    try:
        require(cap.isOpened() and 5 <= fps <= 240, 'Invalid video or frame rate.')
        expected = round(cap.get(cv.CAP_PROP_FRAME_COUNT))
        if detector:
            flags = detector(frames(), fps)
        else:
            for _ in frames():
                pass
            flags = []
    finally:
        cap.release()
    require(times and len(times)/fps+.001 >= seconds, 'Short or unreadable clip.')
    require(expected <= 0 or expected == len(times), 'Incomplete decode. Check the source video.')
    motion = round(sum(diffs)/len(diffs), 2) if diffs else 0.0
    flags = list(flags) + motion_flags(diffs)
    if motion < MOTION_FLOOR:
        flags = list(flags) + [dict(kind='low_motion', value=motion,
                                    note=f'Mean frame change {motion} is below {MOTION_FLOOR}. Check for a static subject.')]
    return dict(frame_count=len(times), fps=fps, sample_times=times, motion=motion,
                review_pages=pages, flags=flags, review_mode='every_frame')


def verify(folder, record, require):
    pages = record.get('review_pages', [])
    count = record.get('frame_count', 0)
    require(count > 0 and record.get('review_mode') == 'every_frame' and
            len(record.get('sample_times', [])) == count, 'Regenerate the full frame review.')
    cursor = 0
    for page in pages:
        name = page['file']
        require(Path(name).name == name and page['first'] == cursor and
                cursor <= page['last'] < count and (folder/name).is_file() and
                digest(folder/name) == page['sha256'], 'Missing or changed review page.')
        cursor = page['last']+1
    require(cursor == count, 'Incomplete frame coverage.')


def export_review(clip, seconds, require):
    data = inspect(clip, seconds, require)
    data['review_status'] = 'pending'
    clip.with_suffix('.frames.json').write_text(json.dumps(data, indent=2)+'\n', encoding='utf-8')
