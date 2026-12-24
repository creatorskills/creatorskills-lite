"""Regional scores for the loop, synthesised with NumPy only.

Every note is computed here. No samples, recordings or existing tunes are used.
The melodies are generated from the project seed inside a traditional mode, the
accents land on each material change and every tail wraps to the start, so the
film loops without an audible seam.
"""
import functools
import json
import subprocess as sp
import wave
import zlib

import numpy as np

SR = 48000
TARGET_LUFS = -15.0
PEAK_DBFS = -2.5       # the score file; AAC encoding adds up to about 1 dB, and the film must stay under -1
DELIVERY_PEAK = -1.0
TAU = 2*np.pi


def hz(m):
    return 440.0*2**((np.asarray(m, float)-69)/12)


# ---------- filters and loudness ----------

def quick(n):
    """Smallest block of at least n samples that transforms fast (factors 2, 3 and 5 only)."""
    best = 1 << (max(1, n)-1).bit_length()
    p5 = 1
    while p5 < best:
        p35 = p5
        while p35 < best:
            size = p35
            while size < n:
                size *= 2
            best = min(best, size)
            p35 *= 3
        p5 *= 5
    return best


def shape(x, lo=None, hi=None, order=4):
    """Zero-phase spectral band shaping."""
    if not len(x):
        return x
    size = quick(len(x))
    spec = np.fft.rfft(x, size)
    f = np.fft.rfftfreq(size, 1/SR)+1e-9
    if hi:
        spec = spec/np.sqrt(1+(f/hi)**order)
    if lo:
        spec = spec/np.sqrt(1+(lo/f)**order)
    return np.fft.irfft(spec, size)[:len(x)]


def k_weight(x):
    """ITU-R BS.1770 pre-filter applied in the frequency domain (circular, which suits a loop)."""
    w = TAU*np.fft.rfftfreq(len(x), 1.0)
    z = np.exp(-1j*w)

    def biquad(b, a):
        return (b[0]+b[1]*z+b[2]*z*z)/(a[0]+a[1]*z+a[2]*z*z)

    h = (biquad((1.53512485958697, -2.69169618940638, 1.19839281085285),
                (1.0, -1.69065929318241, 0.73248077421585)) *
         biquad((1.0, -2.0, 1.0), (1.0, -1.99004745483398, 0.99007225036621)))
    return np.fft.irfft(np.fft.rfft(x)*h, len(x))


def loudness(stereo):
    """Integrated loudness in LUFS with the standard two gates."""
    stereo = np.atleast_2d(stereo.T).T
    block, hop = int(.4*SR), int(.1*SR)
    if len(stereo) < block:
        return -70.0
    power = 0
    for ch in range(stereo.shape[1]):
        y = k_weight(stereo[:, ch])
        c = np.concatenate([[0.0], np.cumsum(y*y)])
        starts = np.arange(0, len(y)-block+1, hop)
        power = power+(c[starts+block]-c[starts])/block
    level = -0.691+10*np.log10(np.maximum(power, 1e-12))
    kept = power[level > -70]
    if not len(kept):
        return -70.0
    gate = -0.691+10*np.log10(kept.mean())-10
    kept = power[(level > -70) & (level > gate)]
    return float(-0.691+10*np.log10(kept.mean()))


def true_peak(stereo):
    """Peak in dBFS after four-times oversampling of the loudest stretches."""
    top = float(np.abs(stereo).max()) if stereo.size else 0.0
    size = 1 << 15
    for ch in range(stereo.shape[1]):
        x = stereo[:, ch]
        for i in range(0, len(x), size-256):
            part = x[i:i+size]
            # Reconstruction between samples adds a few dB at most, so quiet stretches cannot set the peak.
            if len(part) < 8 or np.abs(part).max() < .7*top:
                continue
            up = np.fft.irfft(np.fft.rfft(part), 4*len(part), norm='forward')/len(part)
            top = max(top, float(np.abs(up).max()))
    return float(20*np.log10(max(top, 1e-9)))


