# Image for the denoise (profiled) discussion (issue #23265): the chroma
# texture that per-channel transform exponents ("whitebalance-adaptive
# transform") put on a gray surface, against one exponent for all channels.
# A plain side by side shows no difference, so the 1-16 px band of the Lab
# a and b channels is shown as colour at constant L = 60, amplified.
#
#   python3 chromaviz.py <tiledir> <outdir> [--survey | --rock-grid]
#
# <tiledir> holds <version>_<tile>.png (16-bit sRGB crops: none, ship, eq
# versions of rock, wall and tex_0; session 17's wbx3p/Panasonic_DC_G9).
# <outdir> gets chromaviz_full.jpg, chromaviz_rock.jpg and numbers.txt.
# --rock-grid makes only chromaviz_rock_grid.jpg (issue comment figure: rock,
# 2x3 grid at 2x, own gain 48 for the difference panel, plain title and a
# caption line below) and prints the clipped fraction of the difference panel
# and corr(ship-eq a band, ship L band), same for b. Needs no metrics.json.
# --survey only prints the clipped fraction of the as-shipped rock chroma
# panel for a few gains, to pick CHROMA_GAIN.
#
# Bands are as rpu_wbexp.texture_lock: ImageMagick Lab channel, blurred 0x1
# minus blurred 0x16, + 0.5 (IM6 Lab: a_norm = 0.5 + a/255, L_norm = L/100).
# Display: Lab image with L = 60, a = 0.5 + G * band_a, b = 0.5 + G * band_b,
# converted to sRGB; luma texture is gray 0.5 + GL * band_L. The same G and
# GL are used for every tile and version.
import array
import json
import math
import os
import subprocess
import sys

CHROMA_GAIN = 16     # chosen with --survey: rock ship clipped 0.32 %
LUMA_GAIN = 3       # rock band L 99.5th percentile 0.13, feathers 0.195
TILES = [('rock', 'rock (gray rock)'), ('wall', 'wall (flat dark wall)'),
         ('tex_0', 'feathers')]
TITLE = ('P1378616 (Panasonic DC-G9, ISO 20000), denoise (profiled) wavelets '
         'Y0U0V0, module defaults, strength 3; one exponent = same exponent '
         'for R, G, B, everything else unchanged')
W, H = 360, 260
FONT = 'DejaVu-Sans'


def run(cmd, data=None):
    return subprocess.run(cmd, input=data, capture_output=True,
                          check=True).stdout


def samples(raw):
    v = array.array('H', raw)
    if sys.byteorder != 'little':
        v.byteswap()
    return v


def band(path, ch):
    # as rpu_wbexp._band: normalized samples, 0 = no texture
    raw = run(['convert', '-quiet', path, '-colorspace', 'Lab', '-channel',
               ch, '-separate', '+channel', '-blur', '0x1', '(', '+clone',
               '-blur', '0x16', ')', '-compose', 'mathematics', '-define',
               'compose:args=0,1,-1,0.5', '-composite', '-depth', '16',
               '-endian', 'LSB', 'gray:-'])
    return [(x - 32768) / 65535 for x in samples(raw)]


def pack(values):
    # normalized floats -> 16-bit little endian bytes, clamped to 0..1
    v = array.array('H', (min(65535, max(0, round(x * 65535)))
                          for x in values))
    if sys.byteorder != 'little':
        v.byteswap()
    return v.tobytes()


def lab_to_png(L, a, b, out):
    # interleave as "RGB", then reinterpret the data as Lab (IM6 encoding)
    inter = []
    for p, q, r in zip(L, a, b):
        inter += (p, q, r)
    run(['convert', '-size', f'{W}x{H}', '-depth', '16', '-endian', 'LSB',
         'rgb:-', '-set', 'colorspace', 'Lab', '-colorspace', 'sRGB',
         '-depth', '16', out], pack(inter))
    raw = run(['convert', '-quiet', out, '-depth', '16', '-endian', 'LSB',
               'rgb:-'])
    v = samples(raw)
    n = len(v) // 3
    clipped = sum(1 for k in range(n)
                  if any(v[3 * k + c] in (0, 65535) for c in range(3)))
    return clipped / n


