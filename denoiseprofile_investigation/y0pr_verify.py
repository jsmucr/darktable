# verify the denoise (profiled) params v13 change (fix_y0u0v0_norm, renamed
# fix_y0u0v0 in session 23) before review: old edits must render as before,
# new ones as y0fix.patch with DT_DN_Y0FIX=1 DT_DN_Y0COMP=1 (plus
# wbexp.patch and DT_DN_WBEXP=1 when Y0PR_WBEXP=1), on CPU and on OpenCL
# (PoCL)
#
#   python3 y0pr_verify.py images <workdir> <resultdir> [image]...
#   python3 y0pr_verify.py integration <workdir> <resultdir>
#   python3 y0pr_verify.py baseline <workdir> <resultdir> [image]
#   python3 y0pr_verify.py report <resultdir>
#
# Build: /home/smuj/git/darktable-y0/build (override with Y0BUILD). Only its
# build/lib/darktable/plugins/libdenoiseprofile.so is ever replaced, with one of
#   /tmp/y0pr/plugins/libdenoiseprofile_{upstream,env,fix}.so
# (PLUGINS env overrides the directory); the installed file is compared
# (cmp) with its source after every swap. The last swap is back to "fix".
#
# images (names): g9_3200, g9_20000, nikon_d7200 (minimal XMPs, one
# denoiseprofile entry, as rpu_wbexp.xmp writes them) and user (the user's
# P1378616_1_default.xmp and raw). Variants (v12 params):
#   y0_default   wavelets Y0U0V0, module defaults (y0fix.default_params)
#   y0_strong    Y0U0V0, strength 2, chroma 0.8, luma 0.6 ('wav_strong' of
#                variants_xmp.py, whose denoiseprofile() is copied here
#                because that script cannot be imported)
#   wav_auto     mode 4 (wavelets auto), Y0U0V0 defaults
#   user_chroma  the user's "Denoise chroma" entry, a v12 entry
#   rgb_default  wavelets RGB defaults
#   nlm_auto     mode 3 (nlmeans auto)
# The user's XMP keeps its whole history; only the denoiseprofile entry
# (params and modversion) changes, user_chroma at v12 is the file as it is.
# Forms: v12 (modversion 12, 416 bytes), v13f0 (modversion 13, 420 bytes,
# flag 0), v13f1 (flag 1). Plugins: upstream (v12 module), env (v12 module
# + y0fix.patch; run with DT_DN_Y0FIX=1 DT_DN_Y0COMP=1), fix (v13 module).
# Every render is a float PFM, on CPU (opencl=FALSE) and on OpenCL/PoCL
# (opencl=TRUE, clplatform_portablecomputinglanguage=TRUE), with
# -d opencl -d pipe -d params.
# Checks (rows in <resultdir>/<image>.json):
#   A   fix v12 == upstream v12                      (cmp)
#   B   fix v13f0 == upstream v12                    (cmp)
#   C   fix v13f1 == env v12 with env (Y0U0V0); == upstream v12 (rgb, nlm)
#   S1  env v12 with env != upstream v12 (Y0U0V0): guards against a plugin
#       swap that did nothing, which would make A and C pass for nothing
#   D   fix v13f1 != fix v13f0 (Y0U0V0), RMS of the difference
#   E   CPU vs OpenCL, fix v13f1 y0_default: max abs, RMS
#   H   OpenCL render ran denoiseprofile as 'process CL' (every OpenCL
#       render); the CPU one as 'process CPU'
#   G   -d params logs: params v. / version validity of the denoiseprofile
#       entry as read, and any 'version mismatch', 'unknown version',
#       "Can't upgrade" or 'legacy' (other than IOP_ORDER_LEGACY) line
# integration: tests 0013, 0143, 0027 from a copy of src/tests/integration
# in <workdir>, run with clplatform_portablecomputinglanguage=TRUE instead
# of the hard-coded clplatform_other=TRUE, then the same commands once more
# with -d params -d opencl -d pipe for the logs (H and G).
import json
import multiprocessing
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