def master(stereo, target=TARGET_LUFS, ceiling=PEAK_DBFS):
    """Bring the mix to the target loudness and keep the true peak under the ceiling."""
    out = stereo.astype(float)
    limit = 10**(ceiling/20)
    level, peak = loudness(out), true_peak(out)
    for _ in range(5):
        gain = target-level
        out *= 10**(gain/20)
        level, peak = level+gain, peak+gain    # both follow a plain gain exactly
        if peak <= ceiling:
            break
        # Round the few peaks above the knee, then measure again.
        knee = .7*limit
        mag = np.abs(out)
        over = mag > knee
        out[over] = np.sign(out[over])*(knee+(limit-knee)*np.tanh((mag[over]-knee)/(limit-knee))*.96)
        level, peak = loudness(out), true_peak(out)
    return out, dict(lufs=round(level, 2), true_peak_dbfs=round(peak, 2))


# ---------- the looped tape ----------

class Tape:
    """Mix bus whose length is the film. Anything past the end is folded back onto the start."""

    def __init__(self, seconds, seed):
        self.n = int(round(seconds*SR))
        self.dry = np.zeros((self.n, 2))
        self.send = np.zeros(self.n)
        self.seed = seed
        self.parts = {}

    def _fold(self, target, start, sig):
        n = self.n
        start %= n
        while len(sig):
            room = n-start
            target[start:start+min(room, len(sig))] += sig[:room]
            sig = sig[room:]
            start = 0

    def add(self, part, t, sig, gain=1.0, pan=0.0, wet=.2):
        i = int(round(t*SR))
        self.parts[part] = self.parts.get(part, 0.0)+float((sig*sig).sum())*gain*gain
        left, right = np.cos((pan+1)*np.pi/4), np.sin((pan+1)*np.pi/4)
        self._fold(self.dry, i, np.stack([sig*left, sig*right], 1)*gain*np.sqrt(2))
        self._fold(self.send, i, sig*gain*wet)

    def render(self, seconds=2.4):
        """Add a generated room. The convolution is circular so the room also wraps."""
        rng = np.random.default_rng(self.seed+101)
        m = int(seconds*SR)
        t = np.arange(m)/SR
        out = self.dry.copy()
        spec = np.fft.rfft(self.send)
        for ch in range(2):
            ir = shape(rng.normal(0, 1, m)*np.exp(-t*6.9/seconds), 180, 4200)
            ir[:int(.011*SR)] = 0
            ir /= np.sqrt((ir**2).sum())
            room = np.zeros(self.n)
            # Fold a long impulse response into the loop length before the circular product.
            for i in range(0, m, self.n):
                part = ir[i:i+self.n]
                room[:len(part)] += part
            out[:, ch] += np.fft.irfft(spec*np.fft.rfft(room), self.n)*.55
        return out


# ---------- instruments ----------

def fade(n, attack, release):
    env = np.ones(n)
    a, r = min(n, int(attack*SR)), min(n, int(release*SR))
    if a:
        env[:a] *= .5-.5*np.cos(np.pi*np.arange(a)/a)
    if r:
        env[-r:] *= .5+.5*np.cos(np.pi*np.arange(r)/r)
    return env


@functools.lru_cache(maxsize=4)
def unit(size):
    """One sample of delay at every bin of a block."""
    return np.exp(-1j*TAU*np.fft.rfftfreq(size, 1.0))


def string(freq, dur, rng, *, bright=.7, ring=3.0, pick=.2, soft=.4, cents=None, click=.25):
    """Plucked string: a noise burst circulating in a damped delay loop (Karplus-Strong).

    The loop is solved in the frequency domain, so the delay can be fractional and the pitch exact.
    cents: optional per-sample pitch offset for presses, slides and vibrato.
    """
    n = int(dur*SR)
    top = freq if cents is None else freq*2**(float(np.max(cents))/1200)
    delay = SR/top-soft
    p = max(4, int(np.ceil(delay)))
    # What still rings past the block wraps round at under -30 dB, below the pluck itself.
    size = quick(int(max(n, .5*ring*SR))+p+8)
    burst = rng.uniform(-1, 1, p)
    burst = burst-np.roll(burst, max(1, int(pick*p)))
    for _ in range(int(round((1-bright)*8))):
        burst = .5*(burst+np.roll(burst, 1))
    burst -= burst.mean()
    burst /= np.abs(burst).max()+1e-9
    turn = unit(size)
    loop = 10**(-3/(top*ring))*((1-soft)+soft*turn)*np.exp(-1j*TAU*np.fft.rfftfreq(size, 1.0)*delay)
    y = np.fft.irfft(np.fft.rfft(burst, size)/(1-loop), size)
    if cents is None:
        y = y[:n].copy()
    else:
        step = 2**((cents-float(np.max(cents)))/1200)
        y = np.interp(np.concatenate([[0.0], np.cumsum(step)[:-1]]), np.arange(size), y)
    if click:
        m = min(n, int(.012*SR))
        y[:m] += click*shape(rng.normal(0, 1, m), 1500, 9000)*np.exp(-np.arange(m)/(.003*SR))
    return y*fade(n, .0008, min(.08, dur/4))