def gray_to_png(values, out):
    run(['convert', '-size', f'{W}x{H}', '-depth', '16', '-endian', 'LSB',
         'gray:-', '-depth', '16', out], pack(values))


def stats(x, y):
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    return sum((p - mx) * (q - my) for p, q in zip(x, y)) / n


def texture_lock(L, a, b):
    # as rpu_wbexp.texture_lock, in its units (normalized * 100)
    vl, va, vb = stats(L, L), stats(a, a), stats(b, b)
    ca = stats(L, a) / math.sqrt(vl * va) if vl * va > 0 else 0.0
    cb = stats(L, b) / math.sqrt(vl * vb) if vl * vb > 0 else 0.0
    return {'sd_L': 100 * math.sqrt(vl), 'sd_a': 100 * math.sqrt(va),
            'sd_b': 100 * math.sqrt(vb), 'corr_a': ca, 'corr_b': cb,
            'band_chroma': 100 * math.sqrt(va + vb),
            'locked': 100 * math.sqrt(ca * ca * va + cb * cb * vb)}


def percentile(values, q):
    s = sorted(abs(x) for x in values)
    return s[min(len(s) - 1, int(q * len(s)))]


def label(text, size, width, out):
    run(['convert', '-background', 'white', '-fill', 'black', '-font', FONT,
         '-pointsize', str(size), '-gravity', 'West', '-size',
         f'{width}x{int(size * 1.9)}', f'label:{text}', out])


def panel(png, cap, scale, size, out):
    # image upscaled with point sampling, caption above it
    w = W * scale
    cap_png = out + '.cap.png'
    label(cap, size, w, cap_png)
    run(['convert', cap_png, '(', png, '-filter', 'point', '-resize',
         f'{scale * 100}%', ')', '-append', out])
    os.remove(cap_png)


def montage(rows, scale, size, title, out, work):
    # rows: [(row label, [(png, caption) x 6])]
    row_pngs = []
    for k, (rl, cells) in enumerate(rows):
        cols = []
        for j, (png, cap) in enumerate(cells):
            p = os.path.join(work, f'p{scale}_{k}_{j}.png')
            panel(png, cap, scale, size, p)
            cols.append(p)
        gutter = os.path.join(work, f'g{scale}_{k}.png')
        run(['convert', '-background', 'white', '-fill', 'black', '-font',
             FONT, '-pointsize', str(size), '-gravity', 'Center', '-size',
             f'{H * scale}x{int(size * 2.2)}', f'label:{rl}', '-rotate',
             '-90', '-gravity', 'South', '-background', 'white',
             '-extent', f'{int(size * 2.2)}x{H * scale + int(size * 1.9)}',
             gutter])
        r = os.path.join(work, f'r{scale}_{k}.png')
        run(['convert', gutter] + cols + ['-background', 'white',
             '-splice', '0x0', '+append', r])
        row_pngs.append(r)
    t = os.path.join(work, f't{scale}.png')
    total = run(['identify', '-format', '%w', row_pngs[0]]).decode()
    label(title, size, int(total), t)
    run(['convert', t] + row_pngs + ['-background', 'white', '-append',
                                      '-quality', '95', out])


GRID_TITLE = ('P1378616 (G9, ISO 20000), gray rock, denoise (profiled) '
              'Y0U0V0 at strength 3')
GRID_CAPTION = ('corr(chroma a band, luma band): 0.58 as shipped, 0.29 one '
                'exponent; texture-locked chroma 0.24 -> 0.13')
DIFF_GAIN = 48


def corr(x, y):
    return stats(x, y) / math.sqrt(stats(x, x) * stats(y, y))


