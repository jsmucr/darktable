# session 24: isolated specks relative to the surrounding grain, on the
# region tiles specks2.py cut (<workdir>/tiles/<variant>_<region>.png)
#
#   python3 specks_tail.py <workdir> <resultdir>
#
# specks2.py's count (more than 10% of the mean off the 5x5 median) is a
# grain count at ISO 20000: ordinary grain exceeds it. Here, per region on
# 16-bit luminance (ImageMagick -colorspace gray):
#   r      pixel minus its 5x5 median
#   sigma  1.4826 * median(|r|): the grain level, robust to the outliers
#   bright, dark  local extrema of r (strict max / min of their 3x3) with
#          r > K sigma / r < -K sigma, i.e. one count per speck, not per
#          pixel; Gaussian grain gives about 0 at K = 5
#   sigma is reported too (x1000 of the mean), so a variant that lowers
#   the grain and keeps its outliers shows as more specks against less
#   grain
# Output: <resultdir>/tail.json and tail.txt.
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import specks2  # noqa: E402

K = 5.0


def gray(path):
    out = subprocess.run(['convert', '-quiet', path, '-strip', '-colorspace',
                          'gray', '-depth', '16', 'pgm:-'], capture_output=True,
                         check=True).stdout
    # P5 header: magic, width, height, maxval, then big-endian 16-bit data
    parts = out.split(maxsplit=4)
    w, h, maxval = int(parts[1]), int(parts[2]), int(parts[3])
    data = parts[4]
    assert maxval == 65535 and len(data) == 2 * w * h, (path, maxval)
    v = [(data[2 * i] << 8 | data[2 * i + 1]) / 65535.0 for i in range(w * h)]
    return v, w, h


def median5(v, w, h):
    m = [0.0] * (w * h)
    for y in range(2, h - 2):
        for x in range(2, w - 2):
            win = sorted(v[(y + dy) * w + x + dx]
                         for dy in range(-2, 3) for dx in range(-2, 3))
            m[y * w + x] = win[12]
    return m


def tail(path):
    v, w, h = gray(path)
    med = median5(v, w, h)
    mean = sum(v) / len(v)
    inner = [(y, x) for y in range(3, h - 3) for x in range(3, w - 3)]
    r = [0.0] * (w * h)
    for y, x in inner:
        r[y * w + x] = v[y * w + x] - med[y * w + x]
    absr = sorted(abs(r[y * w + x]) for y, x in inner)
    sigma = 1.4826 * absr[len(absr) // 2]
    bright = dark = 0
    for y, x in inner:
        c = r[y * w + x]
        if abs(c) <= K * sigma:
            continue
        nb = [r[(y + dy) * w + x + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)
              if dy or dx]
        if c > 0 and c > max(nb):
            bright += 1
        elif c < 0 and c < min(nb):
            dark += 1
    return {'bright': bright, 'dark': dark, 'sigma': 1000 * sigma / mean}


def main():
    work, result = sys.argv[1:3]
    tiles = os.path.join(work, 'tiles')
    names = ['jpeg'] + list(specks2.VARIANTS)
    res = {}
    for name in names:
        if not os.path.exists(os.path.join(tiles, f'{name}_wall.png')):
            continue
        res[name] = {reg: tail(os.path.join(tiles, f'{name}_{reg}.png'))
                     for reg in specks2.REGIONS}
        print(name, res[name]['wall'], flush=True)
    json.dump(res, open(os.path.join(result, 'tail.json'), 'w'), indent=1)
    lines = [f'{"variant":18} ' + ' '.join(f'{r + " b/d (sigma)":>20}'
                                            for r in specks2.REGIONS)]
    for name, s in res.items():
        lines.append(f'{name:18} ' + ' '.join(
            f'{s[r]["bright"]:>5}/{s[r]["dark"]:<5}({s[r]["sigma"]:5.1f})'
            .rjust(20) for r in specks2.REGIONS))
    lines.append('')
    lines.append(f'b/d: specks (3x3 extrema beyond {K:g} sigma of the 5x5 '
                 'median residual) per 360x260 region; sigma: that grain '
                 'level x1000 of the region mean')
    open(os.path.join(result, 'tail.txt'), 'w').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
