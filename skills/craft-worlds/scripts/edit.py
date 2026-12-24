"""Cut accepted takes by measurement, not by hand.

Every decision below comes from one number: the mean luma change between two frames
at 320 px width on a 0-255 scale, the same measure the take review uses. The module
finds held frames, trims them, checks every seam, bridges a jump with a few
motion-interpolated frames, speeds up a lull across a seam, picks the loop point and
follows the subject for the portrait cut.
"""
from pathlib import Path
import json
import subprocess as sp

import numpy as np

FPS = 24
HOLD = 0.5          # two frames closer than this are the same picture
SEAM_RATIO = 1.5    # a seam may change this much more than the motion around it
SEAM_FLOOR = 4.0    # and never less than this, so quiet scenes are not over-treated
CUT = 45.0          # beyond this the two sides are different pictures; no bridge can hide it
WINDOW = 12         # frames either side of a seam that may be dropped to find a closer pair
BRIDGE = 4          # motion-interpolated frames laid across a jump
SLOW = 0.6          # a stretch under this share of the film's median motion drags
RAMP_MIN = 18       # shortest lull worth speeding up, in frames
RAMP_SPEED = 2.0
EASE = 4            # frames to ease into and out of a speed change
LOOP_WINDOW = 24    # frames at the end of the film that may be dropped for a closer loop
EVEN_MIN = 36       # a world must open slowly for at least this many frames before its pace is evened
EVEN_RATIO = 0.6    # and at under this share of the pace it settles into
EVEN_SPEED = 2.0    # the most the slow opening is sped up
PAN = 0.008         # fastest portrait pan, as a share of the frame width per frame
TRUST = 0.6         # share of frames the mark must be found in before the portrait cut follows it


def grey(image, width=320):
    import cv2 as cv
    h, w = image.shape[:2]
    small = cv.resize(image, (width, max(2, round(width*h/w))), interpolation=cv.INTER_AREA)
    return cv.cvtColor(small, cv.COLOR_BGR2GRAY)


def change(a, b):
    """Mean absolute luma change between two analysis frames."""
    return float(np.abs(a.astype(np.int16)-b.astype(np.int16)).mean())


def palette(image):
    """Coarse colour histogram used to tell when a new material has taken over the picture."""
    import cv2 as cv
    small = cv.resize(image, (80, 45), interpolation=cv.INTER_AREA)
    hist = cv.calcHist([cv.cvtColor(small, cv.COLOR_BGR2HSV)], [0, 1, 2], None, [12, 4, 4],
                       [0, 180, 0, 256, 0, 256]).ravel()
    return hist/max(1.0, hist.sum())


def survey(clip, require):
    """Decode every frame once. Returns the frame rate, analysis frames, colour histograms and changes."""
    import cv2 as cv
    cap = cv.VideoCapture(str(clip))
    try:
        fps = cap.get(cv.CAP_PROP_FPS)
        require(cap.isOpened() and 5 <= fps <= 240, 'Invalid video or frame rate.')
        greys, colours = [], []
        while True:
            ok, image = cap.read()
            if not ok:
                break
            greys.append(grey(image))
            colours.append(palette(image))
    finally:
        cap.release()
    require(len(greys) >= 2, 'Short or unreadable clip.')
    diffs = [change(a, b) for a, b in zip(greys, greys[1:])]
    return dict(fps=fps, grey=greys, colour=colours, diffs=diffs)


def usable(diffs):
    """First and last frame once a held start or a held tail is dropped.

    diffs[i] is the change from frame i to frame i+1. Generators often pad the end with a still.
    """
    n = len(diffs)+1
    tail = 0
    while tail < len(diffs) and diffs[-1-tail] < HOLD:
        tail += 1
    head = 0
    while head < len(diffs)-tail and diffs[head] < HOLD:
        head += 1
    first = head if head >= 3 else 0
    last = n-1-tail if tail >= 3 else n-1
    return first, last