def wind(freq, dur, rng, *, breath=.22, attack=.09, scoop=-70, fall=0, vib=(5.0, 14, .35),
         partials=(1, .32, .12, .05), buzz=0.0, swell=.15, cents=None):
    """End-blown or transverse flute: a few harmonics, a breath band, a scooped start."""
    n = int(dur*SR)
    t = np.arange(n)/SR
    rate, depth, onset = vib
    bend = scoop*np.exp(-t/.06)
    if fall:
        bend = bend+fall*np.clip((t-(dur-.32))/.32, 0, 1)**2
    bend = bend+depth*np.sin(TAU*rate*t+rng.uniform(0, TAU))*np.clip((t-onset)/.5, 0, 1)
    if cents is not None:
        bend = bend+cents
    f = freq*2**(bend/1200)
    ph = TAU*np.cumsum(f)/SR
    tone = sum(a*np.sin((k+1)*ph) for k, a in enumerate(partials))
    if buzz:
        # A vibrating membrane adds bright odd harmonics as the player pushes.
        tone = tone+buzz*shape(np.tanh(3.5*np.sin(ph))+.4*np.sign(np.sin(ph)), 1800, 7000)
    air = shape(rng.normal(0, 1, n), freq*.9, freq*4.5)
    air = air/(np.abs(air).max()+1e-9)*(breath*(1+2.2*np.exp(-t/.05)))
    env = fade(n, attack, min(.22, dur/3))*(1-swell+swell*np.sin(np.pi*np.clip(t/dur, 0, 1)))
    return (tone/sum(partials)+air)*env


def drum(low, high, dur, rng, *, ring=.3, snap=.3, band=(200, 2500), drop=22):
    """Skinned drum: a falling body tone and a short stick noise."""
    n = int(dur*SR)
    t = np.arange(n)/SR
    f = low+(high-low)*np.exp(-t*drop)
    body = np.sin(TAU*np.cumsum(f)/SR)*np.exp(-t/ring)
    body += .35*np.sin(TAU*np.cumsum(f*1.59)/SR)*np.exp(-t/(ring*.45))
    noise = shape(rng.normal(0, 1, n), *band)
    noise = noise/(np.abs(noise).max()+1e-9)*np.exp(-t/.018)
    return (body+snap*noise)*fade(n, .0006, .02)


def metal(freq, dur, rng, *, ratios=(1, 2.76, 5.4, 8.93), amps=(1, .42, .2, .07),
          rings=(2.4, 1.0, .4, .16), beat=0.0, attack=.001, click=.12):
    """Struck bar, bowl or gong as decaying inharmonic partials. beat detunes a pair."""
    n = int(dur*SR)
    t = np.arange(n)/SR
    y = np.zeros(n)
    for ratio, amp, ring in zip(ratios, amps, rings):
        for shift in ((-beat/2, beat/2) if beat else (0,)):
            y += amp*np.sin(TAU*(freq*ratio+shift)*t+rng.uniform(0, TAU))*np.exp(-t/ring)
    if beat:
        y *= .5
    if click:
        m = min(n, int(.008*SR))
        y[:m] += click*shape(rng.normal(0, 1, m), 900, 7000)*np.exp(-np.arange(m)/(.002*SR))
    return y*fade(n, attack, min(.06, dur/4))


