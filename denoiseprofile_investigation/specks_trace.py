# session 24: trace bright and dark specks through the buffers that the
# instrumented module dumps (instrumentation.patch, DT_DN_DUMP/DT_DN_CROP)
#
#   python3 specks_trace.py <dumpdir> <stderr log> [step]
#
# a speck is a module-output pixel whose luminance is a strict 3x3 extremum
# of (lum - its 5x5 median) and differs from that median by more than step
# (default 0.2) times the crop's mean luminance, as in session 24's counts.
# Controls: every 7th pixel of the crop, whatever it is.
# For each, in Y0 (channel 0 of the transformed, detail and residue
# buffers), with sign flipped for dark specks so that "toward the speck" is
# positive:
#   in_z     input luminance minus its 5x5 median, over the robust (MAD)
#            sigma of that residual across the crop
#   tr_z     the same for transformed Y0, which the fix makes unit variance
#   c_s/t_s  detail coefficient at scale s over that scale's threshold
#            (printed by the module); |c| > t survives soft thresholding,
#            shrunk by t
#   kept_s   the surviving amount, (|c| - t)+ with the sign toward the
#            speck, summed over scales: what the wavelets put back
#   res_z    residue Y0 minus its 5x5 median, over the robust sigma of that
#            residual: the part that never reached a threshold
# Output: a table per group (bright specks, dark specks, controls) of the
# medians and of the share with in_z > 3, 4, 5, plus the first specks.
import re
import statistics as st
import sys

from pfm import crop

d, log = sys.argv[1], sys.argv[2]
step = float(sys.argv[3]) if len(sys.argv) > 3 else 0.2


def load(name):
    f = open(f'{d}/{name}.pfm', 'rb')
    f.readline()
    w, h = map(int, f.readline().split())
    f.close()
    return crop(f'{d}/{name}.pfm', 0, 0, w, h)


def lum(p):
    return 0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2]


def plane(img, f):
    return [[f(p) for p in row] for row in img]


thrs = {}
for line in open(log, errors='replace'):
    m = re.search(r'\[inv\] scale (\d+) .* thrs (\S+) (\S+) (\S+)', line)
    if m:
        thrs[int(m.group(1))] = float(m.group(2))
scales = sorted(thrs)

out = plane(load('output'), lum)
inp = plane(load('input'), lum)
tr = plane(load('transformed'), lambda p: p[0])
res = plane(load('residue'), lambda p: p[0])
det = {s: plane(load(f'detail_{s}'), lambda p: p[0]) for s in scales}
H, W = len(out), len(out[0])
B = 3  # border kept clear of the 5x5 median and the 3x3 test


def med5(img, x, y):
    return st.median(img[y + j][x + i] for j in range(-2, 3)
                     for i in range(-2, 3))


def resid(img):
    r = [[0.0] * W for _ in range(H)]
    for y in range(B, H - B):
        for x in range(B, W - B):
            r[y][x] = img[y][x] - med5(img, x, y)
    return r


def mad(r):
    v = [r[y][x] for y in range(B, H - B, 2) for x in range(B, W - B, 2)]
    m = st.median(v)
    return 1.4826 * st.median(abs(a - m) for a in v)


r_out, r_in, r_tr, r_res = resid(out), resid(inp), resid(tr), resid(res)
s_in, s_tr, s_res = mad(r_in), mad(r_tr), mad(r_res)
mean = sum(map(sum, out)) / (W * H)

bright, dark = [], []
for y in range(B, H - B):
    for x in range(B, W - B):
        c = r_out[y][x]
        if abs(c) <= step * mean:
            continue
        nb = [r_out[y + j][x + i] for j in (-1, 0, 1) for i in (-1, 0, 1)
              if i or j]
        if c > 0 and c > max(nb):
            bright.append((x, y))
        elif c < 0 and c < min(nb):
            dark.append((x, y))
controls = [(x, y) for y in range(B, H - B, 7) for x in range(B, W - B, 7)]


def row(x, y, sign):
    r = {'in_z': sign * r_in[y][x] / s_in, 'tr_z': sign * r_tr[y][x] / s_tr,
         'res_z': sign * r_res[y][x] / s_res}
    kept = 0.0
    for s in scales:
        c = sign * det[s][y][x]
        r[f'c{s}'] = c / thrs[s]
        kept += (abs(c) - thrs[s] if abs(c) > thrs[s] else 0.0) * \
            (1 if c > 0 else -1)
    r['kept'] = kept
    return r


def summary(name, pts, sign):
    rows = [row(x, y, sign(x, y)) for x, y in pts]
    if not rows:
        print(f'{name}: none')
        return rows
    keys = ['in_z', 'tr_z'] + [f'c{s}' for s in scales[:4]] + ['kept',
                                                               'res_z']
    meds = '  '.join(f'{k} {st.median(r[k] for r in rows):6.2f}'
                     for k in keys)
    share = '  '.join(f'in_z>{k}: {sum(r["in_z"] > k for r in rows) / len(rows):5.1%}'
                      for k in (3, 4, 5))
    surv = '  '.join(f'|c{s}|>t: {sum(abs(r[f"c{s}"]) > 1 for r in rows) / len(rows):5.1%}'
                     for s in scales[:4])
    print(f'{name} ({len(rows)}): medians {meds}')
    print(f'    {share}')
    print(f'    {surv}')
    return rows


print(f'crop {W}x{H}, step {step:g} x mean {mean:.4g}; thresholds '
      + ' '.join(f's{s} {thrs[s]:.3g}' for s in scales))
print(f'robust sigma: input lum {s_in:.4g}, transformed Y0 {s_tr:.3f},'
      f' residue Y0 {s_res:.3f}')
br = summary('bright specks', bright, lambda x, y: 1)
dr = summary('dark specks', dark, lambda x, y: -1)
summary('controls, sign of their output residual', controls,
        lambda x, y: 1 if r_out[y][x] >= 0 else -1)
print('first specks (sign toward the speck):')
for name, pts, sg in (('bright', bright, 1), ('dark', dark, -1)):
    for x, y in pts[:8]:
        r = row(x, y, sg)
        print(f'  {name:6} {x:3d} {y:3d}  ' + '  '.join(
            f'{k} {v:6.2f}' for k, v in r.items()))