def median(values):
    values = sorted(values)
    return values[len(values)//2] if values else 0.0


def seam_limit(normal):
    return max(SEAM_RATIO*normal, normal+SEAM_FLOOR, SEAM_FLOOR)


def best_join(tail, head, window=WINDOW, lead=None):
    """Closest pair across a seam.

    tail: analysis frames at the end of the outgoing take, oldest first.
    head: analysis frames at the start of the incoming take.
    Returns (frames dropped from the tail, frames dropped from the head, change). A frame is
    only dropped when it buys a clearly closer pair.
    """
    lead = window if lead is None else lead
    best = (0, 0, change(tail[-1], head[0]))
    for i in range(min(window, len(tail)-1)+1):
        for j in range(min(lead, len(head)-1)+1):
            d = change(tail[-1-i], head[j])
            if d+.25*(i+j) < best[2]+.25*(best[0]+best[1])-1e-9:
                best = (i, j, d)
    return best


def change_point(colours):
    """Frame at which the picture has become the next material.

    Each frame is compared with the first and the last frame of the take by colour histogram.
    The change is complete at the first frame from which the picture stays nearer the end.
    Returns None when the take does not change enough to tell.
    """
    first, last = colours[0], colours[-1]
    span = float(np.abs(first-last).sum())
    if span < .25 or len(colours) < 8:
        return None
    progress = []
    for c in colours:
        a, b = float(np.abs(c-first).sum()), float(np.abs(c-last).sum())
        progress.append(a/(a+b) if a+b else 1.0)
    at = len(progress)-1
    while at > 0 and progress[at-1] >= .72:
        at -= 1
    return at


def lull(before, after, typical):
    """A slow stretch that crosses a seam: how many frames on each side move too little.

    before: changes at the end of the outgoing take, oldest first. after: changes at the
    start of the incoming take. Returns (frames from the tail, frames from the head) or None.
    """
    floor = SLOW*typical

    def run(values):
        count, slack = 0, 0
        for i, v in enumerate(values):
            near = values[max(0, i-2):i+3]
            if median(near) < floor:
                count, slack = i+1, 0
            else:
                slack += 1
                if slack > 2:
                    break
        return count

    a, b = run(before[::-1]), run(after)
    # Both sides of the seam must drag; a slow tail alone is how a take comes to rest.
    if a < 3 or b < 3 or a+b < RAMP_MIN:
        return None
    return a, b


def scroll(greys):
    """How far the background slides between frames, in pixels at analysis size, with a confidence each."""
    import cv2 as cv
    h, w = greys[0].shape
    window = cv.createHanningWindow((w, h), cv.CV_32F)
    out = []
    for a, b in zip(greys, greys[1:]):
        (dx, dy), response = cv.phaseCorrelate(a.astype(np.float32), b.astype(np.float32), window)
        out.append((float(np.hypot(dx, dy)), float(response)))
    return out


def slow_start(pan):
    """A take whose camera starts slowly and then settles: (frames to retime, source positions) or None.

    pan is the output of scroll(). Some generators ease into a tracking shot over several
    seconds, which reads as a slow opening. The opening is resampled so the background
    slides at the settled pace from the first frame.
    """
    speeds = [v for v, _ in pan]
    if len(speeds) < 3*EVEN_MIN or median([r for _, r in pan]) < .3:
        return None
    smooth = [median(speeds[max(0, i-6):i+7]) for i in range(len(speeds))]
    steady = median(smooth[2*len(smooth)//3:])
    lead = 0
    while lead < len(smooth)//2 and smooth[lead] < .8*steady:
        lead += 1
    if steady < .8 or lead < EVEN_MIN or sum(smooth[:lead])/lead > EVEN_RATIO*steady:
        return None
    out, at = [0.0], 0.0
    while True:
        at += min(EVEN_SPEED, max(1.0, steady/max(smooth[min(int(at), lead-1)], 1e-6)))
        if at >= lead-.5:
            break
        out.append(at)
    out.append(float(lead))
    return lead, out


def ramp_positions(count, speed=RAMP_SPEED, ease=EASE):
    """Source positions (in frames) for a smooth run through count frames at up to speed."""
    steps = [1+(speed-1)*(k+1)/(ease+1) for k in range(ease)]
    used = 2*sum(steps)
    hold = max(0, int((count-1-used)/speed))
    speeds = steps+[speed]*hold+steps[::-1]
    out, at = [0.0], 0.0
    for v in speeds:
        at += v
        if at > count-1:
            break
        out.append(at)
    # Land exactly on the last frame so the next piece continues without a repeat.
    if count-1-out[-1] > .5:
        out.append(float(count-1))
    else:
        out[-1] = float(count-1)
    return out


def plan_cut(takes, *, continuous=True, loop=True, ramp=True, smooth=True, even=()):
    """Decide the whole edit from the measurements.

    takes: list of dict(name, grey, diffs, colour) in film order, already at 24 fps.
    continuous: every take starts from the last frame of the one before (guided bridges, chained takes).
    even: indexes of the takes whose slow opening may be brought up to their settled pace (the worlds).
    Returns dict(pieces, seams, loop, frames, typical). Pieces are ('clip', take, first, last),
    ('bridge', take, frame, take, frame, count) or ('ramp', take, first, last, take, first, last, positions).
    """
    spans = [list(usable(t['diffs'])) for t in takes]
    typical = median([d for t, (a, b) in zip(takes, spans) for d in t['diffs'][a:b]])
    notes = []
    for t, (a, b) in zip(takes, spans):
        n = len(t['grey'])
        if a or b != n-1:
            notes.append(dict(take=t['name'], kind='held_frames', first=a, last=b,
                              note=f"{t['name']}: frames {a} to {b} of {n} are used. The rest are held."))
    seams, bridges, ramps = [], {}, {}
    count = len(takes)
    for i in range(count if loop and count > 1 else count-1):
        j = (i+1) % count
        closing = j == 0                       # the seam that joins the end of the film to its start
        A, B = takes[i], takes[j]
        a_last, b_first = spans[i][1], spans[j][0]
        around = A['diffs'][max(spans[i][0], a_last-8):a_last]+B['diffs'][b_first:min(spans[j][1], b_first+8)]
        normal = median(around) or typical
        limit = seam_limit(normal)
        d = raw = change(A['grey'][a_last], B['grey'][b_first])
        record = dict(seam=f"{A['name']}>{B['name']}", raw=round(raw, 2), normal=round(normal, 2),
                      limit=round(limit, 2), action='none')
        if d < HOLD and spans[i][1]-spans[i][0] > 2 and spans[j][1]-spans[j][0] > 2:
            # Both sides show the same picture. Showing it twice would read as a held frame.
            if closing:
                spans[i][1] = a_last = a_last-1
            else:
                spans[j][0] = b_first = b_first+1
            d = change(A['grey'][a_last], B['grey'][b_first])
            record.update(action='drop_repeat')
        if not (continuous or closing):
            record.update(action='cut', note='A planned cut between two separately started takes.')
        elif smooth and d > limit:
            window = LOOP_WINDOW if closing else WINDOW
            tail = A['grey'][max(spans[i][0]+1, a_last-window):a_last+1]
            # The first frame of the film is fixed, so only the tail may move at the loop.
            drop_a, drop_b, d2 = best_join(tail, B['grey'][b_first:b_first+WINDOW+1], window,
                                           lead=0 if closing else WINDOW)
            if (drop_a or drop_b) and (d2 <= limit or d2 <= .8*d):   # drop frames only for a clear gain
                if d2 < HOLD and not closing:  # the closest pair is the same picture: keep only one of the two
                    drop_b += 1
                    d2 = change(A['grey'][a_last-drop_a], B['grey'][b_first+drop_b])
                elif d2 < HOLD:
                    drop_a += 1
                    d2 = change(A['grey'][a_last-drop_a], B['grey'][b_first])
                spans[i][1] = a_last = a_last-drop_a
                spans[j][0] = b_first = b_first+drop_b
                d = d2
                record.update(action='trim', dropped_tail=drop_a, dropped_head=drop_b)
            # Dropping frames found a nearer pair, not a matching one, when more than half the jump is left.
            if (d > limit or (record['action'] == 'trim' and d > .5*raw)) and d <= CUT:
                bridges[i] = BRIDGE
                record.update(action='bridge', frames=BRIDGE)
            elif d > limit:
                record.update(action='flag', note='The two sides are different pictures and cannot be joined '
                              'smoothly. Retake the incoming take from the true last frame of the outgoing one.')
        record.update(change=round(d, 2), outgoing_last=spans[i][1], incoming_first=spans[j][0], loop=closing)
        seams.append(record)
    if ramp:
        for i in range(count-1):
            if i in bridges:
                continue
            A, B = takes[i], takes[i+1]
            (a0, a1), (b0, b1) = spans[i], spans[i+1]
            found = lull(A['diffs'][a0:a1], B['diffs'][b0:b1], typical)
            if found:
                # Leave at least half of each take at its own speed.
                ta, tb = min(found[0], (a1-a0)//2), min(found[1], (b1-b0)//2)
                if ta+tb >= RAMP_MIN:
                    ramps[i] = (ta, tb)
                    seams[i].update(ramp=dict(tail=ta, head=tb, speed=RAMP_SPEED))
    pieces, after = [], {}
    for i, t in enumerate(takes):
        a, b = spans[i]
        if i-1 in ramps:
            a += ramps[i-1][1]
        elif i in even:
            found = slow_start(scroll(t['grey'][a:b+1]))
            if found and found[0] < b-a-(ramps[i][0] if i in ramps else 0):
                lead, positions = found
                pieces.append(('ramp', i, a, a+lead, i, 0, -1, positions))
                notes.append(dict(take=t['name'], kind='slow_start', frames=lead+1, played_in=len(positions),
                                  note=f"{t['name']}: the first {lead+1} frames move slower than the rest of the "
                                       f"take and play in {len(positions)}."))
                a += lead+1
        if i in ramps:
            ta, tb = ramps[i]
            nb0 = spans[i+1][0]
            if a <= b-ta:
                pieces.append(('clip', i, a, b-ta))
            after[i] = len(pieces)
            pieces.append(('ramp', i, b-ta+1, b, i+1, nb0, nb0+tb-1, ramp_positions(ta+tb)))
        else:
            pieces.append(('clip', i, a, b))
            after[i] = len(pieces)
        if i in bridges:
            j = (i+1) % count
            pieces.append(('bridge', i, b, j, spans[j][0], bridges[i]))
    frames = 0
    for p in pieces:
        frames += p[3]-p[2]+1 if p[0] == 'clip' else p[5] if p[0] == 'bridge' else len(p[7])
    for i, seam in enumerate(seams):
        seam['piece'] = after[i]               # the piece that follows the outgoing take
    return dict(pieces=pieces, seams=seams, notes=notes, frames=frames, typical=round(typical, 2), spans=spans)


def starts(pieces):
    """Output frame at which each piece begins."""
    out, at = [], 0
    for p in pieces:
        out.append(at)
        at += p[3]-p[2]+1 if p[0] == 'clip' else p[5] if p[0] == 'bridge' else len(p[7])
    return out


def locate(pieces, take, frame):
    """Output frame showing a given source frame of a take (the nearest one if it was trimmed or retimed)."""
    best = None
    for p, at in zip(pieces, starts(pieces)):
        if p[0] == 'clip' and p[1] == take:
            pos = at+min(max(frame, p[2]), p[3])-p[2]
            if p[2] <= frame <= p[3]:
                return pos
            best = pos if best is None else best
        elif p[0] == 'ramp':
            joined = [(p[1], f) for f in range(p[2], p[3]+1)]+[(p[4], f) for f in range(p[5], p[6]+1)]
            if (take, frame) in joined:
                where = joined.index((take, frame))
                return at+int(np.argmin([abs(x-where) for x in p[7]]))
    return best


# ---------- rendering ----------

def run(*args):
    sp.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *map(str, args)], check=True)


def matrix(clip):
    """Models tag their clips differently. Unlabelled HD video is read as BT.709."""
    tag = sp.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                           'stream=color_space', '-of', 'default=nw=1:nk=1', str(clip)], text=True).strip()
    return 'bt601' if tag in ('smpte170m', 'bt470bg') else 'bt709'