Y0BUILD = os.environ.get('Y0BUILD', '/home/smuj/git/darktable-y0/build')
os.environ['BUILD'] = Y0BUILD
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pocl_check  # noqa: E402
import rpu_wbexp  # noqa: E402
import rpu_y0  # noqa: E402
import workflow  # noqa: E402
import y0fix  # noqa: E402

CLI = os.path.join(Y0BUILD, 'bin', 'darktable-cli')
INSTALLED = os.path.join(Y0BUILD, 'lib', 'darktable', 'plugins',
                         'libdenoiseprofile.so')
PLUGINS = os.environ.get('PLUGINS', '/tmp/y0pr/plugins')
SRC_INTEGRATION = os.path.join(os.path.dirname(HERE), 'src', 'tests',
                               'integration')
ENV = {'DT_DN_Y0FIX': '1', 'DT_DN_Y0COMP': '1'}
# Y0PR_WBEXP=1 (session 23): the flag also sets one transform exponent in
# Y0U0V0 mode, so the env plugin carries wbexp.patch as well
if os.environ.get('Y0PR_WBEXP'):
    ENV['DT_DN_WBEXP'] = '1'
CL_CONF = ('--conf', 'opencl=TRUE',
           '--conf', 'clplatform_portablecomputinglanguage=TRUE')
WF = '/c/temp/denoise/workflow'
RAWS = {'g9_3200': ('/c/temp/denoise/rpu/raw/Panasonic_DC_G9.RW2',
                    ('Panasonic', 'DC-G9', 3200)),
        'g9_20000': ('/c/temp/denoise/P1378616.RW2',
                     ('Panasonic', 'DC-G9', 20000)),
        'nikon_d7200': ('/c/temp/denoise/rpu/raw/Nikon_D7200.NEF',
                        ('Nikon', 'D7200', 1600)),
        # 12 MP: the CL path stays untiled (the 24 MP D7200 runs "fast
        # tiled" on PoCL's 3.8 GB)
        'olympus_epl1': ('/c/temp/denoise/rpu/raw/Olympus_E_PL1.ORF',
                         ('Olympus', 'E-PL1', 1600)),
        'user': (os.path.join(WF, 'P1378616_1_default.RW2'), None)}
USER_XMP = os.path.join(WF, 'P1378616_1_default.xmp')
Y0_VARIANTS = ['y0_default', 'y0_strong', 'wav_auto', 'user_chroma']
OTHER_VARIANTS = ['rgb_default', 'nlm_auto']
VARIANTS = Y0_VARIANTS + OTHER_VARIANTS
BACKENDS = ('cpu', 'cl')
FORMS = ('v12', 'v13f0', 'v13f1')
MIN_FREE_GB = 5


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def free_gb(path):
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize / 1e9


# ---------------------------------------------------------------- plugins

def install(which):
    src = os.path.join(PLUGINS, f'libdenoiseprofile_{which}.so')
    shutil.copyfile(src, INSTALLED)
    if subprocess.run(['cmp', '-s', src, INSTALLED]).returncode != 0:
        raise RuntimeError(f'installed plugin differs from {src}')
    print(f'installed {which} plugin ({os.path.getsize(INSTALLED)} bytes)',
          flush=True)


# ----------------------------------------------------------------- params

def vx_denoiseprofile(a, mode=1, strength=1.0, luma=0.5, chroma=0.5,
                      gain=1.0, color=1, wbadapt=1):
    # variants_xmp.denoiseprofile() (inferred shadows), v12, 416 bytes
    ag = a * gain
    import math
    radius = float(min(int(1 + ag * 15000 + ag * ag * 300000), 8))
    scattering = min(3000 * ag, 1.0)
    shadows = min(max(0.1 - 0.1 * math.log(ag), 0.7), 1.8)
    bias = -max(5 + 0.5 * math.log(ag), 0.0)
    f = [radius, 7.0, strength, shadows, bias, scattering, 0.1, gain,
         -1.0, 0, 0, 0, 0, 0]
    b = struct.pack('<14f', *f) + struct.pack('<i', mode)
    b += struct.pack('<42f', *([k / 6.0 for k in range(7)] * 6))
    ys = []
    for ch in range(6):
        ys += [luma if ch == 4 else chroma if ch == 5 else 0.5] * 7
    b += struct.pack('<42f', *ys) + struct.pack('<5i', wbadapt, 1, 1, color, 0)
    assert len(b) == 416
    return b.hex()


