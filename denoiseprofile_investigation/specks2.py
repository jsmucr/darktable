# session 24: bright and dark specks in the user's own P1378616 edit, with
# the PR build (#23353), against denoise, capture sharpening and hot pixels
#
#   BUILD=<build> python3 specks2.py <workdir> <resultdir> [variant]...
#
# <build>: a build of the PR branch (default /home/smuj/git/darktable-y0/build).
# Source: /c/temp/denoise/workflow/P1378616_1_default.{RW2,xmp}, the user's
# history (demosaic RCD with capture sharpening radius 0.87, threshold 0.33;
# denoise (profiled) "Denoise chroma": Y0U0V0, luma curve 0, strength 1.2,
# preserve shadows 0, a v12 entry, so the fix flag is off as loaded).
# Each variant changes only what its row below says:
#   dn     as    the user's entry as it is (v12, flag off)
#          off   the entry disabled
#          fix:s the user's entry as v13 with the flag on, strength s
#          luma  module defaults (y0fix.default_params: luma and chroma
#                curves 0.5, inferred preserve shadows) as v13, flag on
#          luma:s     the same at strength s
#          luma_sh:v  the same with preserve shadows v
#          luma_fine:v[:s]  the same with the luma curve's finest point at
#                v (0.5 by default; its threshold scales with v^2), and
#                optionally preserve shadows s
#   cs     as    the user's capture sharpening; off; or a threshold;
#          'off:rcd' also sets RCD and no color smoothing
#   hot    None, or a hot pixels entry (v1: strength, threshold 0.05) is
#          appended to the history; darktable's default strength is 0.25,
#          i.e. a photosite is fixed when its 4 same-color neighbors are
#          below 0.125x its value (src/iop/hotpixels.c:480)
# Renders: full frame, 16-bit TIFF, CPU, two at a time; cut into the
# tradeoff.py regions (wall, bird, grass, rock) and deleted. The camera
# JPEG is measured on the same regions as 'jpeg'.
# Metrics per region, on luminance normalized by the region's mean:
#   bright, dark  pixels more than 10% of the mean above / below their 5x5
#                 median; bright + dark is tradeoff.specks (asserted)
#   fine, mid     Lab L band 0-1 px and 1-3 px (workflow.lband): grain and
#                 fine texture; on bird and rock a drop means lost texture
# Output (<resultdir>): metrics.json, summary.txt and wall_2x.jpg /
# grass_2x.jpg (centre 180x130 of the region at 2x, point filter, one tile
# per variant, captioned). Finished variants are skipped on rerun.
import concurrent.futures
import json
import os
import re
import struct
import subprocess
import sys

os.environ.setdefault('BUILD', '/home/smuj/git/darktable-y0/build')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import holiday  # noqa: E402
import rpu_cs  # noqa: E402
import rpu_cswf  # noqa: E402
import rpu_y0  # noqa: E402
import tradeoff  # noqa: E402
import workflow  # noqa: E402
import y0fix  # noqa: E402
import y0pr_verify  # noqa: E402

WF = '/c/temp/denoise/workflow'
RAW = os.path.join(WF, 'P1378616_1_default.RW2')
XMP = os.path.join(WF, 'P1378616_1_default.xmp')
JPEG = '/c/temp/denoise/P1378616.JPG'
REGIONS = {'wall': tradeoff.WALL, 'bird': tradeoff.BIRD,
           'grass': tradeoff.GRASS, 'rock': tradeoff.ROCK}
STRENGTH_OFF, SHADOWS_OFF = 8, 12  # byte offsets in params v12/v13
# y[DT_DENOISE_PROFILE_Y0][6]: the Y0 curve's finest point, which sets the
# force of scale 0 (band_index 6 with 7 scales, denoiseprofile.c's
# variance_stabilizing_xform); y starts at byte 228
Y0_FINEST_OFF = 228 + (4 * 7 + 6) * 4