def jingle(dur, rng, count=14):
    """Cluster bells shaken on a handle."""
    n = int(dur*SR)
    y = np.zeros(n)
    for _ in range(count):
        m = int(rng.uniform(.08, .22)*SR)
        t = np.arange(m)/SR
        f = rng.uniform(3200, 8200)
        ping = (np.sin(TAU*f*t)+.5*np.sin(TAU*f*1.47*t))*np.exp(-t/rng.uniform(.03, .07))
        i = int(rng.uniform(0, max(1, n-m)))
        y[i:i+m] += ping[:n-i]*rng.uniform(.4, 1)
    return y/(np.abs(y).max()+1e-9)


def cue(sound, rng):
    """The foley cue of a world: paper or cloth rustle, ceramic or glass ping, wood or lacquer tap."""
    n = SR//2
    t = np.arange(n)/SR
    name = sound.lower()
    if 'rustle' in name:
        y = shape(rng.normal(0, 1, n), 900, 7000)*np.exp(-11*t)*(.6+.4*np.sin(TAU*31*t)**2)
    else:
        pitch = 1350 if 'ping' in name else 420
        y = np.sin(TAU*pitch*t)*np.exp(-14*t)+.3*np.sin(TAU*pitch*2.4*t)*np.exp(-30*t)
    return y/(np.abs(y).max()+1e-9)*fade(n, .002, .05)


# ---------- writing the music ----------

def sections(seconds, accents, pulse):
    """Phrases run between the loop start, each accent and the loop end.

    Returns (start, beat length, beat count) with a whole number of beats per phrase.
    """
    marks = [0.0]+[a for a in sorted(accents) if .75*pulse < a < seconds-.75*pulse]+[seconds]
    out = []
    for a, b in zip(marks, marks[1:]):
        count = max(2, int(round((b-a)/pulse)))
        out.append((a, (b-a)/count, count))
    return out


def degree(scale, d, octave=1200.0):
    """Frequency of scale step d. The scale is given in Hz for one octave."""
    o, i = divmod(int(d), len(scale))
    return scale[i]*2**(o*octave/1200)


def melody(rng, beats, *, low, high, start, end, lengths=(2, 1, 1, 2, 3), arch=3.0, rest=1.0):
    """A new line of (degree, beat, beats held) that rises and settles on the closing tone.

    The line enters after one beat and stops rest beats before the phrase ends.
    """
    notes, at, d = [], 1.0, start
    last = beats-rest
    k = int(rng.integers(0, len(lengths)))
    while at < last-.01:
        hold = min(float(lengths[k % len(lengths)]), last-at)
        k += 1
        x = at/max(1.0, last)
        goal = start+arch*np.sin(np.pi*min(1.0, x*1.15))+(end-start)*x
        move = int(np.clip(round(goal-d+rng.normal(0, .7)), -2, 2))
        if at+hold >= last-.01:
            d = end
        else:
            d = int(np.clip(d+(move or int(rng.choice([-1, 1]))), low, high))
        notes.append((d, at, hold))
        at += hold
    return notes