def user_params():
    # the user's "Denoise chroma" entry (gz05 + base64 of zlib), 416 bytes
    import base64
    import zlib
    x = open(USER_XMP).read()
    li = workflow.entry(x, 'denoiseprofile')
    p = re.search(r'darktable:params="([^"]+)"', li).group(1)
    assert p.startswith('gz'), p[:4]
    raw = zlib.decompress(base64.b64decode(p[4:]))
    assert len(raw) == 416
    assert re.search(r'darktable:modversion="12"', li)
    return raw.hex()


def v12_params(a):
    dflt = y0fix.default_params(a)
    assert dflt == vx_denoiseprofile(a), 'default_params != variants_xmp'
    auto = bytearray(bytes.fromhex(dflt))
    struct.pack_into('<i', auto, 56, 4)
    nlm = bytearray(bytes.fromhex(dflt))
    struct.pack_into('<i', nlm, 56, 3)
    return {'y0_default': dflt,
            'y0_strong': vx_denoiseprofile(a, strength=2.0, chroma=0.8,
                                           luma=0.6),
            'wav_auto': auto.hex(),
            'user_chroma': user_params(),
            'rgb_default': y0fix.default_params(a, 0),
            'nlm_auto': nlm.hex()}


def form_params(v12, form):
    if form == 'v12':
        return 12, v12
    flag = 1 if form == 'v13f1' else 0
    p = v12 + struct.pack('<i', flag).hex()
    assert len(p) == 420 * 2
    return 13, p


def write_xmp(img, d, variant, form, v12):
    # returns the XMP path for (variant, form)
    path = os.path.join(d, f'{variant}_{form}.xmp')
    ver, p = form_params(v12, form)
    if img != 'user':
        rpu_wbexp.xmp(path, [('denoiseprofile', ver, p, 1)])
        return path
    x = open(USER_XMP).read()
    if variant == 'user_chroma' and form == 'v12':
        open(path, 'w').write(x)  # the file as it is
        return path
    li = workflow.entry(x, 'denoiseprofile')
    new = re.sub(r'darktable:modversion="\d+"',
                 f'darktable:modversion="{ver}"', li)
    new = re.sub(r'darktable:params="[^"]+"', f'darktable:params="{p}"', new)
    assert new != li
    open(path, 'w').write(x.replace(li, new, 1))
    return path


# ----------------------------------------------------------------- render

ERR_RE = re.compile(r"version mismatch|unknown version|Can't upgrade|"
                    r'legacy_params|\[dev_read_history\]', re.I)
LEGACY_RE = re.compile(r'legacy', re.I)
LOADED_RE = re.compile(
    r'successfully loaded module denoiseprofile[^\n]*\n[^\n]*\n'
    r'\s*params v\. (\d+):\s*version (\w+)\s+params (\w+)')


PROC_RE = re.compile(r'^\s*([\d.]+)\s+process\s+((?:fast\s+)?(?:tiled\s+)?)'
                     r'(\S+)\s+\[export\]\s+(\S+)')
SUSPECT_RE = re.compile(r'fall(ing)? ?back|clEnqueue|out of resources|'
                        r'could not|couldn.t|not enough|opencl.*(error|fail)',
                        re.I)