TAGS = 'setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709'
ENCODE = ['-an', '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '2', '-crf', '16', '-pix_fmt', 'yuv420p',
          '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv']


def fit(w, h, source):
    return (f'scale={w}:{h}:force_original_aspect_ratio=increase:in_color_matrix={source}:'
            f'out_color_matrix=bt709:out_range=tv,crop={w}:{h},setsar=1,format=yuv420p,{TAGS}')


def conform(clip, dest):
    """Bring a take to a constant 24 fps so that frame numbers mean the same thing everywhere."""
    tag = 'smpte170m' if matrix(clip) == 'bt601' else 'bt709'    # keep the take's own colour matrix
    run('-i', clip, '-map', '0:v:0', '-vf', f'fps={FPS}', '-an', '-c:v', 'libx264', '-preset', 'veryfast',
        '-threads', '2', '-crf', '10', '-pix_fmt', 'yuv420p', '-colorspace', tag, dest)
    return dest


def tween(a, b, t):
    """Picture between two frames at fraction t, by moving both along the measured motion and mixing them."""
    import cv2 as cv
    h, w = a.shape[:2]
    scale = min(1.0, 640/w)
    size = (max(16, int(w*scale)), max(16, int(h*scale)))
    ga = cv.cvtColor(cv.resize(a, size, interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY)
    gb = cv.cvtColor(cv.resize(b, size, interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY)
    finder = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_MEDIUM)
    grid = np.dstack(np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)))

    def moved(image, source, target, amount):
        flow = finder.calc(target, source, None)       # where each pixel of the target came from
        flow = cv.resize(cv.GaussianBlur(flow, (0, 0), 2), (w, h), interpolation=cv.INTER_LINEAR)/scale
        spot = grid+flow*amount
        return cv.remap(image, spot[..., 0], spot[..., 1], cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)

    # A pixel at time t sits t of the way from a to b: pull a back by t, pull b forward by 1-t.
    return cv.addWeighted(moved(a, ga, gb, t), 1-t, moved(b, gb, ga, 1-t), t, 0)


