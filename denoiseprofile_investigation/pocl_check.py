# denoise (profiled): OpenCL (PoCL, a CPU OpenCL implementation) against the
# CPU path, at module defaults and with the experimental switches
#
#   BUILD=<build> python3 pocl_check.py <workdir> <resultdir> [raw=name]...
#
# BUILD defaults to the user's build (darktable-3ad3ebf6de/build), which
# carries y0fix.patch, wbexp.patch and csmask.patch. Raws, "a" from the
# camera's noise profile as rpu_y0.green_a does:
#   g9_3200   /c/temp/denoise/rpu/raw/Panasonic_DC_G9.RW2 (ISO 3200)
#   g9_20000  /c/temp/denoise/P1378616.RW2 (DC-G9, ISO 20000)
# Pass names to restrict the run. Cases, each rendered twice (CPU with
# opencl=FALSE; OpenCL with opencl=TRUE and the PoCL platform, -d opencl
# -d pipe) to a float PFM:
#   off     denoise (profiled) disabled
#   y0u0v0  wavelets Y0U0V0 at the module's defaults
#   rgb     wavelets RGB at the module's defaults
#   fix     y0u0v0 with DT_DN_Y0FIX=1 DT_DN_Y0COMP=1
#   wbexp   y0u0v0 with DT_DN_WBEXP=1
#   nlm     non-local means auto (mode 3)
# Per raw: the render logs go to <workdir>/<raw>/<case>_<cpu|cl>.log; the
# PFMs are compared in python (no numpy) and deleted. <resultdir> gets
# summary.txt and the logs. Per OpenCL render it checks the log for a
# denoiseprofile "process CL" line, and for fallbacks.
import array
import math
import multiprocessing
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

BUILD = os.environ.setdefault(
    'BUILD', '/home/smuj/git/darktable-3ad3ebf6de/build')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rpu_y0  # noqa: E402
import y0fix  # noqa: E402

CLI = os.path.join(BUILD, 'bin', 'darktable-cli')
RAWS = {'g9_3200': ('/c/temp/denoise/rpu/raw/Panasonic_DC_G9.RW2', 3200),
        'g9_20000': ('/c/temp/denoise/P1378616.RW2', 20000)}
FIX = {'DT_DN_Y0FIX': '1', 'DT_DN_Y0COMP': '1'}
CL_CONF = ('--conf', 'opencl=TRUE',
           '--conf', 'clplatform_portablecomputinglanguage=TRUE')
CASES = ['off', 'y0u0v0', 'rgb', 'fix', 'wbexp', 'nlm']
CHUNK = 1 << 20


def case_setup(case, a):
    # (params hex, env, enabled)
    if case == 'off':
        return y0fix.default_params(a), {}, 0
    if case == 'rgb':
        return y0fix.default_params(a, 0), {}, 1
    params = y0fix.default_params(a)
    env = {}
    if case == 'fix':
        env = FIX
    elif case == 'wbexp':
        env = {'DT_DN_WBEXP': '1'}
    elif case == 'nlm':
        b = bytearray(bytes.fromhex(params))
        struct.pack_into('<i', b, 56, 3)  # mode, after 14 floats
        params = b.hex()
    return params, env, 1


def render(raw, xmp, out, env, backend, log):
    # returns (rc, wall seconds)
    full = {k: v for k, v in os.environ.items()
            if not k.startswith('DT_DN_')}
    full.update(env)
    conf = ('--conf', 'opencl=FALSE') if backend == 'cpu' else CL_CONF
    if os.path.exists(out):
        os.remove(out)
    with tempfile.TemporaryDirectory() as cfg, open(log, 'w') as lf:
        t0 = time.time()
        rc = subprocess.run(
            [CLI, raw, xmp, out, '--apply-custom-presets', 'false',
             '--core', '--configdir', cfg, '--library', ':memory:', *conf,
             '-d', 'opencl', '-d', 'pipe'],
            env=full, stdout=lf, stderr=subprocess.STDOUT).returncode
        return rc, time.time() - t0


