"""Automatic checks on a new take. They decide the failures a number can decide.

A take that fails here is remade with a corrected direction and a new seed, up to the
retake limit shown in the quote. Everything else is still judged by eye on the frame pages.
"""
MOTION_FLOOR = 3.0  # the same floor the frame review flags as low_motion
MARK_SHARE = 0.25   # the mark must be found in at least this share of the frames
DIRECTIONS = {
    'motion': 'Keep the subject moving through its full action in every second. No held or static frames.',
    'held_frames': 'Keep the subject moving through its full action in every second. No held or static frames.',
    'jump': 'One continuous take. Arrive at the closing pose by moving there. No cut and no still at the end.',
    'mark': 'Keep {anchor} clearly visible at the same place on the body in every frame.',
    'length': '',
}
# Which review check each automatic failure counts against.
REVIEW = {'motion': 'motion_cycle', 'held_frames': 'motion_cycle', 'jump': 'transition', 'mark': 'anchor'}


def watcher(colour):
    """Detector for frame_review.inspect that records where the mark colour is seen."""
    import edit
    seen = []

    def detect(stream, fps):
        for _, image in stream:
            seen.append(edit.blobs(image, [colour]))
        return []

    return detect, seen


def mark_share(seen):
    import edit
    found = edit.trace(seen)
    return sum(m is not None for m, _ in found)/max(1, len(found))


def judge(take, seconds, share=None):
    """List of failures, each with the measurement that decided it. Empty when the take may go to review."""
    failed = []
    frames, fps = take['frame_count'], take['fps']
    flags = take.get('flags', [])
    held = [f for f in flags if f.get('kind') == 'freeze']
    edge = sum(f['last']-f['first'] for f in held if f['first'] == 0 or f['last'] >= frames-1)
    inner = [f for f in held if f['first'] > 0 and f['last'] < frames-1]
    moving = (frames-edge)/fps
    if take['motion'] < MOTION_FLOOR:
        failed.append(dict(check='motion', measured=take['motion'], needed=MOTION_FLOOR,
                           reason=f"Mean frame change {take['motion']} is under {MOTION_FLOOR}: the subject barely moves."))
    elif moving+.001 < seconds:
        failed.append(dict(check='length', measured=round(moving, 2), needed=seconds,
                           reason=f'{moving:.2f} s of moving picture, and the shot needs {seconds} s.'))
    for f in [f for f in flags if f.get('kind') == 'jump'][:1]:
        failed.append(dict(check='jump', measured=f['value'], frame=f['frame'],
                           reason=f"Frame {f['frame']} jumps (change {f['value']}): there is a cut inside the take."))
    for f in inner[:1]:
        failed.append(dict(check='held_frames', first=f['first'], last=f['last'],
                           reason=f"Frames {f['first']} to {f['last']} are held in the middle of the take."))
    if share is not None and share < MARK_SHARE:
        failed.append(dict(check='mark', measured=round(share, 3), needed=MARK_SHARE,
                           reason=f'The mark colour was found in {share:.0%} of the frames.'))
    return failed


def direction(failed, anchor):
    """The words added to the prompt for the retake."""
    out = []
    for f in failed:
        text = DIRECTIONS[f['check']].format(anchor=anchor)
        if text and text not in out:
            out.append(text)
    return ' '.join(out)