def rock_grid(tiledir, outdir):
    work = os.path.join(os.path.dirname(os.path.abspath(tiledir)),
                        'chromaviz_work')
    os.makedirs(work, exist_ok=True)
    G, GL, GD, size, scale = CHROMA_GAIN, LUMA_GAIN, DIFF_GAIN, 18, 2
    path = lambda v: os.path.join(tiledir, f'{v}_rock.png')
    (Ls, sa, sb), (_, ea, eb) = ([band(path(v), ch) for ch in 'RGB']
                                 for v in ('ship', 'eq'))
    chroma = {}
    for v, a, b in (('ship', sa, sb), ('eq', ea, eb)):
        chroma[v] = os.path.join(work, f'g_chroma_{v}.png')
        lab_to_png([0.6] * len(a), [0.5 + G * x for x in a],
                   [0.5 + G * x for x in b], chroma[v])
    lum = os.path.join(work, 'g_luma.png')
    gray_to_png([0.5 + GL * x for x in Ls], lum)
    da = [p - q for p, q in zip(sa, ea)]
    db = [p - q for p, q in zip(sb, eb)]
    dif = os.path.join(work, 'g_diff.png')
    dclip = lab_to_png([0.6] * len(da), [0.5 + GD * x for x in da],
                       [0.5 + GD * x for x in db], dif)
    cells = [(path('ship'), 'image, as shipped'),
             (path('eq'), 'image, one exponent'),
             (lum, f'luma texture (1-16 px band) x{GL}'),
             (chroma['ship'], f'chroma texture x{G}, as shipped'),
             (chroma['eq'], f'chroma texture x{G}, one exponent'),
             (dif, f'chroma difference (shipped - one exponent) x{GD}')]
    rows = []
    for k in range(2):
        cols = []
        for j in range(3):
            p = os.path.join(work, f'gp_{k}_{j}.png')
            panel(*cells[3 * k + j], scale, size, p)
            cols.append(p)
        r = os.path.join(work, f'gr_{k}.png')
        run(['convert'] + cols + ['-background', 'white', '+append', r])
        rows.append(r)
    total = int(run(['identify', '-format', '%w', rows[0]]).decode())
    t, c = os.path.join(work, 'gt.png'), os.path.join(work, 'gc.png')
    label(GRID_TITLE, size, total, t)
    label(GRID_CAPTION, size, total, c)
    out = os.path.join(outdir, 'chromaviz_rock_grid.jpg')
    run(['convert', t] + rows + [c, '-background', 'white', '-append',
                                 '-quality', '95', out])
    print(f'diff panel (gain {GD}) clipped fraction {dclip:.4%}')
    print(f'corr(ship-eq a band, ship L band) = {corr(da, Ls):.4f}')
    print(f'corr(ship-eq b band, ship L band) = {corr(db, Ls):.4f}')
    print(f'sd diff a {100 * math.sqrt(stats(da, da)):.4f}, '
          f'b {100 * math.sqrt(stats(db, db)):.4f} (normalized x100)')
    print(out)


