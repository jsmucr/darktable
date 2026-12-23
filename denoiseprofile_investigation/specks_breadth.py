# session 25: is the finest band's luma threshold below the noise on other
# cameras and ISOs, as on P1378616 (session 24)?
#
#   python3 specks_breadth.py <workdir> <resultdir> [name]...
#
# Build: an instrumented build of the PR branch (instrumentation.patch plus
# the "center w h" crop of instrumentation_center.patch), default
# /home/smuj/git/darktable-specks/build (INSTR_BUILD overrides).
# Images: the 15 raw.pixls.us samples of sessions 16-17
# (/c/temp/denoise/rpu/raw, ISO from picked.json) and the user's G9 files
# in /c/temp/denoise/workflow (ISO 200-25600, raw only, not their history),
# and P1378616 with the user's demosaic entry and its parts (G9_P1378616_*).
# Each is rendered once with darktable's defaults (auto-applied workflow,
# capture sharpening off as shipped) plus one denoise (profiled) entry at
# the module's defaults as params v13 with the fix flag on, CPU, with the
# Y0U0V0 buffers of a centered 1536x1024 crop dumped.
# Per image and scale s = 0..3, from the detail bands' Y0, U0, V0:
#   the crop is split into 64x64 blocks; per block the robust sigma
#   (1.4826 MAD) of each channel; "flat" is the median over the quarter
#   of blocks with the lowest Y0 sigma at scale 1 (texture raises it; the
#   transform makes noise level-independent if the profile fits), "all"
#   the median over all blocks
#   model  sigma_band = varf^s, what the module assumes
#   thr    the Y0 threshold the module printed for that scale
#   flat Y0 sigma / model, thr / flat Y0 sigma, and the share of flat-
#   block scale-0 coefficients beyond the threshold
# P1378616's wall crop (session 24) gave 3.14x at scale 0, 1.96x at 1,
# thr/sigma 0.74 at 0 and 1.76 at 1.
# Output: <resultdir>/breadth.json, breadth.txt. Dumps are deleted after
# each image; finished images are skipped on rerun.
import array
import json
import os
import re
import statistics as st
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rpu_cswf  # noqa: E402
import rpu_wbexp  # noqa: E402
import rpu_y0  # noqa: E402
import y0fix  # noqa: E402

BUILD = os.environ.get('INSTR_BUILD', '/home/smuj/git/darktable-specks/build')
CLI = os.path.join(BUILD, 'bin', 'darktable-cli')
RPU = '/c/temp/denoise/rpu'
WF = '/c/temp/denoise/workflow'
CW, CH, BLK = 1536, 1024, 64
SCALES = 4
VARF = (2 + 2 * 16 + 36) ** 0.5 / 16


def images():
    picked = json.load(open(os.path.join(RPU, 'picked.json')))
    by_tag = {re.sub(r'\W+', '_', f"{r['make']}_{r['model']}"): r
              for r in picked}
    out = {}
    for f in sorted(os.listdir(os.path.join(RPU, 'raw'))):
        tag = os.path.splitext(f)[0]
        r = by_tag.get(tag)
        if r is None:
            # rpu_y0 names a file after its make and model; a sample whose
            # tag differs in case only is matched loosely
            r = next((v for k, v in by_tag.items()
                      if k.lower() == tag.lower()), None)
        if r is None:
            print(f'{f}: not in picked.json, skipped', flush=True)
            continue
        out[tag] = (os.path.join(RPU, 'raw', f), r['make'], r['model'],
                    r['iso'])
    for f in sorted(os.listdir(WF)):
        if f.endswith('.RW2'):
            raw = os.path.join(WF, f)
            iso = int(subprocess.run(['exiftool', '-s3', '-ISO', raw],
                                     capture_output=True, text=True,
                                     check=True).stdout)
            out[f'G9_{f[:8]}_ISO{iso}'] = (raw, 'Panasonic', 'DC-G9', iso)
    # the user's demosaic entry (LMMSE, color smoothing five times, match
    # greens; capture sharpening off here) and its parts, on P1378616
    raw = os.path.join(WF, 'P1378616_1_default.RW2')
    user, _, _ = rpu_cswf.read_demosaic(
        os.path.join(WF, 'P1378616_1_default.xmp'))
    user[rpu_cswf.ENABLED] = 0
    def dem(**kw):
        v = list(user)
        for k, val in kw.items():
            v[rpu_cswf.FIELDS.index(k)] = val
        return struct.pack(rpu_cswf.FMT, *v).hex()
    for tag, params in (('user_demosaic', dem()),
                        ('lmmse_nosmooth', dem(color_smoothing=0)),
                        ('rcd_smooth5', dem(demosaicing_method=5)),
                        ('rcd_nosmooth', dem(demosaicing_method=5,
                                             color_smoothing=0))):
        out[f'G9_P1378616_{tag}'] = (raw, 'Panasonic', 'DC-G9', 20000,
                                     params)
    return out