def read_frames(clip, first, last):
    """Yield frames first..last of a take as BGR arrays, with the take's own colour matrix."""
    info = json.loads(sp.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                                       'stream=width,height', '-of', 'json', str(clip)]))['streams'][0]
    w, h = info['width'], info['height']
    if last < first:
        return
    reader = sp.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(clip), '-map', '0:v:0', '-vf',
                       f"select='between(n,{first},{last})',scale=in_color_matrix={matrix(clip)}:in_range=tv,"
                       'format=bgr24', '-fps_mode', 'passthrough', '-frames:v', str(last-first+1),
                       '-f', 'rawvideo', '-'], stdout=sp.PIPE)
    try:
        for _ in range(last-first+1):
            raw = reader.stdout.read(w*h*3)
            if len(raw) < w*h*3:
                break
            yield np.frombuffer(raw, np.uint8).reshape(h, w, 3)
    finally:
        reader.stdout.close()
        reader.wait()


def write_frames(frames, dest, w, h):
    """Encode BGR frames at the output size. Returns how many were written."""
    import cv2 as cv
    writer, count = None, 0
    try:
        for frame in frames:
            if writer is None:
                sh, sw = frame.shape[:2]
                writer = sp.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                                   '-s', f'{sw}x{sh}', '-r', str(FPS), '-i', '-', '-vf', fit(w, h, 'bt709'),
                                   *ENCODE, str(dest)], stdin=sp.PIPE)
            if frame.shape[:2] != (sh, sw):
                frame = cv.resize(frame, (sw, sh), interpolation=cv.INTER_AREA)
            writer.stdin.write(np.ascontiguousarray(frame).tobytes())
            count += 1
    finally:
        if writer:
            writer.stdin.close()
            if writer.wait():
                raise RuntimeError('Encoder stopped early.')
    return count