VARIANTS = {  # name: (dn, cs, hot)
    'user': ('as', 'as', None),
    'user_nocs': ('as', 'off', None),
    'user_cs060': ('as', 0.60, None),
    'nodn': ('off', 'as', None),
    'nodn_nocs': ('off', 'off', None),
    'fix_s1.2': ('fix:1.2', 'as', None),
    'fix_s3': ('fix:3.0', 'as', None),
    'fix_s4': ('fix:4.0', 'as', None),
    'luma': ('luma', 'as', None),
    'luma_cs060': ('luma', 0.60, None),
    'luma_nocs': ('luma', 'off', None),
    'luma_sh0.5': ('luma_sh:0.5', 'as', None),
    'hot0.25': ('as', 'as', 0.25),
    'hot0.5': ('as', 'as', 0.5),
    'hot1.0': ('as', 'as', 1.0),
    'hot0.5_nocs': ('as', 'off', 0.5),
    'luma_hot0.5': ('luma', 'as', 0.5),
    # the user's test: a fresh instance at the module's defaults, fix on
    'luma_s4': ('luma:4.0', 'as', None),
    'luma_s4_nocs': ('luma:4.0', 'off', None),
    'luma_sh0': ('luma_sh:0.0', 'as', None),
    'luma_sh0.5_nocs': ('luma_sh:0.5', 'off', None),
    'luma_sh0.5_hot0.5': ('luma_sh:0.5', 'as', 0.5),
    'luma_hot1.0': ('luma', 'as', 1.0),
    'luma_nocs_hot0.5': ('luma', 'off', 0.5),
    # session 24 trace: the finest band's luma threshold sits at 0.74x the
    # real noise; raise only that band (Y0 curve's finest point)
    'luma_nocs_fine0.65': ('luma_fine:0.65', 'off', None),
    'luma_nocs_fine0.78': ('luma_fine:0.78', 'off', None),
    'luma_nocs_fine0.9': ('luma_fine:0.9', 'off', None),
    'luma_fine0.78': ('luma_fine:0.78', 'as', None),
    'luma_cs060_fine0.78': ('luma_fine:0.78', 0.60, None),
    'luma_nocs_fine0.78_sh0.5': ('luma_fine:0.78:0.5', 'off', None),
    'luma_nocs_fine0.9_sh0.5': ('luma_fine:0.9:0.5', 'off', None),
    # session 25: darktable's default demosaic (RCD, no color smoothing)
    # in place of the user's LMMSE with color smoothing five times
    'luma_nocs_rcd': ('luma', 'off:rcd', None),
    'luma_nocs_rcd_fine0.78': ('luma_fine:0.78', 'off:rcd', None),
}


# --- history ----------------------------------------------------------------
def v13(params_hex, strength=None, shadows=None):
    b = bytearray(bytes.fromhex(params_hex))
    assert len(b) == 416
    if strength is not None:
        struct.pack_into('<f', b, STRENGTH_OFF, strength)
    if shadows is not None:
        struct.pack_into('<f', b, SHADOWS_OFF, shadows)
    return (bytes(b) + struct.pack('<i', 1)).hex()


def set_attr(li, name, value):
    new = re.sub(rf'darktable:{name}="[^"]*"', f'darktable:{name}="{value}"',
                 li)
    assert new != li or f'darktable:{name}="{value}"' in li, name
    return new


def hot_entry(x, strength):
    # a hot pixels history item after the last one, with demosaic's blend
    # attributes (hot pixels is a raw module; blending does not apply)
    end = int(re.search(r'darktable:history_end="(\d+)"', x).group(1))
    demosaic = workflow.entry(x, 'demosaic')
    bv = re.search(r'darktable:blendop_version="(\d+)"', demosaic).group(1)
    bp = re.search(r'darktable:blendop_params="([^"]+)"', demosaic).group(1)
    params = struct.pack('<ffii', strength, 0.05, 0, 0).hex()
    li = ('<rdf:li\n'
          f'      darktable:num="{end}"\n'
          '      darktable:operation="hotpixels"\n'
          '      darktable:enabled="1"\n'
          '      darktable:modversion="1"\n'
          f'      darktable:params="{params}"\n'
          '      darktable:multi_name=""\n'
          '      darktable:multi_name_hand_edited="0"\n'
          '      darktable:multi_priority="0"\n'
          f'      darktable:blendop_version="{bv}"\n'
          f'      darktable:blendop_params="{bp}"/>\n     ')
    last = list(re.finditer(r'<rdf:li\s[^>]*?darktable:operation="[^"]+"'
                            r'[^>]*?/>\s*', x, re.S))[-1]
    x = x[:last.end()] + li + x[last.end():]
    return set_attr(x, 'history_end', end + 1)