def japan(tape, plan, rng):
    """Koto and shakuhachi duet in D miyako-bushi with taiko, shime-daiko and suzu."""
    scale = hz([62, 63, 67, 69, 70])           # D E-flat G A B-flat
    figures = ([0, 2, 4, 2], [0, 3, 4, 3], [0, 2, 3, 4], [4, 3, 2, 0], [0, 4, 3, 2])
    roots = (0, 0, 3, 0, 2, 0, 3, 1)
    phrases = sections(plan['seconds'], plan['accents'], 60/66)
    for s, (t0, beat, count) in enumerate(phrases):
        final = s == len(phrases)-1
        for b in range(count):
            t = t0+b*beat
            closing = b == count-1
            root = 0 if closing else roots[(b+s) % len(roots)]
            figure = figures[int(rng.integers(0, len(figures)))]
            tape.add('koto', t, string(degree(scale, root-5), beat*2.4, rng, bright=.55, ring=3.2, pick=.14),
                     .4 if b else .5, -.1, .22)
            for k, step in enumerate(figure):
                if closing and not final and k >= 2:
                    break                      # leave room for the sweep into the accent
                f = degree(scale, root+step+(5 if s % 2 and k == 2 else 0))
                press = None
                if k == 3 and rng.random() < .3:  # press the string behind the bridge after plucking
                    press = 100*np.clip((np.arange(int(beat*1.5*SR))/SR-.09)/.07, 0, 1)
                tape.add('koto', t+k*beat/4+rng.normal(0, .004),
                         string(f, beat*1.5, rng, bright=.85, ring=2.2, pick=.11, soft=.34, cents=press),
                         .27+.06*(k == 0), .18, .24)
        # Shakuhachi: long breathing tones over the koto figures.
        line = melody(rng, count, low=3, high=10, start=(5, 7, 8, 5)[s % 4],
                      end=5 if final else (3, 5, 8)[s % 3], lengths=(2, 1, 3, 2, 1), rest=.25 if final else 1)
        for i, (d, at, hold) in enumerate(line):
            last = i == len(line)-1
            tape.add('shakuhachi', t0+at*beat,
                     wind(degree(scale, d), hold*beat*(1.0 if last else .96), rng, breath=.26,
                          scoop=-90 if i == 0 else -45, fall=-55 if last else 0,
                          vib=(4.6, 18 if hold >= 2 else 8, .3), partials=(1, .42, .16, .07)), .33, -.22, .34)
        if s:
            # Material change: koto sweep, taiko, shime-daiko and suzu land together.
            for k, d in enumerate(range(12, 3, -1)):
                tape.add('koto', t0-.42+k*.047, string(degree(scale, d), 1.1, rng, bright=.9, ring=1.6, pick=.1),
                         .15+.012*k, .25, .3)
            tape.add('taiko', t0, drum(55, 120, 1.2, rng, ring=.34, snap=.55, band=(150, 2200)), .5, 0, .16)
            tape.add('taiko', t0-.11, drum(250, 330, .22, rng, ring=.06, snap=.9, band=(900, 5200)), .2, .3, .12)
            tape.add('taiko', t0-.02, drum(250, 330, .22, rng, ring=.06, snap=.9, band=(900, 5200)), .28, .3, .12)
            tape.add('bell', t0, jingle(.5, rng), .12, .35, .3)
            tape.add('koto', t0+.01, string(degree(scale, -10), 4.5, rng, bright=.5, ring=4.5, pick=.16), .46, -.05, .25)
        else:
            tape.add('bell', t0, metal(degree(scale, 10), 3.0, rng, rings=(2.6, 1.1, .5, .2)), .1, .3, .4)
        for b in range(2, count-1, 2):          # quiet heartbeat between the accents
            tape.add('taiko', t0+b*beat, drum(60, 98, .6, rng, ring=.2, snap=.3), .13 if s else .08, 0, .12)
            if s >= 2:
                tape.add('taiko', t0+(b+.5)*beat, drum(255, 320, .16, rng, ring=.05, snap=.8, band=(900, 5000)),
                         .07, .3, .1)