def render_piece(piece, files, dest, w, h):
    """Encode one piece of the plan at the output size. Returns its length in frames."""
    kind = piece[0]
    if kind == 'clip':
        _, i, a, b = piece
        run('-i', files[i], '-map', '0:v:0', '-vf',
            f"select='between(n,{a},{b})',setpts=N/({FPS}*TB),{fit(w, h, matrix(files[i]))}",
            '-frames:v', b-a+1, '-r', FPS, *ENCODE, dest)
        return b-a+1
    if kind == 'bridge':
        _, i, a, j, b, count = piece
        start, end = next(read_frames(files[i], a, a)), next(read_frames(files[j], b, b))
        return write_frames((tween(start, end, (k+1)/(count+1)) for k in range(count)), dest, w, h)
    _, i, a0, a1, j, b0, b1, positions = piece

    def region():
        yield from read_frames(files[i], a0, a1)
        yield from read_frames(files[j], b0, b1)

    def resampled():
        source = region()
        at, low, high = 0, next(source), next(source, None)
        for p in positions:
            while high is not None and p >= at+1:
                at, low, high = at+1, high, next(source, None)
            part = p-at
            # Quarter steps: whole positions are the original frames, the rest are made between two of them.
            part = round(part*4)/4
            yield low if part <= 0 or high is None else high if part >= 1 else tween(low, high, part)

    return write_frames(resampled(), dest, w, h)