def parse_log(path):
    # denoiseprofile process line, its time (to the next process line),
    # and anything that looks like a fallback
    lines = open(path, errors='replace').read().splitlines()
    proc = [(i, l) for i, l in enumerate(lines)
            if re.search(r'\bprocess\b', l) and '[export]' in l]
    res = {'dn_line': None, 'dn_secs': None, 'dn_dev': None,
           'cpu_modules': [], 'suspect': [], 'pipe_cpu': False}
    for k, (i, l) in enumerate(proc):
        m = re.match(r'\s*([\d.]+)\s+process\s+(\S+)\s+\[export\]\s+(\S+)', l)
        if not m:
            continue
        t, dev, mod = float(m.group(1)), m.group(2), m.group(3)
        if dev == 'CPU' and mod != 'denoiseprofile':
            res['cpu_modules'].append(mod)
        if mod == 'denoiseprofile':
            res['dn_line'] = l.strip()
            res['dn_dev'] = dev
            if k + 1 < len(proc):
                m2 = re.match(r'\s*([\d.]+)', proc[k + 1][1])
                res['dn_secs'] = float(m2.group(1)) - t
    for l in lines:
        if re.search(r'pipe starting\s+CPU', l):
            res['pipe_cpu'] = True
        if re.search(r'fall(ing)? ?back|fail|error|could not|couldn.t|'
                     r'not enough|out of resources|tiling', l, re.I) and \
                'events were successful' not in l:
            res['suspect'].append(l.strip())
        m = re.search(r'(\d+) out of (\d+) events were successful and (\d+)'
                      r' events lost', l)
        if m and (m.group(1) != m.group(2) or m.group(3) != '0'):
            res['suspect'].append(l.strip())
    return res


def pfm_open(path):
    f = open(path, 'rb')
    assert f.readline().strip() == b'PF', path
    w, h = map(int, f.readline().split())
    assert float(f.readline()) < 0, 'expected little-endian'
    return f, w, h


def combine(job):
    # job: list of (path, sign); stats of sum(sign * value) over all samples
    files = [(pfm_open(p), s) for p, s in job]
    n = 0
    mx = 0.0
    ss = 0.0
    big = 0
    bad = 0
    thr = 0.5 / 255
    dims = {(w, h) for (_, w, h), _ in files}
    assert len(dims) == 1, dims
    w, h = dims.pop()
    total = w * h * 3
    while n < total:
        cnt = min(CHUNK, total - n)
        d = None
        for (f, _, _), s in files:
            a = array.array('f')
            a.frombytes(f.read(cnt * 4))
            d = [s * x for x in a] if d is None else \
                [p + s * x for p, x in zip(d, a)]
        ad = [abs(x) for x in d]
        m = max(ad)
        if m != m or m == math.inf:
            bad += sum(1 for x in ad if x != x or x == math.inf)
            ad = [x for x in ad if x == x and x != math.inf]
            m = max(ad) if ad else 0.0
        mx = max(mx, m)
        ss += sum(x * x for x in ad)
        big += sum(1 for x in ad if x > thr)
        n += cnt
    return {'max': mx, 'rms': math.sqrt(ss / total), 'frac_gt': big / total,
            'bad': bad}


def process(name, raw, iso, work, pool, out):
    d = os.path.join(work, name)
    os.makedirs(d, exist_ok=True)
    a = rpu_y0.green_a('Panasonic', 'DC-G9', iso)
    print(f'{name}: ISO {iso}, green a {a:.6g}', file=out, flush=True)
    runs = {}
    for case in CASES:
        params, env, enabled = case_setup(case, a)
        xmp = os.path.join(d, case + '.xmp')
        open(xmp, 'w').write(rpu_y0.HEAD.format(
            enabled=enabled, params=params, blend=rpu_y0.BLEND))
        for be in ('cpu', 'cl'):
            pfm = os.path.join(d, f'{case}_{be}.pfm')
            log = os.path.join(d, f'{case}_{be}.log')
            rc, secs = render(raw, xmp, pfm, env, be, log)
            r = parse_log(log)
            r.update(rc=rc, secs=secs, env=env, pfm=pfm)
            runs[case, be] = r
            print(f'  rendered {case} {be} rc={rc} {secs:.1f}s '
                  f'dn_dev={r["dn_dev"]}', flush=True)

    # comparisons: (label) -> job
    def p(c, be):
        return runs[c, be]['pfm']
    jobs = {}
    for c in CASES:
        jobs['cpucl', c] = [(p(c, 'cl'), 1), (p(c, 'cpu'), -1)]
    for c in ('fix', 'wbexp'):
        for be in ('cpu', 'cl'):
            jobs['chg', c, be] = [(p(c, be), 1), (p('y0u0v0', be), -1)]
        jobs['chgdiff', c] = [(p(c, 'cl'), 1), (p('y0u0v0', 'cl'), -1),
                              (p(c, 'cpu'), -1), (p('y0u0v0', 'cpu'), 1)]
    for c in ('y0u0v0', 'rgb', 'nlm'):
        jobs['effect', c, 'cpu'] = [(p(c, 'cpu'), 1), (p('off', 'cpu'), -1)]
        jobs['effect', c, 'cl'] = [(p(c, 'cl'), 1), (p('off', 'cl'), -1)]
    keys = list(jobs)
    stats = dict(zip(keys, pool.map(combine, [jobs[k] for k in keys])))

    for r in runs.values():
        os.remove(r['pfm'])
    return runs, stats