def parse(log):
    # denoiseprofile device ('CPU', 'CL0'), whether the CL path was tiled
    # ("process fast tiled CL0"), modules that ran on CPU in a CL render,
    # fallback suspects, and what -d params says about the entry
    lines = open(log, errors='replace').read().splitlines()
    r = {'dn_dev': None, 'tiled': None, 'cpu_modules': [], 'suspect': [],
         'pipe_cpu': False}
    for l in lines:
        m = PROC_RE.match(l)
        if m:
            kind, dev, mod = m.group(2).strip(), m.group(3), m.group(4)
            if mod == 'denoiseprofile':
                r['dn_dev'] = dev
                r['tiled'] = kind or 'no'
            elif dev == 'CPU':
                r['cpu_modules'].append(mod)
        if re.search(r'pipe starting\s+CPU', l):
            r['pipe_cpu'] = True
        if SUSPECT_RE.search(l) and 'heif' not in l:
            r['suspect'].append(l.strip())
        m = re.search(r'(\d+) out of (\d+) events were successful and (\d+)'
                      r' events lost', l)
        if m and (m.group(1) != m.group(2) or m.group(3) != '0'):
            r['suspect'].append(l.strip())
    text = '\n'.join(lines)
    r['errors'] = [l.strip() for l in lines if ERR_RE.search(l)]
    r['legacy'] = [l.strip() for l in lines
                   if LEGACY_RE.search(l) and 'IOP_ORDER_LEGACY' not in l
                   and 'iop-order' not in l]
    r['loaded'] = [m.groups() for m in LOADED_RE.finditer(text)]
    return r


def render(job):
    raw, xmp, out, env, be, log = (job[k] for k in
                                   ('raw', 'xmp', 'out', 'env', 'be', 'log'))
    full = {k: v for k, v in os.environ.items() if not k.startswith('DT_DN_')}
    full.update(env)
    conf = ('--conf', 'opencl=FALSE') if be == 'cpu' else CL_CONF
    if os.path.exists(out):
        os.remove(out)
    with tempfile.TemporaryDirectory() as cfg, open(log, 'w') as lf:
        t0 = time.time()
        rc = subprocess.run(
            [CLI, raw, xmp, out, '--apply-custom-presets', 'false',
             '--core', '--configdir', cfg, '--library', ':memory:', *conf,
             '-d', 'opencl', '-d', 'pipe', '-d', 'params'],
            env=full, stdout=lf, stderr=subprocess.STDOUT).returncode
    r = parse(log)
    r.update(rc=rc, secs=time.time() - t0, env=env, be=be, out=out,
             log=log)
    return r


def render_all(jobs, pool):
    return list(pool.map(render, jobs))


def be_cl(r):
    return r['be'] == 'cl'


def cmp_files(a, b):
    return subprocess.run(['cmp', '-s', a, b]).returncode == 0


# ----------------------------------------------------------------- checks

class Rows:
    def __init__(self):
        self.rows = []

    def add(self, check, variant, be, ok, evidence):
        self.rows.append({'check': check, 'variant': variant, 'be': be,
                          'status': 'PASS' if ok else 'FAIL',
                          'evidence': evidence})
        if not ok:
            print('FAIL', check, variant, be, evidence, flush=True)


def stat_str(s):
    return f'max {s["max"]:.3g} RMS {s["rms"]:.3g}'