def write_xmp(name, out):
    dn, cs, hot = VARIANTS[name]
    x = open(XMP).read()
    li = workflow.entry(x, 'denoiseprofile')
    new = li
    if dn == 'off':
        new = set_attr(li, 'enabled', 0)
    elif dn != 'as':
        if dn.startswith('fix:'):
            p = v13(y0pr_verify.user_params(), strength=float(dn[4:]))
        else:
            a = rpu_y0.green_a('Panasonic', 'DC-G9', 20000)
            sh = float(dn.split(':')[1]) if dn.startswith('luma_sh:') else None
            st = float(dn.split(':')[1]) if dn.startswith('luma:') else None
            p = v13(y0fix.default_params(a), strength=st, shadows=sh)
            if dn.startswith('luma_fine:'):
                fine, _, shadows = dn[10:].partition(':')
                p = v13(y0fix.default_params(a),
                        shadows=float(shadows) if shadows else None)
                b = bytearray(bytes.fromhex(p))
                struct.pack_into('<f', b, Y0_FINEST_OFF, float(fine))
                p = b.hex()
        new = set_attr(set_attr(li, 'modversion', 13), 'params', p)
    x = x.replace(li, new, 1)
    if cs != 'as':
        v, dli, _ = rpu_cswf.read_demosaic(XMP)
        cs, _, dem = str(cs).partition(':')
        v[rpu_cswf.ENABLED] = 0 if cs == 'off' else 1
        if cs != 'off':
            v[rpu_cswf.THRSI] = float(cs)
        if dem == 'rcd':
            v[rpu_cswf.FIELDS.index('demosaicing_method')] = 5
            v[rpu_cswf.FIELDS.index('color_smoothing')] = 0
        h = struct.pack(rpu_cswf.FMT, *v).hex()
        x = x.replace(dli, set_attr(dli, 'params', h), 1)
    if hot is not None:
        x = hot_entry(x, hot)
    open(out, 'w').write(x)


# --- metrics ----------------------------------------------------------------
def one_sided(path, geo, mean, args):
    out = subprocess.run(
        ['convert', '-quiet', path, '-crop', geo, '+repage', '-colorspace',
         'gray', '(', '+clone', '-statistic', 'median', '5x5', ')',
         '-compose', 'mathematics', '-define', f'compose:args={args}',
         '-composite', '-evaluate', 'divide', mean, '-threshold', '10%',
         '-format', '%[fx:round(mean*w*h)]', 'info:'],
        capture_output=True, check=True, text=True).stdout
    return int(out)


def region_stats(path, geo):
    mean = subprocess.run(['convert', '-quiet', path, '-crop', geo, '+repage',
                           '-colorspace', 'gray', '-format', '%[fx:mean]',
                           'info:'], capture_output=True, check=True,
                          text=True).stdout
    # Src is the median clone, Dst the image: 0,-1,1,0 is image - median
    bright = one_sided(path, geo, mean, '0,-1,1,0')
    dark = one_sided(path, geo, mean, '0,1,-1,0')
    both = tradeoff.specks(path, geo)
    assert abs(bright + dark - both) <= 1, (path, geo, bright, dark, both)
    return {'bright': bright, 'dark': dark,
            'fine': workflow.lband(path, '0', '0x1'),
            'mid': workflow.lband(path, '0x1', '0x3')}