def korea(tape, plan, rng):
    """Gayageum and daegeum in an E-flat pyeongjo mode over a janggu cycle in triple time."""
    scale = hz([63, 65, 68, 70, 72])           # hwang, tae, jung, im, nam
    cycle = {0: 'deong', 2: 'gi', 3: 'kung', 4: 'deok', 6: 'kung', 8: 'gi', 9: 'kung', 10: 'deok', 11: 'roll'}

    def janggu(t, kind, gain):
        if kind in ('deong', 'kung'):           # the low skin, struck with the palm
            tape.add('janggu', t, drum(78, 108, .4, rng, ring=.13, snap=.2, band=(80, 700), drop=30),
                     gain*(.46 if kind == 'deong' else .33), -.25, .12)
        if kind in ('deong', 'deok', 'gi'):     # the high skin, struck with a thin stick
            tape.add('janggu', t, drum(390, 520, .16, rng, ring=.045, snap=1.1, band=(1500, 6500), drop=60),
                     gain*dict(deong=.42, deok=.4, gi=.18)[kind], .3, .12)

    phrases = sections(plan['seconds'], plan['accents'], 60/72)
    for s, (t0, beat, count) in enumerate(phrases):
        third = beat/3
        final = s == len(phrases)-1
        for b in range(count):
            for k in range(3):
                kind = cycle.get((b % 4)*3+k)
                t = t0+b*beat+k*third
                if kind == 'roll':
                    for r in range(3):
                        janggu(t+r*third/3, 'gi', .5+.2*r)
                elif kind:
                    janggu(t, kind, .5 if b % 4 else .62)
        # Gayageum: low drone on the beat, a sung line with deep string vibrato above it.
        for b in range(0, count, 2):
            tape.add('gayageum', t0+b*beat,
                     string(degree(scale, -5 if b % 4 == 0 else -2), beat*2.2, rng, bright=.4,
                            ring=2.6, pick=.25, soft=.5, click=.1), .5, -.12, .2)
        line = melody(rng, count*3, low=0, high=9, start=(3, 5, 4, 3)[s % 4], end=0 if final else (3, 5)[s % 2],
                      lengths=(3, 2, 1, 3, 1, 2), arch=2.5, rest=1 if final else 2)
        for d, at, hold in line:
            dur = max(.5, hold*third*1.5)
            t = np.arange(int(dur*SR))/SR
            wide = 55 if d % 5 in (2, 4) else 22  # the pressed tones shake more
            shake = wide*np.sin(TAU*(5.6-1.1*t/dur)*t)*np.clip((t-.12)/.25, 0, 1)*np.exp(-t/1.4)
            if d % 5 == 2 and hold >= 2:
                shake -= 110*np.exp(-t/.05)     # slide up into the tone
            tape.add('gayageum', t0+at*third,
                     string(degree(scale, d), dur, rng, bright=.5, ring=1.9, pick=.22, soft=.5,
                            cents=shake, click=.12), .66, .1, .22)
        if s or len(phrases) == 1:
            # Daegeum enters after the first change, with its reedy membrane buzz.
            song = melody(rng, count, low=4, high=11, start=(7, 8, 9)[s % 3], end=5 if final else 7,
                          lengths=(3, 2, 2, 1, 3), arch=2.5, rest=.25 if final else 1)
            for i, (d, at, hold) in enumerate(song):
                tape.add('daegeum', t0+at*beat,
                         wind(degree(scale, d), hold*beat*.97, rng, breath=.18, attack=.12,
                              scoop=-120 if i == 0 else -40, vib=(4.2, 34, .25), buzz=.12,
                              partials=(1, .5, .22, .1, .05), fall=-40 if i == len(song)-1 else 0), .25, -.25, .36)
        if s:
            for k in range(6):                  # gayageum run up to the change
                tape.add('gayageum', t0-.4+k*.066,
                         string(degree(scale, k), .9, rng, bright=.6, ring=1.4, soft=.5), .16+.02*k, .15, .25)
            janggu(t0, 'deong', 1.1)
            tape.add('gong', t0, metal(degree(scale, -10), 4.0, rng, ratios=(1, 2.0, 2.92, 4.1),
                                       amps=(1, .5, .22, .1), rings=(3.2, 1.8, .8, .4), beat=1.6, attack=.02,
                                       click=.05), .22, .05, .3)
            tape.add('gayageum', t0, string(degree(scale, -10), 4.0, rng, bright=.4, ring=3.8, soft=.5), .42, -.1, .22)