def run_image(img, work, result, pool, procs):
    raw_src, cam = RAWS[img]
    d = os.path.join(work, img)
    os.makedirs(d, exist_ok=True)
    raw = os.path.join(d, os.path.basename(raw_src))
    if not os.path.exists(raw):
        shutil.copyfile(raw_src, raw)
    if cam:
        a = rpu_y0.green_a(*cam)
    else:
        iso = int(sh(['exiftool', '-s3', '-ISO', raw]).stdout)
        a = rpu_y0.green_a('Panasonic', 'DC-G9', iso)
    v12 = v12_params(a)
    xmps = {(v, f): write_xmp(img, d, v, f, v12[v])
            for v in VARIANTS for f in FORMS}
    rows = Rows()
    meta = {'raw': raw_src, 'a': a, 'renders': []}

    def job(plug, form, variant, be, env=None):
        tag = f'{plug}_{form}_{variant}_{be}'
        return {'raw': raw, 'xmp': xmps[variant, form], 'env': env or {},
                'be': be, 'out': os.path.join(d, tag + '.pfm'),
                'log': os.path.join(d, tag + '.log'), 'tag': tag,
                'plug': plug, 'form': form, 'variant': variant}

    runs = {}

    def do(jobs):
        if free_gb(work) < MIN_FREE_GB:
            raise RuntimeError(f'only {free_gb(work):.1f} GB free')
        for j, r in zip(jobs, render_all(jobs, pool)):
            r['job'] = {k: j[k] for k in ('plug', 'form', 'variant')}
            runs[j['tag']] = r
            meta['renders'].append(
                {'tag': j['tag'], 'rc': r['rc'], 'secs': round(r['secs'], 1),
                 'dn_dev': r['dn_dev'], 'env': r['env'],
                 'tiled': r['tiled'], 'loaded': r['loaded'],
                 'errors': r['errors'], 'legacy': r['legacy'],
                 'suspect': r['suspect'][:3],
                 'cpu_modules': r['cpu_modules'], 'pipe_cpu': r['pipe_cpu']})
            print(f'  {img} {j["tag"]} rc={r["rc"]} {r["secs"]:.1f}s '
                  f'dn={r["dn_dev"]}', flush=True)

    def pfm(tag):
        return runs[tag]['out']

    def drop(tags):
        for t in tags:
            if os.path.exists(runs[t]['out']):
                os.remove(runs[t]['out'])

    # upstream (v12 module) references, then env references
    install('upstream')
    do([job('up', 'v12', v, be) for v in VARIANTS for be in BACKENDS])
    install('env')
    do([job('env', 'v12', v, be, ENV) for v in Y0_VARIANTS
        for be in BACKENDS])
    for v in Y0_VARIANTS:
        for be in BACKENDS:
            same = cmp_files(pfm(f'up_v12_{v}_{be}'), pfm(f'env_v12_{v}_{be}'))
            rows.add('S1', v, be, not same,
                     'env plugin with env differs from upstream'
                     if not same else 'IDENTICAL: plugin swap or env failed')
    install('fix')
    for v in VARIANTS:
        do([job('fix', f, v, be) for f in FORMS for be in BACKENDS])
        y0 = v in Y0_VARIANTS
        stats = {}
        for be in BACKENDS:
            up = pfm(f'up_v12_{v}_{be}')
            for chk, tag in (('A', f'fix_v12_{v}_{be}'),
                             ('B', f'fix_v13f0_{v}_{be}')):
                same = cmp_files(pfm(tag), up)
                if same:
                    ev = 'cmp identical to upstream v12'
                else:
                    ev = 'DIFFER: ' + stat_str(pocl_check.combine(
                        [(pfm(tag), 1), (up, -1)]))
                rows.add(chk, v, be, same, ev)
            ref = f'env_v12_{v}_{be}' if y0 else f'up_v12_{v}_{be}'
            same = cmp_files(pfm(f'fix_v13f1_{v}_{be}'), pfm(ref))
            what = ('env v12 with ' + ' '.join(f'{k}={v}' for k, v in
                                               ENV.items())) if y0 \
                else 'upstream v12'
            if same:
                ev = f'cmp identical to {what}'
            else:
                ev = 'DIFFER: ' + stat_str(pocl_check.combine(
                    [(pfm(f'fix_v13f1_{v}_{be}'), 1), (pfm(ref), -1)]))
            rows.add('C', v, be, same, ev)
            if y0:
                stats[be] = procs.apply_async(pocl_check.combine, ([
                    (pfm(f'fix_v13f1_{v}_{be}'), 1),
                    (pfm(f'fix_v13f0_{v}_{be}'), -1)],))
        if y0:
            for be in BACKENDS:
                s = stats[be].get()
                rows.add('D', v, be, s['rms'] > 0,
                         f'v13f1 vs v13f0: {stat_str(s)}, '
                         f'frac>0.5/255 {s["frac_gt"]:.3g}')
        if v == 'y0_default':
            s = pocl_check.combine([(pfm(f'fix_v13f1_{v}_cl'), 1),
                                    (pfm(f'fix_v13f1_{v}_cpu'), -1)])
            rows.add('E', v, 'cpu-cl', s['max'] < 5e-4,
                     f'CPU vs OpenCL v13f1: {stat_str(s)}, nan/inf '
                     f'{s["bad"]}')
        drop([t for t in runs if t.startswith('fix_')])

    # H and G over all renders
    for tag, r in runs.items():
        ok = r['rc'] == 0
        rows.add('R', f'{tag}', r['be'], ok, f'rc={r["rc"]}')
        want = 'CPU' if r['be'] == 'cpu' else 'CL'
        dev = r['dn_dev'] or ''
        okh = dev.startswith(want) and not (r['be'] == 'cl' and (
            r['cpu_modules'] or r['pipe_cpu']))
        rows.add('H', tag, r['be'], okh,
                 f'denoiseprofile process {dev}'
                 + (f' ({r["tiled"]} tiling)' if be_cl(r) else '')
                 + (f'; other modules on CPU: {r["cpu_modules"]}'
                    if r['cpu_modules'] else ''))
        okg = not r['errors'] and not r['legacy']
        rows.add('G', tag, r['be'], okg,
                 f'loaded {r["loaded"]}; error/legacy lines '
                 f'{r["errors"] + r["legacy"]}')
    drop(list(runs))
    json.dump({'meta': meta, 'rows': rows.rows},
              open(os.path.join(result, f'{img}.json'), 'w'), indent=1)
    # keep the logs of a few representative runs
    keep = [t for t in runs
            if re.match(r'(up_v12|env_v12|fix_v12|fix_v13f1)_'
                        r'(y0_default|user_chroma|nlm_auto)_', t)
            or t.startswith('fix_v13f0_y0_default')]
    ld = os.path.join(result, 'logs')
    os.makedirs(ld, exist_ok=True)
    for t in keep:
        shutil.copyfile(runs[t]['log'], os.path.join(ld, f'{img}_{t}.log'))
    return rows