# ---------- portrait: follow the subject ----------

def hue_mask(hsv, colour, tolerance=9):
    """Pixels of one saturated colour. colour is (hue 0-179, saturation floor, value floor)."""
    hue, sat, val = colour
    h = hsv[..., 0].astype(np.int16)
    gap = np.abs(h-hue)
    gap = np.minimum(gap, 180-gap)
    return (gap <= tolerance) & (hsv[..., 1] >= sat) & (hsv[..., 2] >= val)


def colour_of(text):
    """Read '#RRGGBB' as an OpenCV hue with floors for saturation and value. None when it is not a vivid colour."""
    import colorsys
    if not (isinstance(text, str) and len(text) == 7 and text[0] == '#'):
        return None
    try:
        r, g, b = (int(text[k:k+2], 16)/255 for k in (1, 3, 5))
    except ValueError:
        return None
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    if s < .45 or v < .3:
        return None
    return (int(round(h*180)) % 180, int(max(90, s*255*.55)), int(max(70, v*255*.45)))


def blobs(image, colours, width=320):
    """Marked regions in one frame: (area, x, y, fill, aspect) with x and y as fractions of the frame.

    fill is the share of the bounding box that is covered. A painted dot or seal is compact
    (fill near 0.8) while leaves, cloth and glints of the same colour are not.
    """
    import cv2 as cv
    h, w = image.shape[:2]
    small = cv.resize(image, (width, max(2, round(width*h/w))), interpolation=cv.INTER_AREA)
    hsv = cv.cvtColor(small, cv.COLOR_BGR2HSV)
    mask = np.zeros(hsv.shape[:2], bool)
    for colour in colours:
        mask |= hue_mask(hsv, colour)
    mask = cv.morphologyEx(mask.astype(np.uint8), cv.MORPH_OPEN, np.ones((3, 3), np.uint8))
    total, _, stats, centres = cv.connectedComponentsWithStats(mask)
    found = []
    mh, mw = mask.shape
    for k in range(1, total):
        size, bw, bh = (int(stats[k, c]) for c in (cv.CC_STAT_AREA, cv.CC_STAT_WIDTH, cv.CC_STAT_HEIGHT))
        if size >= 12:
            found.append((size, float(centres[k][0]/mw), float(centres[k][1]/mh), size/(bw*bh), bw/bh))
    return sorted(found, reverse=True)[:12]


def compact(blob, area):
    size, _, _, fill, aspect = blob
    return 12 <= size <= .012*area and fill >= .7 and .6 <= aspect <= 1.6