def southeast_asia(tape, plan, rng):
    """Bronze metallophones and gongs in a five-tone tuning near slendro, with a bamboo flute."""
    scale = [293.0*2**(c/1200) for c in (0, 231, 474, 717, 955)]
    octave = 1206.0                              # bronze ensembles stretch their octaves

    def bar(d, dur, **kw):
        return metal(degree(scale, d, octave), dur, rng, **kw)

    phrases = sections(plan['seconds'], plan['accents'], 60/92)
    for s, (t0, beat, count) in enumerate(phrases):
        final = s == len(phrases)-1
        # Core melody: one bar tone per beat, settling on the home tone before each gong.
        core, d = [], int(rng.integers(1, 4))
        for b in range(count):
            left = count-1-b
            if left == 0:
                d = 0 if final or s % 2 == 0 else 3
            elif left <= 2:
                d = d+(-1 if d > (0 if final else 1) else 1)
            else:
                d = int(np.clip(d+int(rng.choice([-2, -1, -1, 1, 1, 2])), -1, 6))
            core.append(d)
        for b, d in enumerate(core):
            t = t0+b*beat
            tape.add('metallophone', t, bar(d, beat*1.05, rings=(1.3, .6, .25, .1), beat=3.2), .4, -.15, .2)
            ahead = core[b+1] if b+1 < count else core[0]
            for k in range(2):                   # small high bars double each tone
                tape.add('metallophone', t+k*beat/2,
                         bar((d if k == 0 else ahead)+5, beat*.5, rings=(.5, .25, .12, .06), beat=5.5), .2, .3, .2)
            if s and b % 2 == 0:                 # kettle gongs answer off the beat
                for k in (1, 3):
                    tape.add('gong', t+k*beat/4,
                             bar(d+(0 if k == 1 else 5), beat*.5, ratios=(1, 2.0, 3.0, 4.2),
                                 amps=(1, .5, .22, .08), rings=(.55, .3, .15, .08), click=.2), .11, .05, .2)
            if b % 4 == 3 and b != count-1:      # pot gong marks the end of each group of four
                tape.add('gong', t, bar(d, 2.2, ratios=(1, 2.0, 3.01, 4.2), amps=(1, .55, .2, .1),
                                        rings=(1.8, 1.0, .5, .25), click=.06), .2, .2, .3)
            if b % 4 == 1:                       # hanging gong, an octave under the melody
                tape.add('gong', t, metal(degree(scale, d-5, octave)/2, 2.6, rng, ratios=(1, 2.0, 2.9, 4.0),
                                          amps=(1, .4, .15, .06), rings=(2.2, 1.2, .5, .2), beat=1.2,
                                          attack=.01, click=.03), .13, -.05, .3)
            # Hand drum: low palm on the beat, a light slap between.
            tape.add('drum', t, drum(96, 140, .3, rng, ring=.12, snap=.25, band=(120, 900), drop=40),
                     .14 if b % 2 else .2, .1, .12)
            if b % 2:
                tape.add('drum', t+beat/2, drum(310, 420, .12, rng, ring=.035, snap=1.0, band=(1200, 5500), drop=70),
                         .09, .1, .12)
        # Bamboo flute: a free line with a grace tone before each long tone.
        if s or len(phrases) == 1:
            song = melody(rng, count, low=5, high=12, start=(8, 7, 9)[s % 3], end=5 if final else 7,
                          lengths=(2, 3, 1, 2, 2), arch=3.0, rest=.25 if final else 1)
            for i, (d, at, hold) in enumerate(song):
                dur = hold*beat*.95
                t = np.arange(int(dur*SR))/SR
                grace = 1200*np.log2(degree(scale, d+1, octave)/degree(scale, d, octave))*(t < .07)
                tape.add('flute', t0+at*beat,
                         wind(degree(scale, d, octave), dur, rng, breath=.34, attack=.05, scoop=-25,
                              vib=(6.0, 10, .2), partials=(1, .22, .07), cents=grace,
                              fall=-30 if i == len(song)-1 else 0), .36, -.3, .38)
        if s:
            # Material change: the great gong, with a rolled chord on the bars.
            tape.add('gong', t0, metal(58.0, 6.5, rng, ratios=(1, 1.52, 2.0, 2.74, 3.76),
                                       amps=(1, .3, .45, .18, .1), rings=(4.5, 3.0, 2.4, 1.2, .7), beat=1.8,
                                       attack=.012, click=.05), .5, 0, .32)
            for k, d in enumerate((0, 2, 3, 5, 7)):
                tape.add('metallophone', t0-.24+k*.06, bar(d, 2.5, beat=4.0), .2+.03*k, .25, .3)
        else:
            tape.add('gong', t0, metal(116.0, 3.5, rng, ratios=(1, 2.0, 2.9, 4.0), amps=(1, .4, .15, .06),
                                       rings=(2.6, 1.4, .6, .3), beat=1.4, attack=.015, click=.03), .18, 0, .3)