# --------------------------------------------------------------- baseline

def baseline(work, result, img='nikon_d7200'):
    # CPU vs OpenCL for y0_default and rgb_default on each plugin, to tell a
    # CPU/CL difference that comes from the OpenCL path itself (the tiled
    # path on a 24 MP raw) from one that comes from the change. Rows E2.
    raw_src, cam = RAWS[img]
    d = os.path.join(work, img + '_base')
    os.makedirs(d, exist_ok=True)
    raw = os.path.join(d, os.path.basename(raw_src))
    shutil.copyfile(raw_src, raw)
    a = rpu_y0.green_a(*cam)
    v12 = v12_params(a)
    rows = Rows()
    res = {}
    cases = [('up', 'upstream', 'v12', {}), ('env', 'env', 'v12', ENV),
             ('fix', 'fix', 'v13f0', {}), ('fix', 'fix', 'v13f1', {})]
    with ThreadPoolExecutor(2) as pool:
        for v in ('y0_default', 'rgb_default'):
            for plug, which, form, env in cases:
                if v == 'rgb_default' and plug == 'env':
                    continue
                install(which)
                x = write_xmp(img, d, v, form, v12[v])
                jobs = [{'raw': raw, 'xmp': x, 'env': env, 'be': be,
                         'out': os.path.join(d, f'{plug}_{form}_{v}_{be}.pfm'),
                         'log': os.path.join(d, f'{plug}_{form}_{v}_{be}.log')}
                        for be in BACKENDS]
                rr = render_all(jobs, pool)
                s = pocl_check.combine([(jobs[1]['out'], 1),
                                        (jobs[0]['out'], -1)])
                for j in jobs:
                    os.remove(j['out'])
                res[plug, form, v] = s
                tiled = rr[1]['tiled']
                rows.add('E2', v, f'{plug}/{form}', rr[0]['rc'] == 0 and
                         rr[1]['rc'] == 0 and
                         (rr[1]['dn_dev'] or '').startswith('CL'),
                         f'CPU vs OpenCL ({tiled} tiling): {stat_str(s)}')
    json.dump({'meta': {'image': img}, 'rows': rows.rows},
              open(os.path.join(result, f'baseline_{img}.json'), 'w'),
              indent=1)


# ------------------------------------------------------------ integration

TESTS = ['0013-denoiseprofile-wavelets', '0143-denoiseprofiled-wave-rgb',
         '0027-denoiseprofile-nlmeans']