def main():
    if '--rock-grid' in sys.argv:
        rock_grid(sys.argv[1], sys.argv[2])
        return
    tiledir, outdir = sys.argv[1], sys.argv[2]
    survey = '--survey' in sys.argv
    work = os.path.join(os.path.dirname(os.path.abspath(tiledir)),
                        'chromaviz_work')
    os.makedirs(work, exist_ok=True)
    os.makedirs(outdir, exist_ok=True)
    path = lambda v, t: os.path.join(tiledir, f'{v}_{t}.png')

    bands = {}
    for t, _ in TILES:
        for v in ('ship', 'eq'):
            bands[v, t] = [band(path(v, t), ch) for ch in 'RGB']

    if survey:
        L, a, b = bands['ship', 'rock']
        print('luma band |x| 99th/99.5th/99.9th percentile (rock, ship):',
              [round(percentile(L, q), 5) for q in (.99, .995, .999)])
        for g in (4, 6, 8, 10, 12, 16, 20, 24):
            clip = lab_to_png([0.6] * len(a), [0.5 + g * x for x in a],
                              [0.5 + g * x for x in b],
                              os.path.join(work, 'survey.png'))
            print(f'G={g}: clipped fraction {clip:.4%}')
        return

    G, GL = CHROMA_GAIN, LUMA_GAIN
    lines = [f'chroma gain G = {G} (a, b displayed at L = 60 as '
             f'0.5 + G * band), luma gain GL = {GL} (gray 0.5 + GL * band)',
             'units: sd_*, band_chroma, locked as rpu_wbexp (normalized Lab '
             'x 100; Lab a/b units = x 2.55, L units = x 1)', '']
    rows = []
    for t, name in TILES:
        panels = {}
        for v in ('ship', 'eq'):
            L, a, b = bands[v, t]
            n = len(L)
            out = os.path.join(work, f'chroma_{v}_{t}.png')
            clip = lab_to_png([0.6] * n, [0.5 + G * x for x in a],
                              [0.5 + G * x for x in b], out)
            panels[v] = out
            st = texture_lock(L, a, b)
            lines.append(f'{t:6s} {v:5s} ' + ' '.join(
                f'{k}={st[k]:.4f}' for k in ('sd_L', 'sd_a', 'sd_b',
                                              'corr_a', 'corr_b',
                                              'band_chroma', 'locked'))
                         + f'  chroma panel clipped {clip:.3%}')
        La = bands['ship', t][0]
        lum = os.path.join(work, f'luma_{t}.png')
        gray_to_png([0.5 + GL * x for x in La], lum)
        lclip = sum(1 for x in La if abs(GL * x) > 0.5) / len(La)
        (_, sa, sb), (_, ea, eb) = bands['ship', t], bands['eq', t]
        dif = os.path.join(work, f'diff_{t}.png')
        dclip = lab_to_png([0.6] * len(sa),
                           [0.5 + G * (p - q) for p, q in zip(sa, ea)],
                           [0.5 + G * (p - q) for p, q in zip(sb, eb)], dif)
        da = [p - q for p, q in zip(sa, ea)]
        db = [p - q for p, q in zip(sb, eb)]
        lines.append(f'{t:6s} diff  sd_a={100 * math.sqrt(stats(da, da)):.4f}'
                     f' sd_b={100 * math.sqrt(stats(db, db)):.4f}'
                     f'  diff panel clipped {dclip:.3%};'
                     f' luma panel clipped {lclip:.3%}')
        lines.append('')
        rows.append((name, [
            (path('ship', t), 'image, as shipped'),
            (path('eq', t), 'image, one exponent'),
            (lum, f'luma texture x{GL}'),
            (panels['ship'], f'chroma texture x{G}, as shipped'),
            (panels['eq'], f'chroma texture x{G}, one exponent'),
            (dif, f'chroma difference x{G} (shipped - one exp.)')]))

    # session 17's numbers, for reference
    ref = json.load(open(os.path.join(tiledir, 'metrics.json')))['stats']
    lines.append('session 17 metrics.json (locked, band_chroma):')
    for t, _ in TILES:
        for v in ('ship', 'eq'):
            r = ref[v][t]
            lines.append(f'{t:6s} {v:5s} locked={r["locked"]:.4f} '
                         f'band_chroma={r["band_chroma"]:.4f} '
                         f'corr_a={r["corr_a"]:.4f} corr_b={r["corr_b"]:.4f}')
    open(os.path.join(outdir, 'numbers.txt'), 'w').write('\n'.join(lines)
                                                         + '\n')
    montage(rows, 2, 16, TITLE, os.path.join(outdir, 'chromaviz_full.jpg'),
            work)
    montage(rows[:1], 3, 22, TITLE, os.path.join(outdir, 'chromaviz_rock.jpg'),
            work)


if __name__ == '__main__':
    main()