def trace(track, area=320*180):
    """Follow the mark through the film and find the prop beside it.

    The mark is the compact region seen for the longest unbroken run of frames, linked by nearness.
    The prop is the largest other region level with the mark and a short way from it.
    Returns per frame (mark x or None, prop x or None).
    """
    def reach(frames):
        # How far the subject can have moved in the frame over this many frames.
        return min(.15, .012*frames+.04)

    chains, live = [], []
    for n, found in enumerate(track):
        discs = [b for b in found if compact(b, area)]
        taken, grown = set(), []
        for chain in live:
            last_n, _, x, y = chain[-1]
            near = [(abs(b[1]-x)+abs(b[2]-y), k) for k, b in enumerate(discs)
                    if k not in taken and abs(b[1]-x)+abs(b[2]-y) <= reach(n-last_n)]
            if near:
                k = min(near)[1]
                taken.add(k)
                chain.append((n, discs[k][0], discs[k][1], discs[k][2]))
            if n-chain[-1][0] <= 12:              # a chain survives half a second out of sight
                grown.append(chain)
        for k, b in enumerate(discs):
            if k not in taken:
                chain = [(n, b[0], b[1], b[2])]
                chains.append(chain)
                grown.append(chain)
        live = grown
    out = [[None, None] for _ in track]
    # Longest chains first; a later chain may only fill frames that are still empty.
    for chain in sorted(chains, key=len, reverse=True):
        # Longest chains first. A later chain only fills frames that are still empty.
        chain = [point for point in chain if out[point[0]][0] is None]
        if len(chain) < 10:
            continue
        # The subject cannot cross the frame in a few frames: a chain far from where the mark
        # was last seen, or is next seen, is something else of the same colour.
        first, last = chain[0], chain[-1]
        before = next((k for k in range(first[0]-1, -1, -1) if out[k][0] is not None), None)
        after = next((k for k in range(last[0]+1, len(out)) if out[k][0] is not None), None)
        if any(k is not None and abs(out[k][0][0]-end[2]) > .012*abs(k-end[0])+.04
               for k, end in ((before, first), (after, last))):
            continue
        for n, size, x, y in chain:
            out[n][0] = (x, y, size)
    options = {}
    for n, found in enumerate(track):
        if out[n][0] is not None:
            x, y, size = out[n][0]
            options[n] = [b for b in found if b[0] >= 1.5*size and abs(b[2]-y) <= .35
                          and .1 <= abs(b[1]-x) <= .6 and .4 <= b[4] <= 2.5]
    # The prop keeps a steady lead on the subject. Scenery of the same colour does not.
    leads = [max(found)[1]-out[n][0][0] for n, found in options.items() if found]
    usual = median(leads) if leads else 0.0
    for n in sorted(options):
        x = out[n][0][0]
        near = [(abs(b[1]-x-usual), b[1]) for b in options[n] if abs(b[1]-x-usual) <= .18]
        prop = min(near)[1] if near else None
        if prop is not None:
            usual = .9*usual+.1*(prop-x)
        out[n] = [x, prop]
    return [tuple(pair) for pair in out]