def integration(work, result):
    install('fix')
    d = os.path.join(work, 'integration')
    if os.path.exists(d):
        shutil.rmtree(d)
    os.makedirs(os.path.join(d, 'images'))
    for item in ('src',):
        shutil.copytree(os.path.join(SRC_INTEGRATION, item),
                        os.path.join(d, item))
    for t in TESTS:
        shutil.copytree(os.path.join(SRC_INTEGRATION, t), os.path.join(d, t))
    shutil.copyfile(os.path.join(SRC_INTEGRATION, 'images', 'mire1.cr2'),
                    os.path.join(d, 'images', 'mire1.cr2'))
    text = open(os.path.join(SRC_INTEGRATION, 'run')).read()
    assert 'clplatform_other=TRUE' in text
    open(os.path.join(d, 'run'), 'w').write(text.replace(
        'clplatform_other=TRUE', 'clplatform_portablecomputinglanguage=TRUE'))
    os.chmod(os.path.join(d, 'run'), 0o755)
    rows = Rows()
    out = {'tests': {}}
    env = dict(os.environ, DARKTABLE_CLI=CLI)
    for k in [k for k in env if k.startswith('DT_DN_')]:
        del env[k]
    for t in TESTS:
        p = subprocess.run(['./run', t], cwd=d, env=env, capture_output=True,
                           text=True)
        log = p.stdout + p.stderr
        open(os.path.join(result, f'integration_{t}_run.log'), 'w').write(log)
        # first "Max dE" after "CPU vs. GPU", second block "Expected CPU"
        cpugpu = re.search(r'CPU vs\. GPU report :.*?Max dE\s*:\s*([\d.]+)',
                           log, re.S)
        exp = re.search(r'Expected CPU vs\. current CPU report :.*?'
                        r'Max dE\s*:\s*([\d.]+)', log, re.S)
        ok = bool(re.search(r'^\s*OK\s*$', log, re.M)) and \
            'FAILS' not in log and p.returncode == 0
        xmp = open(os.path.join(d, t, t[5:] + '.xmp')).read()
        li = workflow.entry(xmp, 'denoiseprofile')
        mv = re.search(r'darktable:modversion="(\d+)"', li).group(1)
        info = {'pass': ok, 'rc': p.returncode,
                'max_dE_expected_vs_cpu': float(exp.group(1)) if exp else None,
                'max_dE_cpu_vs_cl': float(cpugpu.group(1)) if cpugpu else None,
                'xmp_modversion': int(mv),
                'diffpix': re.findall(r'differ by (\d+) pixels', log)}
        # the same commands with debug output, for the logs
        for be in BACKENDS:
            lg = os.path.join(result, f'integration_{t}_{be}.log')
            with tempfile.TemporaryDirectory() as cfg:
                core = ['--configdir', cfg, '--conf', 'host_memory_limit=8192',
                        '--conf', 'resourcelevel=reference',
                        '--conf', 'worker_threads=4', '-t', '4',
                        '--conf', 'clplatform_portablecomputinglanguage=TRUE',
                        '--conf', 'opencl_fast=FALSE',
                        '--conf', 'plugins/lighttable/export/force_lcms2='
                        'FALSE',
                        '--conf', 'plugins/lighttable/export/'
                        'pixel_interpolator=lanczos3',
                        '--conf', 'plugins/lighttable/export/'
                        'pixel_interpolator_warp=bicubic',
                        '--conf', 'plugins/lighttable/export/iccintent=0']
                if be == 'cpu':
                    core.insert(0, '--disable-opencl')
                with open(lg, 'w') as lf:
                    sub = subprocess.run(
                        [CLI, '--width', '2048', '--height', '2048', '--hq',
                         'true', '--apply-custom-presets', 'false',
                         os.path.join(d, 'images', 'mire1.cr2'),
                         os.path.join(d, t, t[5:] + '.xmp'),
                         os.path.join(d, t, f'dbg-{be}.png'), '--core',
                         *core, '-d', 'opencl', '-d', 'pipe', '-d', 'params'],
                        cwd=os.path.join(d, t), env=env, stdout=lf,
                        stderr=subprocess.STDOUT)
            r = parse(lg)
            info[be] = {'rc': sub.returncode, 'dn_dev': r['dn_dev'],
                        'tiled': r['tiled'],
                        'loaded': r['loaded'], 'errors': r['errors'],
                        'legacy': r['legacy'],
                        'cpu_modules': r['cpu_modules']}
        out['tests'][t] = info
        rows.add('F', t, 'cpu+cl', ok,
                 f'run script {"OK" if ok else "FAILED"}; max dE expected '
                 f'vs CPU {info["max_dE_expected_vs_cpu"]}, CPU vs OpenCL '
                 f'{info["max_dE_cpu_vs_cl"]}')
        rows.add('F-xmp', t, '-', info['xmp_modversion'] < 13,
                 f'denoiseprofile modversion {info["xmp_modversion"]} in '
                 'the test XMP (goes through legacy_params to 13)')
        for be in BACKENDS:
            r = info[be]
            want = 'CPU' if be == 'cpu' else 'CL'
            rows.add('H', t, be, r['rc'] == 0 and
                     (r['dn_dev'] or '').startswith(want),
                     f'denoiseprofile process {r["dn_dev"]} '
                     f'({r["tiled"]} tiling), rc {r["rc"]}')
            rows.add('G', t, be, not r['errors'] and not r['legacy'] and
                     bool(r['loaded']),
                     f'loaded {r["loaded"]}; error/legacy lines '
                     f'{r["errors"] + r["legacy"]}')
    json.dump({'meta': out, 'rows': rows.rows},
              open(os.path.join(result, 'integration.json'), 'w'), indent=1)
    shutil.rmtree(os.path.join(d, 'logs'), ignore_errors=True)