def read_pfm(path):
    # channels of a 3-channel little-endian PFM as flat arrays, top row
    # first
    with open(path, 'rb') as f:
        assert f.readline().strip() == b'PF'
        w, h = map(int, f.readline().split())
        f.readline()
        a = array.array('f')
        a.frombytes(f.read())
    rows = [a[3 * w * (h - 1 - y):3 * w * (h - y)] for y in range(h)]
    flat = [v for row in rows for v in row]
    return [flat[c::3] for c in range(3)], w, h


def robust(v):
    m = st.median(v)
    return 1.4826 * st.median(abs(x - m) for x in v)


def band_stats(d, thrs):
    per = {}
    for s in range(SCALES):
        ch, w, h = read_pfm(os.path.join(d, f'detail_{s}.pfm'))
        blocks = []
        for by in range(0, h - BLK + 1, BLK):
            for bx in range(0, w - BLK + 1, BLK):
                idx = [(by + j) * w + bx + i for j in range(BLK)
                       for i in range(BLK)]
                blocks.append({'sig': [robust([ch[c][k] for k in idx])
                                       for c in range(3)],
                               'idx': idx})
        per[s] = {'blocks': blocks, 'y0': ch[0]}
    # flat blocks: lowest quarter of Y0 sigma at scale 1
    order = sorted(range(len(per[1]['blocks'])),
                   key=lambda i: per[1]['blocks'][i]['sig'][0])
    flat = order[:max(1, len(order) // 4)]
    res = {}
    for s in range(SCALES):
        b = per[s]['blocks']
        model = VARF ** s
        fy = st.median(b[i]['sig'][0] for i in flat)
        fu = st.median(b[i]['sig'][1] for i in flat)
        fv = st.median(b[i]['sig'][2] for i in flat)
        ay = st.median(x['sig'][0] for x in b)
        coeffs = [per[s]['y0'][k] for i in flat for k in b[i]['idx']]
        res[s] = {'model': model, 'thr': thrs[s], 'flat_y0': fy,
                  'flat_u0': fu, 'flat_v0': fv, 'all_y0': ay,
                  'ratio': fy / model, 'thr_sigma': thrs[s] / fy,
                  'pass': sum(abs(c) > thrs[s] for c in coeffs) / len(coeffs)}
    return res


def process(name, spec, work):
    raw, make, model, iso = spec[:4]
    demosaic = spec[4] if len(spec) > 4 else None
    d = os.path.join(work, name)
    os.makedirs(d, exist_ok=True)
    a = rpu_y0.green_a(make, model, iso)
    params = y0fix.default_params(a) + '01000000'  # v13, fix flag on
    xmp = os.path.join(d, 'dn.xmp')
    items = [('denoiseprofile', 13, params, 1)]
    if demosaic:
        items.insert(0, ('demosaic', 8, demosaic, 1))
    rpu_wbexp.xmp(xmp, items)
    env = {k: v for k, v in os.environ.items() if not k.startswith('DT_')}
    env.update(DT_DN_DUMP=d, DT_DN_CROP=f'center {CW} {CH}')
    with tempfile.TemporaryDirectory() as cfg:
        r = subprocess.run([CLI, raw, xmp, os.path.join(d, 'out.jpg'),
                            '--apply-custom-presets', 'false', '--core', '--configdir', cfg,
                            '--library', ':memory:', '--conf',
                            'opencl=FALSE', '-d', 'params'],
                           env=env, capture_output=True, text=True)
    log = r.stdout + r.stderr
    open(os.path.join(d, 'stderr.log'), 'w').write(log)
    thrs = {int(m.group(1)): float(m.group(2)) for m in re.finditer(
        r'\[inv\] scale (\d+) .* thrs (\S+) ', log)}
    roi = re.search(r'\[inv\] roi (\d+) (\d+) (\d+)x(\d+) .* p (\S+)', log)
    loaded = re.search(r'loaded module denoiseprofile[^\n]*\n[^\n]*\n'
                       r'\s*params v\. (\d+):\s*version (\w+)\s+params (\w+)',
                       log)
    if not thrs or not roi or not os.path.exists(
            os.path.join(d, 'detail_0.pfm')):
        raise RuntimeError(f'{name}: no dumps (rc {r.returncode})\n'
                           + log[-3000:])
    res = {'iso': iso, 'a': a, 'roi': roi.group(0), 'p': float(roi.group(5)),
           'loaded': loaded.groups() if loaded else None,
           'bands': band_stats(d, thrs)}
    for f in os.listdir(d):
        if f.endswith('.pfm') or f == 'out.jpg':
            os.remove(os.path.join(d, f))
    return res


def report(res, out):
    lines = [f'{"image":26} {"ISO":>6} | ' + ' | '.join(
        f's{s}: sig/model thr/sig pass' for s in range(SCALES))
        + ' | s0 U0 V0 / Y0']
    for name, r in sorted(res.items(), key=lambda kv: kv[1]['iso']):
        b = r['bands']
        lines.append(f'{name:26} {r["iso"]:>6} | ' + ' | '.join(
            f'    {b[s]["ratio"]:5.2f} {b[s]["thr_sigma"]:7.2f}'
            f' {b[s]["pass"]:5.1%}' for s in map(str, range(SCALES)))
            + f' | {b["0"]["flat_u0"] / b["0"]["flat_y0"]:.2f}'
            f' {b["0"]["flat_v0"] / b["0"]["flat_y0"]:.2f}')
    lines.append('')
    lines.append('sig/model: Y0 noise in the flattest quarter of 64 px '
                 'blocks over the sigma the module assumes; thr/sig: the '
                 "module's threshold in units of that noise; pass: share of "
                 'those coefficients beyond the threshold')
    open(out, 'w').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def main():
    work, result = sys.argv[1:3]
    os.makedirs(work, exist_ok=True)
    os.makedirs(result, exist_ok=True)
    path = os.path.join(result, 'breadth.json')
    res = json.load(open(path)) if os.path.exists(path) else {}
    imgs = images()
    want = sys.argv[3:] or list(imgs)
    for name in want:
        if name in res:
            continue
        print(f'{name}: ISO {imgs[name][3]}', flush=True)
        res[name] = process(name, imgs[name], work)
        res[name] = json.loads(json.dumps(res[name]))  # int keys to str
        json.dump(res, open(path, 'w'), indent=1)
        b0, b1 = res[name]['bands']['0'], res[name]['bands']['1']
        print(f'  s0 {b0["ratio"]:.2f}x thr/sig {b0["thr_sigma"]:.2f}, '
              f's1 {b1["ratio"]:.2f}x thr/sig {b1["thr_sigma"]:.2f}',
              flush=True)
    report(res, os.path.join(result, 'breadth.txt'))


if __name__ == '__main__':
    main()