def follow(track, aspect, *, base=None, body=.17, lead=.08):
    """Window per frame from the tracked marks: (centre x, width) as fractions of the frame width.

    track: per frame, the regions from blobs(). aspect: source width over height. The window is
    a square of the frame height at its narrowest and widens smoothly when the prop runs ahead.
    Returns (windows, confidence): confidence is the share of frames in which the mark was found.
    """
    n = len(track)
    base = base or min(1.0, 1/aspect)
    seen = trace(track)
    marked = [i for i, (m, _) in enumerate(seen) if m is not None]
    confidence = len(marked)/max(1, n)
    if len(marked) < 2:
        return [(.5, 1.0)]*n, 0.0
    index = np.arange(n)
    mark = np.interp(index, marked, [seen[i][0] for i in marked])
    propped = [i for i, (m, q) in enumerate(seen) if m is not None and q is not None]
    # Where the prop is out of sight, assume it keeps its usual lead on the subject.
    gap = np.interp(index, propped, [seen[i][1]-seen[i][0] for i in propped]) if propped else np.zeros(n)

    def smooth(values, radius=18):
        kernel = np.hanning(2*radius+1)
        kernel /= kernel.sum()
        padded = np.concatenate([np.full(radius, values[0]), values, np.full(radius, values[-1])])
        return np.convolve(padded, kernel, 'valid')

    def steady(values, radius):
        # A few frames of a wrong sighting must not pull the window: take the middle value around each frame.
        return np.array([np.median(values[max(0, i-radius):i+radius+1]) for i in range(n)])

    mark, gap = smooth(steady(mark, 6), 6), smooth(steady(gap, 9), 12)
    prop = mark+gap
    lo = np.minimum(mark-body, prop-lead)
    hi = np.maximum(mark+body, prop+lead)
    centre = smooth((lo+hi)/2)

    def eased(values, rate, grow_only=False):
        # Limit the change per frame, forwards then backwards. With grow_only the value is only ever raised.
        values = values.copy()
        for order, step in ((range(1, n), -1), (range(n-2, -1, -1), 1)):
            for i in order:
                near = values[i+step]
                values[i] = max(values[i], near-rate) if grow_only else min(max(values[i], near-rate), near+rate)
        return values

    # The window pans and zooms slowly. A subject that outruns the pan is kept in view by widening.
    centre = eased(centre, PAN)
    width = np.maximum(base, hi-lo)
    width = smooth(np.array([width[max(0, i-12):i+13].max() for i in range(n)]))
    width = np.maximum(width, 2*np.maximum(centre-lo, hi-centre))
    width = np.clip(eased(width, PAN, grow_only=True), base, 1.0)
    centre = np.clip(centre, width/2, 1-width/2)
    return [(float(c), float(w)) for c, w in zip(centre, width)], float(confidence)


def render_tall(wide, dest, windows, w=1080, h=1920):
    """Portrait cut: the followed window fills the width, a soft dark copy of the frame fills the rest."""
    import cv2 as cv
    info = json.loads(sp.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                                       'stream=width,height', '-of', 'json', str(wide)]))['streams'][0]
    sw, sh = info['width'], info['height']
    reader = sp.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(wide), '-map', '0:v:0', '-vf',
                       'scale=in_color_matrix=bt709:in_range=tv,format=bgr24', '-f', 'rawvideo', '-'],
                      stdout=sp.PIPE)
    writer = sp.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                       '-s', f'{w}x{h}', '-r', str(FPS), '-i', '-', '-vf',
                       f'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,{TAGS}',
                       *ENCODE, str(dest)], stdin=sp.PIPE)
    size = sw*sh*3
    done = 0
    try:
        for centre, width in windows:
            raw = reader.stdout.read(size)
            if len(raw) < size:
                break
            frame = np.frombuffer(raw, np.uint8).reshape(sh, sw, 3)
            cw = int(round(min(1.0, width)*sw/2))*2
            x = int(round(min(max(centre*sw-cw/2, 0), sw-cw)))
            ch = min(sh, int(round(cw*h/w/2))*2)
            y = (sh-ch)//2
            part = frame[y:y+ch, x:x+cw]
            th = int(round(ch*w/cw/2))*2
            subject = cv.resize(part, (w, th), interpolation=cv.INTER_CUBIC if cw < w else cv.INTER_AREA)
            if th >= h:
                top = (th-h)//2
                out = subject[top:top+h]
            else:
                # Fill the rest with a soft, dimmed copy of the same window, grown to cover the frame.
                grow = max(w/cw, h/ch)
                cover = cv.resize(part, (max(w//8, int(cw*grow/8)+1), max(h//8, int(ch*grow/8)+1)),
                                  interpolation=cv.INTER_AREA)
                oy, ox = (cover.shape[0]-h//8)//2, (cover.shape[1]-w//8)//2
                small = cv.GaussianBlur(cover[oy:oy+h//8, ox:ox+w//8], (0, 0), 6)
                out = cv.resize((small*.62).astype(np.uint8), (w, h), interpolation=cv.INTER_LINEAR)
                top = (h-th)//2
                out[top:top+th] = subject
            writer.stdin.write(np.ascontiguousarray(out).tobytes())
            done += 1
    finally:
        reader.stdout.close()
        reader.wait()
        writer.stdin.close()
        code = writer.wait()
    if code or done != len(windows):
        raise RuntimeError('Portrait render stopped early.')
    return done