# ----------------------------------------------------------------- report

def report(result):
    names = [n for n in list(RAWS) + ['baseline_nikon_d7200', 'integration']
             if os.path.exists(os.path.join(result, n + '.json'))]
    lines = []
    allrows = {}
    for n in names:
        allrows[n] = json.load(open(os.path.join(result, n + '.json')))
    fails = [(n, r) for n in names for r in allrows[n]['rows']
             if r['status'] == 'FAIL']
    lines.append(f'FAIL rows: {len(fails)}')
    for n, r in fails:
        lines.append(f'  FAIL {n} {r["check"]} {r["variant"]} {r["be"]}: '
                     f'{r["evidence"]}')
    lines.append('')
    lines.append(f'{"check":6} {"image":12} {"pass":>8}  evidence (first '
                 'row)')
    for n in names:
        by = {}
        for r in allrows[n]['rows']:
            by.setdefault(r['check'], []).append(r)
        for chk, rs in sorted(by.items()):
            p = sum(1 for r in rs if r['status'] == 'PASS')
            lines.append(f'{chk:6} {n:12} {p:3}/{len(rs):<3}  '
                         f'{rs[0]["variant"]} {rs[0]["be"]}: '
                         f'{rs[0]["evidence"][:100]}')
    lines.append('')
    lines.append('all rows')
    for n in names:
        for r in allrows[n]['rows']:
            lines.append(f'{n:12} {r["check"]:6} {r["status"]} '
                         f'{r["variant"]} {r["be"]}: {r["evidence"]}')
    open(os.path.join(result, 'summary.txt'), 'w').write('\n'.join(lines)
                                                         + '\n')
    print('\n'.join(lines[:len(fails) + 3]))


def main():
    stage = sys.argv[1]
    if stage == 'report':
        report(sys.argv[2])
        return
    work, result = sys.argv[2:4]
    os.makedirs(work, exist_ok=True)
    os.makedirs(result, exist_ok=True)
    try:
        if stage == 'integration':
            integration(work, result)
        elif stage == 'baseline':
            baseline(work, result, *sys.argv[4:5])
        else:
            want = sys.argv[4:] or list(RAWS)
            with ThreadPoolExecutor(2) as pool, \
                    multiprocessing.Pool(4) as procs:
                for img in want:
                    done = os.path.join(result, img + '.json')
                    if os.path.exists(done):
                        print(f'{img}: done already', flush=True)
                        continue
                    t0 = time.time()
                    rows = run_image(img, work, result, pool, procs)
                    n = sum(1 for r in rows.rows if r['status'] == 'FAIL')
                    print(f'{img}: {len(rows.rows)} rows, {n} FAIL, '
                          f'{time.time() - t0:.0f}s', flush=True)
    finally:
        install('fix')


if __name__ == '__main__':
    main()