def measure(path, d, name):
    # cut the regions to 16-bit PNGs so the metrics do not reload the frame
    stats = {}
    for reg, geo in REGIONS.items():
        tile = os.path.join(d, f'{name}_{reg}.png')
        subprocess.run(['convert', '-quiet', path, '-crop', geo, '+repage',
                        tile], check=True)
        w, h = geo.split('+')[0].split('x')
        stats[reg] = region_stats(tile, f'{w}x{h}+0+0')
    return stats


def run_variant(name, work):
    d = os.path.join(work, 'tiles')
    xmp = os.path.join(work, 'xmp', name + '.xmp')
    write_xmp(name, xmp)
    full = os.path.join(work, name + '.tif')
    log = rpu_cs.cli_render(RAW, xmp, full, {})
    if not os.path.exists(full):
        raise RuntimeError(f'{name}: no output\n{log[-2000:]}')
    try:
        return measure(full, d, name)
    finally:
        os.remove(full)


# --- output -----------------------------------------------------------------
def montage(res, work, reg, out):
    tiles = []
    for name in ['jpeg'] + [v for v in VARIANTS if v in res]:
        src = os.path.join(work, 'tiles', f'{name}_{reg}.png')
        crop = os.path.join(work, 'tiles', f'{name}_{reg}_2x.png')
        subprocess.run(['convert', '-quiet', src, '-gravity', 'center',
                        '-crop', '180x130+0+0', '+repage', '-filter', 'point',
                        '-resize', '200%', '-depth', '8', crop], check=True)
        tiles += ['-label', name, crop]
    subprocess.run(['montage', *tiles, '-tile', '6x', '-geometry', '+4+4',
                    '-pointsize', '18', out], check=True)


def summarize(res, out):
    lines = [f'{"variant":13} ' + ' '.join(
        f'{r + " b/d":>12}' for r in REGIONS) + '   wall fine  bird fine'
        '  bird mid  rock mid']
    for name in ['jpeg'] + list(VARIANTS):
        if name not in res:
            continue
        s = res[name]
        lines.append(f'{name:13} ' + ' '.join(
            f'{s[r]["bright"]:>6}/{s[r]["dark"]:<5}' for r in REGIONS)
            + f'   {s["wall"]["fine"]:9.4f}  {s["bird"]["fine"]:9.4f}'
            f'  {s["bird"]["mid"]:8.4f}  {s["rock"]["mid"]:8.4f}')
    lines.append('')
    lines.append('b/d: bright / dark specks per 360x260 region; fine, mid: '
                 'Lab L band RMS (0-1 px, 1-3 px)')
    for name, spec in VARIANTS.items():
        lines.append(f'  {name}: dn={spec[0]} cs={spec[1]} hot={spec[2]}')
    open(out, 'w').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def main():
    work, result = sys.argv[1:3]
    want = sys.argv[3:] or list(VARIANTS)
    for sub in ('xmp', 'tiles'):
        os.makedirs(os.path.join(work, sub), exist_ok=True)
    os.makedirs(result, exist_ok=True)
    mpath = os.path.join(result, 'metrics.json')
    res = json.load(open(mpath)) if os.path.exists(mpath) else {}
    if 'jpeg' not in res:
        res['jpeg'] = measure(JPEG, os.path.join(work, 'tiles'), 'jpeg')
    todo = [v for v in want if v not in res]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        futs = {pool.submit(run_variant, v, work): v for v in todo}
        for f in concurrent.futures.as_completed(futs):
            v = futs[f]
            res[v] = f.result()
            json.dump(res, open(mpath, 'w'), indent=1)
            w = res[v]['wall']
            print(f'{v}: wall bright {w["bright"]} dark {w["dark"]}',
                  flush=True)
    summarize(res, os.path.join(result, 'summary.txt'))
    for reg in ('wall', 'grass'):
        montage(res, work, reg, os.path.join(result, f'{reg}_2x.jpg'))


if __name__ == '__main__':
    main()