REGIONS = {'Japan': japan, 'Korea': korea, 'Southeast Asia': southeast_asia}
NOTES = {
    'Japan': 'Koto and shakuhachi with taiko, shime-daiko and suzu bells. D miyako-bushi scale.',
    'Korea': 'Gayageum and daegeum over a janggu cycle in triple time, with a jing gong. E-flat pyeongjo mode.',
    'Southeast Asia': 'Bronze metallophones, kettle gongs and a great gong in a five-tone tuning near slendro, '
                      'with a bamboo flute and hand drum.',
}


def compose(region, seconds, accents, seed, cues=(), cue_gain=.16):
    """Return (stereo float array, report). accents and cues are times in seconds."""
    if region not in REGIONS:
        raise ValueError('No regional score for this region.')
    rng = np.random.default_rng(zlib.crc32(region.encode())+int(seed))
    tape = Tape(seconds, int(seed))
    plan = dict(seconds=float(seconds), accents=[float(a) for a in accents])
    REGIONS[region](tape, plan, rng)
    for t, sound in cues:
        tape.add('cue', float(t), cue(sound, rng), cue_gain, .15, .25)
    mix, levels = master(tape.render())
    energy = sum(tape.parts.values()) or 1.0
    report = dict(kind='regional', region=region, instruments=NOTES[region], seconds=round(seconds, 4),
                  accents=[round(float(a), 4) for a in sorted(accents)], seed=int(seed),
                  parts={k: round(v/energy, 4) for k, v in sorted(tape.parts.items())},
                  source='Synthesised by this skill. No samples, recordings or existing melodies.',
                  loop='Every tail wraps to the start.', **levels)
    return mix, report


def write_wav(path, stereo):
    pcm = (np.clip(stereo, -1, 1)*32767).astype('<i2')
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((2, 2, SR, 0, 'NONE', 'NONE'))
        audio.writeframes(pcm.tobytes())


def measure(path):
    """Integrated loudness and true peak as ffmpeg reports them."""
    log = sp.run(['ffmpeg', '-nostdin', '-hide_banner', '-i', str(path), '-map', '0:a:0',
                  '-af', 'loudnorm=print_format=json', '-f', 'null', '-'],
                 capture_output=True, text=True, check=True).stderr
    data = json.loads(log[log.rindex('{'):log.rindex('}')+1])
    return dict(lufs=float(data['input_i']), true_peak_dbfs=float(data['input_tp']))


def conform(source, seconds, dest, require):
    """Fit the user's own music to the film: check the length, then set loudness and peak."""
    try:
        info = json.loads(sp.check_output(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                                           'stream=duration:format=duration', '-of', 'json', str(source)]))
        length = float(info['streams'][0].get('duration') or info['format']['duration'])
    except (sp.CalledProcessError, KeyError, IndexError, ValueError):
        require(False, 'The music file has no readable audio track.')
    require(length+.05 >= seconds, f'The music file runs {length:.2f} s and the film runs {seconds:.2f} s. '
            'Give a file at least as long as the film, or set music to auto.')
    before = measure(source)
    require(before['lufs'] > -50, 'The music file is almost silent.')
    gain = TARGET_LUFS-before['lufs']
    gain = min(gain, PEAK_DBFS-before['true_peak_dbfs'])   # never push the peak past the ceiling
    out = max(.02, min(.5, seconds/8))
    sp.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(source), '-map', '0:a:0', '-t', f'{seconds:.6f}',
            '-af', f'volume={gain:.2f}dB,afade=t=in:d=0.02,afade=t=out:st={seconds-out:.4f}:d={out:.4f},'
                   f'apad=whole_dur={seconds:.6f}',
            '-ar', str(SR), '-ac', '2', '-c:a', 'pcm_s16le', str(dest)], check=True)
    after = measure(dest)
    return dict(kind='file', seconds=round(seconds, 4), source_seconds=round(length, 2), gain_db=round(gain, 2),
                source_lufs=before['lufs'], source_true_peak_dbfs=before['true_peak_dbfs'],
                note=None if abs(after['lufs']-TARGET_LUFS) <= 1.5 else
                'The file could not reach the loudness target without clipping. It was left quieter.', **after)