def report(name, runs, stats, out):
    w = out.write
    w(f'\n== {name}\n')
    w('\nOpenCL ran, times (wall s; denoiseprofile module s from the log)\n')
    w(f'{"case":8} {"CL ran":7} {"fallback":9} {"rc cpu/cl":10} '
      f'{"wall cpu":9} {"wall cl":8} {"dn cpu":7} {"dn cl":7}\n')
    for c in CASES:
        cpu, cl = runs[c, 'cpu'], runs[c, 'cl']
        if c == 'off':
            ran = 'n/a'
        else:
            ran = 'yes' if cl['dn_dev'] and cl['dn_dev'].startswith('CL') \
                else 'NO'
        fb = 'yes' if (cl['pipe_cpu'] or cl['cpu_modules'] or
                       cl['suspect']) else 'no'

        def f(x):
            return '-' if x is None else f'{x:.1f}'
        w(f'{c:8} {ran:7} {fb:9} {cpu["rc"]}/{cl["rc"]:<8} '
          f'{cpu["secs"]:9.1f} {cl["secs"]:8.1f} '
          f'{f(cpu["dn_secs"]):>7} {f(cl["dn_secs"]):>7}\n')
    w('\nCPU vs OpenCL, whole frame, float PFM (0..1 scale)\n')
    w(f'{"case":8} {"max abs":>10} {"RMS":>10} {"frac>0.5/255":>13} '
      f'{"nan/inf":>8}\n')
    for c in CASES:
        s = stats['cpucl', c]
        w(f'{c:8} {s["max"]:10.5f} {s["rms"]:10.3g} {s["frac_gt"]:13.3g} '
          f'{s["bad"]:8}\n')
    w('\nChange against y0u0v0 within a backend (RMS), and agreement\n')
    w(f'{"case":8} {"RMS cpu chg":>12} {"RMS cl chg":>12} '
      f'{"RMS of diff":>12} {"max diff":>10}\n')
    for c in ('fix', 'wbexp'):
        w(f'{c:8} {stats["chg", c, "cpu"]["rms"]:12.4g} '
          f'{stats["chg", c, "cl"]["rms"]:12.4g} '
          f'{stats["chgdiff", c]["rms"]:12.4g} '
          f'{stats["chgdiff", c]["max"]:10.5f}\n')
    w('\nDenoise effect (case minus off), RMS, for scale\n')
    for c in ('y0u0v0', 'rgb', 'nlm'):
        w(f'{c:8} cpu {stats["effect", c, "cpu"]["rms"]:.4g}  '
          f'cl {stats["effect", c, "cl"]["rms"]:.4g}\n')
    w('\nOpenCL denoiseprofile log lines\n')
    for c in CASES[1:]:
        r = runs[c, 'cl']
        env = ' '.join(f'{k}={v}' for k, v in r['env'].items()) or '(no env)'
        w(f'{c:8} [{env}]\n  {r["dn_line"]}\n')
        for l in r['suspect'][:5]:
            w(f'  SUSPECT: {l}\n')
        if r['cpu_modules']:
            w(f'  modules run on CPU in the CL render: '
              f'{",".join(r["cpu_modules"])}\n')
    w('CPU-side denoiseprofile lines (device check)\n')
    for c in CASES[1:]:
        w(f'{c:8} {runs[c, "cpu"]["dn_dev"]}\n')
    w('off, CL render: modules on CPU: '
      f'{",".join(runs["off", "cl"]["cpu_modules"]) or "none"}\n')
    out.flush()


def main():
    work, result = sys.argv[1:3]
    want = [x for x in sys.argv[3:]] or list(RAWS)
    os.makedirs(work, exist_ok=True)
    os.makedirs(result, exist_ok=True)
    summary = open(os.path.join(result, 'summary.txt'), 'a')
    summary.write(f'build {BUILD}\n')
    with multiprocessing.Pool(6) as pool:
        for name in want:
            raw, iso = RAWS[name]
            runs, stats = process(name, raw, iso, work, pool, summary)
            report(name, runs, stats, summary)
            for f in os.listdir(os.path.join(work, name)):
                if f.endswith('.log'):
                    shutil.copy(os.path.join(work, name, f),
                                os.path.join(result, f'{name}_{f}'))


if __name__ == '__main__':
    main()
