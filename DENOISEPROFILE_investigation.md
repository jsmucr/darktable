# denoise (profiled) on high-ISO Lumix G9 files: investigation notes

Working document for the follow-on agent. Records what was found, what was
verified from the tree or by measurement, and what is still speculation. Do
not treat as a design document.

Starting complaint: whatever is done with denoise (profiled), the result on
a noisy G9 file is clearly worse than the camera JPEG, which was shot with
in-camera noise reduction at its default (0).

## TL;DR

- **The G9 noise profile is not the problem.** Measured with darktable's own
  profiling tool and the PPG demosaic, the ISO 20000 sample comes out at
  0.86-1.24x the interpolated profile (session 2).
- **The raw data is plain white noise.** No sign of in-camera raw filtering:
  2x2 and 4x4 binning of a flat patch average the noise exactly as white
  noise would (session 2).
- **The module's per-scale noise model has about the right shape.** It
  expects the band sigma to fall by `varf` = 0.523 per a-trous scale, much
  slower than white noise (0.225); after demosaic the measured fall-off is
  close to the model (session 3). Session 2 claimed the opposite; that claim
  is **retracted**, do not build on it.
- **The noise level the module works with is too low.** Measured inside
  the module (session 5), the finest band carries 1.4-1.9x the noise the
  model expects in RGB mode, in every channel and at three brightness
  levels. Session 3 measured 1.8-2.5x for red and blue, but without white
  balance, which the module never sees (session 5).
- **Using the profile's red and blue entries makes it worse, not better.**
  Profiles are measured with white balance off before demosaic; the module
  gets white-balanced, demosaiced data, where green is the noisiest channel.
  Applying the per-channel entries widens the channel imbalance at all
  three levels (session 5). Round 1 TODO 2 is closed on that.
- **In Y0U0V0 mode (the default) luma carries about 5x the noise the
  model expects and chroma about 0.25x** (session 5). Demosaic correlates
  the noise across channels (0.5-0.74), which the matrix ignores, and the
  luma row is not unit-variance even under the module's own assumption. So
  the default luma threshold is about 0.3 sigma, which explains the
  leftover grain, and all chroma detail is discarded at every scale.
- **A uniform level correction is what the strength slider already does.**
  Strength around 2 removes the grain but softens fine detail and leaves
  **isolated dark single-pixel specks** in wavelet mode. The specks, not the
  noise estimate, are what keeps darktable behind the JPEG here (session 2).
- **The specks are the dark tail of the noise, made heavier by the
  variance-stabilizing transform and passed through by soft thresholding**
  (session 4). At this signal level the concave transform turns the input's
  bright-skewed noise into dark-skewed noise; 4-5 sigma dark outliers lose
  only the threshold (about 1.5 sigma) and come out as specks. The speck
  count follows the transform's exponent ("preserve shadows"): 30, 76, 201
  and 1297 at shadows 0, 0.5, 0.94 (inferred default) and 1.8. Photosites
  clipped to exactly 0 before the module add to it (26% of specks).
- **Workaround in the GUI:** lower "preserve shadows" to about 0.5 when
  raising strength in wavelet mode. Fewer specks, no visible detail loss
  on this file (session 4).
- **Best result so far:** raw denoise at threshold 0.02 followed by
  non-local means auto. No specks, clean flat areas, but feathers softer
  than in the JPEG (session 2).
- **Measuring the noise per band from the data fixes the Y0U0V0
  normalization** (session 6, experiment behind `DT_DN_BANDNOISE`): the
  finest band comes out at 1.05 / 0.86 / 0.94 instead of 5.2 / 0.26 / 0.25.
  At the JPEG's level of fine grain it keeps 9-12% more feather detail than
  the old mode, about half the gap to the JPEG, but plain BayesShrink then
  leaves coarse luma mottle; flooring the threshold at 1-1.5 sigma keeps
  most of the gain with mottle at or below the JPEG's.
- **Estimating BayesShrink's signal level locally instead of per band
  removes the mottle and keeps more detail** (session 7): at the JPEG's
  wall noise, bird detail is 0.20 against 0.15 for the old mode and 0.18
  for the JPEG, with the old mode's low mottle. What is left on flat areas
  and in texture is **specks**.
- **Wiener shrinkage on luma, a wider window and a despeck pass remove
  the specks** (session 8). Against old mode at 3.0: the same wall noise
  with 41% more feather detail (37% in session 9's properly exposed
  render) and no specks. Left: a grain halo a few pixels wide along
  strong edges, which the JPEG also has.
- **Against the JPEG, with this image's own white balance and matched
  brightness** (session 9): a cleaner wall, comparable rock texture, but
  the JPEG is crisper in the feathers and grass (0.179 against 0.139),
  with Vivid color and in-camera sharpening. Session 8's "more detail
  than the JPEG" was measured on renders 1.5 EV too dark and is
  **retracted**.
- **With capture sharpening (the user's normal sharpening) the measured
  mode adapts and old mode does not** (session 10): old mode's wall noise
  quadruples and its specks rise from 100 to 1361; the new mode gains
  detail at less noise. The rock speckle is a **tint that follows the luma
  texture**, because chroma detail is removed while luma detail is kept.
  One transform exponent for all channels plus luma-guided chroma detail
  brings it to the JPEG's level.
- **On 79 holiday images (session 11) the new mode only pays off from
  about ISO 400 up.** At ISO 200 it keeps 95% of the texture where old
  mode at its defaults keeps 99% at the same noise. At ISO 250-1000 it
  removes much more noise and all specks for 5-10% less texture; at ISO
  6400 and up it removes the specks and leaves flat areas cleaner than
  the JPEG. At ISO 25600 it washes out color in texture.
- **The noise's per-scale shape is the same on every image from ISO 640
  up, with or without capture sharpening** (session 12); at ISO 200 the
  estimate counts structure as noise. Capping it at that shape helps only
  a little. The bigger cause of the ISO 200 texture loss is the local
  shrinkage itself, which at low noise attenuates most texture, where old
  mode's small soft threshold leaves it untouched. So below about ISO 400
  the new mode should do less than old mode, and a real mode needs a
  noise-dependent strength or rule.
- **Most of the remaining gap was "preserve shadows" 0.5**, used since
  session 4 (session 13). With darktable's value inferred from the
  profile, flat areas are far cleaner for the same texture at every ISO;
  at ISO 6400+ the new mode beats the JPEG on flat-area noise and fine
  texture, at ISO 200 it is 4 points of texture behind old mode instead
  of 5-9. A gentler luma rule (soft threshold) did not help.
- **In the user's own workflow the new mode loses to both learned
  denoisers** (session 14): at the same flat-area noise, darktable's raw
  neural denoise keeps more mid-scale texture at every ISO and Topaz
  more still at high ISO. The new mode also leaves colored specks in
  dark textured areas, cause not found yet. It still beats old mode and
  the user's chroma-only preset at high ISO.
- **The default Y0U0V0 mode has a normalization bug** (sessions 15-16):
  the luma row of the conversion matrix is 3 sum(1/wb) too large, so the
  default barely denoises luma on every camera tested (15). Reported as
  darktable-org/darktable#23265, fixed in PR #23353 (sessions 22-23),
  which also gives Y0U0V0 mode one transform exponent for all channels
  (session 17's chroma leak), as rawfiner agreed.
- **At high ISO, capture sharpening sharpens the noise before denoise
  sees it** (sessions 18-20): its threshold comes from ISO and stops
  scaling above ISO 1000. The user's setting (0.33) covers the whole
  frame from ISO 6400 up; about 0.55 fixes it. Raw denoise before it
  costs texture; neural restore first is the better order.

## Samples

- `/c/temp/denoise/P1378616.RW2` and the camera `.JPG`: DC-G9, ISO 20000,
  1/1000 f/6.3 +0.33 EV, Cloudy WB, Vivid, JPEG NR "Standard" (0). Bird on a
  rock, flat grey wall at the top. The main sample.
- `~/Pictures/Darktable/20260430_no_name/20260430_0012.RW2`: DC-G9, ISO 200,
  in-camera NR -5, forest with deep shadows.

The JPEG is a full 5184x3888 camera render. The RW2s only embed a
1920x1440 preview, which is too small and too compressed to compare noise
against (session 1).

Flat patch used for all measurements on P1378616: x 800, y 150, 480x320 px
(top-left of the wall). 100% crop regions used for visual comparison:
wall `360x260+1900+500`, bird `360x260+2050+2050`, grass `360x260+600+3300`.

Interpolated ISO 20000 profile (`dt_noiseprofile_interpolate`,
`src/common/noiseprofiles.c:377`, linear between the ISO 12800 and 25600
entries of `data/noiseprofiles.json`):
a = [3.526e-4, 2.176e-4, 3.202e-4], b = [1.23e-6, 1.27e-6, 1.04e-6].

## Tools in this branch

`denoiseprofile_investigation/`, pure python 3 (no numpy on this machine)
plus ImageMagick and the built `darktable-cli`:

- `reproduce.sh` re-runs every measurement of sessions 2 and 3 in about 20 s
  and prints the numbers quoted below.
- `specks.sh` re-runs session 4 in about 45 s: it applies
  `instrumentation.patch` to `src/iop/denoiseprofile.c`, rebuilds the
  module, renders with the module's buffers dumped, runs `specks.py` and
  `tails.py`, and reverts the patch on exit.
- `instrumentation.patch`: with `DT_DN_DUMP=<dir>` and
  `DT_DN_CROP="x y w h"` set, the wavelet path of the export pipe writes a
  crop of its input, the transformed image, every detail band, the residue,
  the synthesis before the backtransform and its output as float PFMs, and
  prints the transform parameters and per-scale thresholds to stderr.
- `specks.py` finds specks in a dumped output and traces each back through
  input, transform and the finest detail band. `tails.py` measures the
  asymmetry of the noise tails before and after the transform (its labels
  say Y0/U0/V0; in RGB mode the channels are R, G, B).
- `perchannel.sh` re-runs session 5 in under 2 minutes: it applies
  `perchannel.patch` and `instrumentation.patch`, dumps three flat patches
  with the per-channel switch off and on, runs `detail_noise.py` (noise per
  channel and scale in the module's own detail bands, and the
  cross-channel correlation), repeats the RCD export with and without white
  balance, and restores the source on exit.
- `quick.sh` renders only the `tradeoff.py` regions of P1378616 as a
  crop set (session 8; wall, bird, grass, and rock from session 10), in
  4-10 s per variant; `crop_xmp.py` writes the cropped histories, and
  `tradeoff.py` takes a crop set's prefix in place of a render (`--rock`
  adds the rock columns). `session8.sh` re-runs session 8 with it in
  about 5 minutes.
- `base_xmp.py` writes the base history from session 9 on: this image's
  own white balance, matched exposure, optionally demosaic capture
  sharpening. `session10.sh` re-runs session 10 in about 9 minutes.
- `perchannel.patch`: the session 5 experiment, switched on with
  `DT_DN_PERCHANNEL=1`; bit-identical output when off.
- `bandnoise.sh` re-runs sessions 6 and 7 in about 20 minutes: it renders four
  references with the clean module, applies `bandnoise.patch`, checks they
  are unchanged with the switches off, renders the strength sweeps and
  variants at 16 bit, prints `tradeoff.py` for all of them, the per-scale
  estimates and thresholds, and the wall's own band noise, and restores the
  source on exit. Leaves about 3.3 GB of renders in its work directory.
- `workflow.py` renders the user's own histories with denoise off and
  with the new mode in place of their denoise entry, and compares them
  with their default, neural and Topaz exports by spatial band (session
  14).
- `holiday_cmp.py` compares holiday.py variants by spatial band, flat
  against textured tiles (session 13).
- `shape_log.py` logs the per-scale noise estimates on holiday.py's
  images; `holiday_bands.py` splits their tiles' lightness into spatial
  bands (session 12). `shape_g9_cs.json` and `shape_g9_nocs.json` hold
  the logged estimates, with and without capture sharpening.
- `holiday.py` runs a set of raws with their camera JPEGs: tiles chosen
  automatically, exposure matched by bisection, old mode, new mode at
  several strengths and named variants (session 11); `holiday_summary.py`
  reports by ISO band.
- `bandnoise.patch`: the session 6-13 experiments (`DT_DN_BANDNOISE=1`
  and the variant switches listed there); bit-identical output when off. It
  carries its own copy of the detail-band dump, so do not stack
  `instrumentation.patch` on it.
- `tradeoff.py` prints wall noise, bird detail, wall chroma, wall mottle
  and speck counts on the wall and grass for 16-bit renders of P1378616
  (definitions in its header).
- `profiling_xmp.py` writes `tools/noise/profiling-shot.xmp` variants with an
  explicit demosaic entry: PPG, RCD, and passthrough monochrome (`cfa.xmp`,
  one raw photosite value per pixel). The stock XMP has no demosaic entry,
  so it measures with whatever the current default is (RCD).
- `profile_fit.py` fits var = a x + b to `tools/noise/noiseprofile.c` output
  the way `darktable-gen-noiseprofile` does. The tool builds standalone:
  `gcc -O2 tools/noise/noiseprofile.c -Ibuild/src $(pkg-config --cflags
  glib-2.0 gmodule-2.0) -lm`.
- `raw_noise.py` gives per-CFA-phase sigma, binning ratios and the share of
  photosites at or below black level.
- `bands.py` gives the noise per a-trous scale in the units the module
  assumes, plus the analytic white-noise ratios for the 5-tap filter.
- `variants_xmp.py` appends denoise (profiled) / raw denoise entries to a
  history (params layouts for denoiseprofile v12 and rawdenoise v2 are in
  the script). Render with
  `darktable-cli <raw> <xmp> <out> --apply-custom-presets false --core
  --configdir <tmp> --library :memory:`.

Builds: the scripts use `build/`, rebuilt from this branch in session 4.
Rebuild it in full after switching branches; a single module built against
another branch's headers need not match the rest of the tree.

Caveat for every render comparison so far: the template history is the
scene-referred default of 20260430_0012, so white balance and color
calibration are that image's (green cast on P1378616) and there is no
sharpening. The JPEG has Vivid and in-camera sharpening. Compare noise
and detail, not color. `--dump-pfm denoiseprofile` produces nothing from
`darktable-cli`: `debug_dump_PFM` only fires for the full (darkroom) pipe.

## Session 1: ISO 200, nothing was denoising

- All 113 local RW2s are DC-G9 at ISO 200 with in-camera NR -5. None of the
  71 edited XMPs has denoise (profiled), raw denoise or any other denoise
  module in its history. darktable does not auto-apply denoise (profiled),
  so those edits had no noise reduction at all.
- On 20260430_0012 the defaults (wavelets, Y0U0V0) remove the shadow chroma
  speckle almost entirely; fine luma grain stays. Non-local means auto is
  weak at ISO 200: the inferred patch radius is 1 and scattering 0.012
  (`infer_*_from_profile`, `denoiseprofile.c:2637-2655`).

## Session 2: ISO 20000, the profile holds and the raw is white

Profiling-tool measurement on the whole frame, ratio of fitted a to the
interpolated profile:

| demosaic | R | G | B |
|---|---|---|---|
| PPG | 1.24 | 0.86 | 0.99 |
| RCD | 0.79 | 0.52 | 0.69 |

So the G9 profile matches this file under PPG, which suggests (not verified)
that it was profiled when PPG was the default. With RCD the same measurement
reads about half in green, i.e. the profiling convention depends on the
demosaicer. A real scene is not a profiling target, so texture can only
inflate these fits, so it cannot explain the readings below 1.

Raw photosites on the flat patch (`raw_noise.py`):

| CFA phase | mean | sigma | 2x2 bin | 4x4 bin | <= 0 |
|---|---|---|---|---|---|
| (0,0) | 0.0112 | 0.00620 | 0.253 | 0.0612 | 3.3% |
| (0,1) | 0.0306 | 0.00916 | 0.243 | 0.0618 | 0.1% |
| (1,0) | 0.0305 | 0.00916 | 0.234 | 0.0657 | 0.0% |
| (1,1) | 0.0188 | 0.00746 | 0.253 | 0.0623 | 0.6% |

White noise gives 0.25 and 0.0625. Phase (0,0) has the lowest mean and is
presumably red; the CFA layout was not read from metadata. The photosite
sigmas are 2.7-3.3x the profile's sigma at the same level. That compares
photosites with a profile measured after demosaic, so it is a different
convention, not a contradiction.

Renders (100% crops, brightness-matched):

- defaults (wavelets, Y0U0V0, strength 1): far noisier than the JPEG on the
  wall, coarse grain and blotches.
- strength 2, chroma curve 0.8, luma 0.6: grain mostly gone, fine detail
  softer, isolated dark single-pixel specks across the wall. The specks
  appear with RCD, PPG, AMaZE and LMMSE, and with raw denoise 0.02 in front.
  Raw denoise 0.05 in front leaves fewer, but flat areas break up into
  large patches.
- non-local means auto: no specks, smooth, low-frequency mottle, softer
  feathers. Gain ("adjust autoset parameters") 3 changes little.
- raw denoise 0.02 + non-local means auto: best so far, clean wall, no
  specks, feathers still softer than the JPEG.

Specks against clipped photosites: on the strength-2 render, pixels darker than
0.65-0.85x their 5x5 median have a photosite at or below 0 within 3x3 in 7-10%
of cases, against 3% for random pixels. Some association, but it does not
explain the specks. Note that `precondition_v2` clamps negative input to 0
before the transform (`denoiseprofile.c:1013`). Session 4 measures the clipping
at the module input instead and finds a larger share.

Retracted: session 2 also compared block averages after demosaic against
white noise, found the noise 1.6-2.5x stronger at 2-8 px than white noise,
and concluded that the wavelet model, assumed to be white, underestimates
coarse-scale noise. The measurement stands; the conclusion does not,
because the model is not white (session 3).

## Session 3: the model is not white, the level is low

`variance_stabilizing_xform` (`denoiseprofile.c:1348`) and the loop in
`process_wavelets` (`:1564`) expect sigma_band = varf^scale with
varf = sqrt(70)/16 = 0.523, after a transform that normalizes the noise to
sigma 1 with the green profile entry. For the linear 5-tap a-trous transform,
white noise falls much faster (analytic, `bands.py`).

Band sigma on the flat patch, in units of sqrt(a_G x + b_G) at the patch
mean, which is what the module normalizes to:

| | s0 | s1 | s2 | s3 |
|---|---|---|---|---|
| white noise (relative to s0) | 1.000 | 0.225 | 0.096 | 0.046 |
| module expects | 1.00 | 0.52 | 0.27 | 0.14 |
| RCD R | 2.52 | 0.94 | 0.49 | 0.26 |
| RCD G | 1.75 | 0.86 | 0.40 | 0.20 |
| RCD B | 2.24 | 0.93 | 0.50 | 0.27 |
| PPG R | 2.70 | 1.05 | 0.54 | 0.27 |
| PPG G | 1.94 | 0.79 | 0.40 | 0.20 |
| PPG B | 2.47 | 1.05 | 0.55 | 0.29 |

- Measured / expected per scale: green 1.75, 1.64, 1.46, 1.40; red 2.52,
  1.80, 1.79, 1.82; blue 2.24, 1.78, 1.83, 1.89 (RCD). The shape is close to
  the model; the level is off by a roughly constant factor per channel.
- The red and blue excess over green (1.44x and 1.28x at s0) is in the
  direction of the profile's own R/B entries, which the module ignores:
  sqrt(a_R/a_G) = 1.27, sqrt(a_B/a_G) = 1.21. **Superseded by session 5:**
  these exports demosaic without white balance, as the profiling XMP does.
  With the image's white balance applied before demosaic, as in a normal
  pipeline, red and blue come out below green.
- The module's empirical factors already push the other way:
  `adjt` = 8 "because it seemed a little weak" (`:1375`) and 2.5x strength
  in Y0U0V0 mode (`:1514`). How much of the measured gap they absorb has not
  been worked out.
- Hypothesis, not verified: the profiling tool estimates noise from the
  finest diagonal Haar coefficient of a demosaiced image
  (`tools/noise/noiseprofile.c`), where demosaic suppresses noise most, so
  profiles systematically read below the per-pixel noise the module then
  sees. That would affect every camera, not only the G9.

A per-scale correction (estimate each band's noise from the data and
correct the model's shape) was designed and then dropped before any code
was written, since the shape is already about right.

## Session 4: the specks are the transformed noise's dark tail

Traced with `specks.sh` on the strength-2 render (strength 2, chroma curve
0.8, luma 0.6, Y0U0V0) in the wall crop `360x260+1900+500`. Transform
parameters printed by the instrumented module for this image:
p = [0.855, 0.943, 0.883] (`shadows` 0.943 plus the white-balance term),
compensate_p 0.844, bias -0.784, a single 5184x3888 ROI (no tiling).

The trace, speck by speck (201 specks: output luminance below 0.65x its
5x5 median, in 91136 pixels):

- Every speck is already a dark outlier going in: median z = -3.59 in input
  luminance against the local median.
- After `precondition_Y0U0V0` (`denoiseprofile.c:1128`) all 201 sit below
  -3 sigma in Y0, median -4.47.
- In the finest detail band their Y0 coefficients are -2.5 to -3.7 times
  the threshold. The threshold is 1.56x the band's robust sigma, and soft
  thresholding (`accumulate`, `src/common/eaw.c:24`) only subtracts it, so
  they survive at 1.5-2.7 thresholds and come out as specks.

Why the tail is dark: the transform f(x) = c (x + b)^(1 - p/2) is concave
(exponent 0.53-0.57 here), which stretches values below the local level and
compresses those above. At the wall's level the noise going into the module is
about 40% of the signal in red, far outside the small-noise regime the
transform's Taylor argument assumes (comment above `precondition_v2`), so the
stretch is strong. Share of residuals beyond 3 and 4 sigma (Gaussian: 0.13% and
0.003% each side):

| buffer | < -3 s | > +3 s | < -4 s | > +4 s |
|---|---|---|---|---|
| input R | 0.04% | 0.82% | 0.00% | 0.12% |
| input G | 0.26% | 0.97% | 0.01% | 0.13% |
| input B | 0.37% | 0.65% | 0.02% | 0.09% |
| transformed Y0 | 0.75% | 0.36% | 0.07% | 0.03% |
| transformed U0 | 2.26% | 0.23% | 0.46% | 0.01% |
| transformed V0 | 1.98% | 0.36% | 0.47% | 0.01% |

The input noise is skewed bright, as photon noise at low counts is; after
the transform it is skewed dark.

Intervention, same render with only `shadows` changed (the exponent is
1 - p/2 with p = shadows plus the white-balance term, clamped at 0):

| shadows | specks | Y0 < -4 s | Y0 > +4 s |
|---|---|---|---|
| 0 (linear transform) | 30 | 0.00% | 0.11% |
| 0.5 | 76 | 0.01% | 0.07% |
| 0.94 (inferred default) | 201 | 0.07% | 0.03% |
| 1.8 | 1297 | 2.19% | 0.00% |

At shadows 0 the remaining specks are mostly bright ones, from the
untransformed bright tail. Visually, shadows 0.5 and 0 remove most dark
specks with no visible loss of feather detail against 0.94.

Clipping adds to it: 26% of the specks have an input channel at exactly 0,
against 0.8% of random pixels (in the crop, 0.62% of input red pixels are
exactly 0 and none are negative). The raw data has negatives (session 2); RCD
clamps its output at 0 (`src/iop/demosaicing/rcd.c:402-404`) and the transform
clamps `in + b` at 0 again (`denoiseprofile.c:1149`, `:1155`). A clipped
photosite maps to the lowest value the transform can produce, which is the far
end of the dark tail.

RGB mode (`wav_strong_rgb`) leaves only 5 specks, but the render is flat
and patchy with most fine detail gone (bird crop), so it hides the specks
by overdenoising rather than avoiding them. Its transformed red is just as
dark-skewed (2.44% below -3 sigma).

Side observation, not yet understood: in Y0U0V0 mode at strength 2 the
chroma (U0, V0) thresholds run from 20479 at scale 0 to 8.6 at scale 6.
At every scale the observed chroma detail variance is below the variance
the model expects (0.034 against 1 at scale 0), so `std_x` hits its 1e-6
floor (`:1370-1372`) and all chroma detail is discarded; the chroma comes
from the residue alone.
Belongs with TODO 2, since it is a noise-level question.

## Session 5: per-channel profile entries do not fit the module

Experiment: `perchannel.patch` passes the profile's a and b per channel to
the RGB-mode and non-local means transforms, and in Y0U0V0 mode weights the
conversion matrix by sqrt(a_c / a_G) instead, keeping one transform gain so
U0 and V0 still cancel the signal (`set_up_conversion_matrices`,
`denoiseprofile.c:1291`). It is switched on with `DT_DN_PERCHANNEL=1`.
Switched off, its output is bit-identical to the unpatched module for
wavelets Y0U0V0, wavelets RGB, strength 2 and non-local means auto. The
OpenCL side is changed to match but was only compiled: this machine has no
OpenCL device (WSL2, see What is not claimed here).

Noise of the finest detail band inside the module (`detail_noise.py` on
the instrumented dumps, wavelets RGB at strength 1; the model expects 1.0
in every channel):

| patch (input mean R G B) | switch | R | G | B |
|---|---|---|---|---|
| wall 800,150 480x320 | off | 1.52 | 1.91 | 1.62 |
| | on | 1.20 | 1.91 | 1.34 |
| mid 3100,850 480x200 (0.036 0.043 0.045) | off | 1.41 | 1.83 | 1.53 |
| | on | 1.11 | 1.83 | 1.26 |
| bright 3100,1290 480x150 (0.085 0.095 0.102) | off | 1.38 | 1.79 | 1.50 |
| | on | 1.08 | 1.79 | 1.24 |

Inside the module green is the noisiest channel at every level, and the
per-channel entries lower red and blue further. By scale 1 the channels are
within 10% of each other with the switch off.

Why session 3 pointed the other way: the profiling XMP sets white balance
to 1, 1, 1, so the profile and every session 2-3 export were demosaiced
without white balance. The same RCD export with this image's white balance
(2.414, 1, 1.828) applied before demosaic, then divided back out, gives
R 1.46, G 1.76, B 1.56 at scale 0 against R 2.52, G 1.75, B 2.24 without it,
matching the module's own numbers. RCD does not treat channels
independently of their scaling, so the per-channel noise after demosaic
depends on the white balance, and the profile's R and B entries describe a
pipeline the module never sees.

Y0U0V0 mode (strength 1, same instrumented dumps):

| patch | Y0 | U0 | V0 |
|---|---|---|---|
| wall | 5.21 | 0.26 | 0.25 |
| mid | 4.99 | 0.24 | 0.24 |
| bright | 4.86 | 0.24 | 0.23 |

The model expects 1.0 for all three. Two causes, both measured or read:

- Demosaic correlates the noise across channels: in RGB-mode detail_0 the
  correlation is RG 0.69-0.71, RB 0.52-0.55, GB 0.72-0.74 at the three
  levels. The matrix variances assume independent channels, so the sum
  (Y0) is underestimated and the differences (U0, V0) overestimated.
- The Y0 row is not unit-variance even under the module's assumption that
  each channel's noise std is its white balance factor. The comment above
  it asks for var(sqrt(3) Y0) = 1, but the code multiplies by the sum of
  1/wb (`denoiseprofile.c:1311`) where a weighted mean would divide by it.
  For this image the row gives std 3S/2.5 = 2.35 (S = sum of 1/wb = 1.961,
  2.5 = the Y0U0V0 strength compensation, `:1514`); dividing would give
  0.61. Whether this is a bug or an intended scale later tuned around by
  the 2.5 is not known; the 2.5 comment says the mode "was much less
  denoised" without it.

Consequences at the default strength: the scale-0 luma threshold is 1.59
against a measured luma noise of 5.2, i.e. 0.3 sigma, so soft thresholding
barely touches the luma grain. The chroma variance is below the model's
noise variance at every scale, so the BayesShrink threshold hits its floor
(8000 at scale 0) and all chroma detail is dropped; chroma comes from the
coarsest residue alone.

## Session 6: measured band noise normalizes Y0U0V0, detail gain is modest

Experiment (`bandnoise.patch`, `DT_DN_BANDNOISE=1`, wavelets with the new
transform, CPU only; `process_cl` returns `DT_OPENCL_PROCESS_CL` so the
pipe falls back to the CPU): instead of the model, the noise of each band
is measured from the data. `_band_noise` takes the mean square of the band
in blocks (16 px at scale 0, doubling per scale, shrunk until there are at
least 64 blocks) and uses the 10th percentile across blocks, so texture
and edges do not count. The finest band, measured once before the loop,
sets a per-channel gain that brings Y0, U0 and V0 to unit noise; the gain
is multiplied back out after the residue is added. At each scale the
BayesShrink threshold then uses the measured sigma times strength, with
the extra factor 8 (`adjt`) dropped. Switched off, output is bit-identical
to the unpatched module (PFM `cmp`) for wavelets Y0U0V0, wavelets RGB,
strength 2 and non-local means auto. Variants, all behind more switches:

- `DT_DN_BNONCE=1`: strength in the thresholds only. Without it strength
  also enters the gain, so the threshold goes with strength squared.
- `DT_DN_BNKMIN=k`: threshold at least k times the measured band sigma.
- `DT_DN_BNK=k`: threshold exactly k times the measured band sigma.
- `DT_DN_BNFLOOR=1` / `DT_DN_BNGAIN=1`: band sigma at least / exactly the
  model's `varf^scale`, i.e. measured gain with model-shaped thresholds.
- `DT_DN_BANDNOISE_LOG=1`, `DT_DN_THRLOG=1`: estimates and thresholds.

Normalization works. Noise of the module's own detail bands on the wall
(`detail_noise.py`, strength 1.25 once; model expects 1.0 at scale 0):

| scale | Y0 | U0 | V0 | model |
|---|---|---|---|---|
| 0 | 1.05 | 0.86 | 0.94 | 1.00 |
| 1 | 0.41 | 0.78 | 0.83 | 0.52 |
| 2 | 0.18 | 0.49 | 0.53 | 0.27 |
| 3 | 0.10 | 0.26 | 0.30 | 0.14 |

against 5.21 / 0.26 / 0.25 at scale 0 in session 5. The whole-frame
estimates are within 14% of the wall's values at scale 0 and 4-11% below
them at scales 1-3. Luma falls off faster than the model and chroma
slower, which is the demosaic correlation of session 5 again.

Metrics (`tradeoff.py`, 16-bit renders, chroma 0.8 for the old mode and
1.0 for the measured mode, shadows 0.5 for both): wall noise is the luma
high-pass (sigma 6) RMS over mean on the wall, bird detail the same on the
feathers, wall mottle the 2-16 px luma band on the wall, wall chroma the
spread of Lab a, b. Interpolated linearly to the JPEG's wall noise
(0.0187) along each strength sweep:

| mode | bird detail | wall mottle | wall chroma |
|---|---|---|---|
| old (strength 2-3) | 0.152 | 0.0030 | 0.148 |
| measured, once (1.25-1.5) | 0.169 | 0.0141 | 0.139 |
| measured, floor 1 sigma (1.0-1.25) | 0.170 | 0.0093 | 0.133 |
| measured, floor 1.5 sigma (1.0-1.25) | 0.165 | 0.0057 | 0.133 |
| measured, fixed k (2.5-3) | 0.145 | 0.0030 | 0.605 |
| camera JPEG | 0.179 | 0.0100 | (other colors) |

So at equal fine-grain noise the measured mode keeps 9-12% more feather
high-pass than the old one, about half the gap to the JPEG, with similar
chroma noise. It pays in mottle: plain BayesShrink leaves 5x the old mode's
2-16 px luma blotches, clearly visible on the wall. A floor of 1-1.5 sigma
on the threshold brings that to 2-3x, at or below the JPEG's, for most of
the detail gain. A fixed k-sigma threshold loses on every count.

Why the mottle (`DT_DN_THRLOG`, strength 1.25 once): BayesShrink's
threshold sigma_n^2 / sigma_x uses the variance of the whole band, so at
scales 2-4, where image structure dominates the band variance, the luma
threshold falls to 0.34-0.5 of the band's noise sigma and the coarse grain
passes. At scale 0 luma, and chroma at scales 0-3, the band variance is
below the noise estimate, sigma_x hits its 1e-3 floor and the band is
removed outright; chroma scale 4 gets about 19 sigma. The old mode at
strength 3 has luma thresholds of 2.7-4.9 sigma at scales 0-3 (against
its own dumped band noise), hence no mottle and the softer feathers.

The model-shaped variants are not usable: wall noise drops from 0.043 to
0.002 between strength 1.0 and 1.25 (mfloor), and model-only leaves 0.95
chroma at 1.0. Not investigated further.

Visual check (`floor2.png` montage, not kept: wall and bird crops of the
JPEG, old 3.0, measured 1.25 once, and floor 1 and 1.5 sigma, renders
lifted x2.7 for viewing): the measured renders keep visibly more texture
in the rock and feathers than old 3.0; plain measured shows wall blotches,
floor 1.5 sigma is nearly as clean as old 3.0. None matches the JPEG's
feather contrast, which also has in-camera sharpening.

Caveats: one file, one wall, one bird crop; linear interpolation between
sweep points; the bird metric counts leftover noise as detail; all CPU.

## Session 7: local thresholds remove the mottle, specks are what is left

Added to `bandnoise.patch`, on top of the measured band noise:

- `DT_DN_BNLOCAL=r`: BayesShrink with sigma_x estimated per coefficient,
  from a box mean of the band's squared coefficients (`dt_box_mean`) with
  radius r << scale (capped at a quarter of the image side), instead of
  the whole band. The numerator is the whole-band rule's, so only sigma_x
  changes. Synthesis is done in place of `eaw_synthesize` with the same
  soft threshold.
- `DT_DN_BNLOO=1`: leave the coefficient itself out of its window's mean.
  Without it, a large outlier raises its own window's variance, which
  lowers its own threshold.
- `DT_DN_BNLKMIN=k`: per-coefficient threshold at least k times the
  band's noise sigma.

All with `DT_DN_BNONCE=1`. Switched off, output is still bit-identical to
the unpatched module (same four variants, PFM `cmp`), and session 6's
floor render is unchanged to the pixel.

`tradeoff.py` gains two columns: specks, the number of wall pixels more
than 10% of the mean off their 5x5 median, and the same on the grass crop.
The grass count includes texture: the JPEG has 1954 there and 30 on the
wall.

| render | wall noise | bird detail | wall chroma | wall mottle | specks | grass specks |
|---|---|---|---|---|---|---|
| old 3.0 | 0.0085 | 0.142 | 0.105 | 0.0020 | 169 | 204 |
| session 6, floor 1 sigma, 1.25 | 0.0154 | 0.168 | 0.119 | 0.0090 | 58 | 292 |
| local r4, 1.25 | 0.0068 | 0.193 | 0.103 | 0.0009 | 87 | 809 |
| local r4 LOO, 1.1 | 0.0165 | 0.200 | 0.126 | 0.0020 | 610 | 2542 |
| local r4 LOO, 1.15 | 0.0105 | 0.197 | 0.102 | 0.0013 | 263 | 1607 |
| local r4 LOO, 1.25 | 0.0034 | 0.192 | 0.085 | 0.0005 | 22 | 611 |
| local r2 LOO, 1.15 | 0.0219 | 0.197 | 0.169 | 0.0033 | 1001 | 2516 |
| camera JPEG | 0.0187 | 0.179 | (other colors) | 0.0100 | 30 | 1954 |

At the JPEG's wall noise, interpolated as in session 6: bird detail 0.201
for r4 LOO and 0.195 for r2 LOO, against 0.170 for the session 6 floor,
0.152 for the old mode and 0.179 for the JPEG. Mottle is 0.0023-0.0028,
down from 0.0093 and back at the old mode's 0.0030. Chroma is unchanged at
0.14-0.15.

The detail figure is inflated by specks, so it was repeated after a 3x3
median (speck-robust): bird 0.189 for r4 LOO at 1.1 (wall noise 0.0165),
0.163 for the session 6 floor, 0.171 for the JPEG and 0.139 for old 3.0.
The same median on the wall gives 0.0014 for r4 LOO at 1.1 against 0.0132
for the JPEG. Most of the wall noise the local mode leaves is specks: the
grain and mottle are gone.

Specks are now the limit. On the wall, r4 LOO needs strength 1.25 to get
them to the JPEG's level (22 against 30), and on the grass every local
variant has more than old 3.0, since texture lowers the local threshold
and the session 4 dark outliers pass with it. Visually (2x crops of the
feathers and grass, not kept), the local renders have the most feather
and grass texture of all darktable renders here, with scattered dark and
bright single-pixel specks in the grass; old 3.0 has few specks and no
texture. Leave-one-out lowers the specks at every setting (r4 at 1.25:
87 to 22 on the wall, 809 to 611 on the grass) and costs under 1% of
bird detail at the same strength. A
1 sigma floor (`BNLKMIN=1`) leaves the specks unchanged and costs 6% of
bird detail. r8 behaves like r4, with a steeper strength response.

Caveats as in session 6. The speck count is a 5x5-median test, which also
counts fine texture and is only comparable between renders of the same
crop.

## Session 8: Wiener shrinkage, wider windows and a despeck pass

Faster loop first: `quick.sh` renders only the three `tradeoff.py`
regions plus a 300 px margin (`crop_xmp.py` appends a crop to the
history; the pipe then processes only that region). A variant takes 4-10 s
instead of 17 s per frame, and sweeps run in parallel. The module's scale
count follows the full image (`denoiseprofile.c:917`), but the measured
band noise would come from the crop, so `DT_DN_BNFIXED` passes the full
frame's estimates in, measured once per strength and despeck level and
cached. With that, crop sets match full-frame renders within one unit of
the last printed digit in every `tradeoff.py` column (checked on eight
variants, r 4 to 16). This works only for local thresholds: the whole-band rule takes its
variance from the crop (old mode at 3.0 reads 0.0065 wall noise on crops
against 0.0085 on the frame).

New switches in `bandnoise.patch`, all on top of `DT_DN_BNLOCAL`:

- `DT_DN_BNLBO=b`: leave a block of radius b << scale out of the window
  instead of the coefficient alone. Demosaic spreads an outlier into a
  2-3 px blob (4x crops of the wall), whose other members still lowered
  the threshold under plain leave-one-out.
- `DT_DN_BNWIENER=1` (all channels) or `=y` (luma only): attenuate each
  coefficient by its local Wiener gain sx^2 / (sx^2 + sn^2) instead of soft
  thresholding. Soft thresholding keeps only the largest noise
  coefficients, which is what turns leftover noise into isolated specks.
  Wiener scales all of them down.
- `DT_DN_DESPECK=k`: before the decomposition, a value more than k finest-band
  sigmas beyond all 8 of its neighbors is pulled back to the nearest
  neighbor value. Lines and edges keep a neighbor on their own side. At
  strength 1.1, k = 2 touches 1.1% and k = 3 0.3% of the values.
- `DT_DN_BNFIXED`: see above.

Results (crop sets, strength in the name, all with leave-block-out 1
except the `loo` rows; `ds` is the despeck k):

| render | wall noise | bird detail | wall chroma | wall mottle | specks | grass specks |
|---|---|---|---|---|---|---|
| old 3.0 (full frame) | 0.0085 | 0.142 | 0.105 | 0.0020 | 169 | 204 |
| session 7, loo r4 1.1 | 0.0165 | 0.200 | 0.126 | 0.0020 | 610 | 2544 |
| loo r4 ds2 1.1 | 0.0128 | 0.200 | 0.106 | 0.0018 | 428 | 2003 |
| Wiener all r4 1.25 | 0.0082 | 0.192 | 0.348 | 0.0013 | 16 | 328 |
| Wiener luma r4 1.1 | 0.0186 | 0.200 | 0.133 | 0.0021 | 410 | 1957 |
| Wiener luma r4 1.2 | 0.0090 | 0.195 | 0.095 | 0.0010 | 45 | 597 |
| Wiener luma r8 1.1 | 0.0114 | 0.200 | 0.100 | 0.0009 | 43 | 1184 |
| Wiener luma r8 ds2 1.1 | 0.0094 | 0.200 | 0.095 | 0.0008 | 11 | 693 |
| Wiener luma r16 ds2 1.0 | 0.0246 | 0.206 | 0.147 | 0.0031 | 132 | 3395 |
| Wiener luma r16 ds2 1.1 | 0.0049 | 0.199 | 0.086 | 0.0004 | 0 | 359 |
| camera JPEG | 0.0187 | 0.179 | (other colors) | 0.0100 | 30 | 1954 |

What each step does:

- **Despeck alone** helps a little: at loo r4 1.1, wall specks drop from
  610 to 428 (k = 2) and 541 (k = 3), at no cost in bird detail. k = 2
  beats k = 3 at every radius tried.
- **Leave-block-out** alone barely moves anything (540 against 610).
- **Wiener on luma** leaves fewer specks at lower wall noise than soft
  thresholding: r4 at 1.2 has 45 on the wall and 597 on the grass at
  0.0090, soft thresholding (loo r4 1.15, session 7) 263 and 1607 at
  0.0105. On chroma it leaves about 4x the chroma noise, since soft
  thresholding removes the chroma bands outright (session 6); keep soft
  thresholding there.
- **Wider windows** lower the noise at the same strength and the same bird
  detail: at 1.1, wall noise 0.0186, 0.0140, 0.0114 and 0.0070 for r 4,
  6, 8 and 16, bird 0.199-0.200 throughout. On a flat area a wider window
  estimates the signal variance as zero more reliably; in the feathers
  the texture still fills it.

Best settings: Wiener on luma, leave-block-out 1, despeck 2, r 8 or 16,
strength 1.1. Against old mode at 3.0, r8 has about the same wall noise
with 41% more bird detail, under a tenth of the wall specks and less
mottle.
Against the JPEG it has half the wall noise, 12% more bird detail (no
sharpening on our side), a third of the wall specks and a tenth of the
mottle. r16 is cleaner still at the same detail.

Visually (2x crops of wall, feathers, grass and the branch edge, not
kept), r8 and r16 at 1.1 have clean walls, the feather and grass texture
of the session 7 renders, and no visible specks. r4 Wiener at 1.2 leaves
faint grainy patches on the wall where the small window overestimates
the signal. One thing stands out that no metric measures: a **grain halo
along strong edges**. Next to the branch against the bright background,
grain survives in a band a few pixels wide, since the window there takes
the edge's variance as signal. The JPEG has a similar band; old 3.0 has
none.

Open: the halo (an edge-aware or directional window would be the next
try), the steep strength response (wall noise falls 5x between 1.0 and
1.1 at r16), and everything from session 6's caveats.

## Session 9: a render with this image's own color, beside the JPEG

Every comparison up to session 8 used the template history, with another
image's color calibration (green cast) and about 1.5 EV darker than the
JPEG. For a fair look: keep only exposure, sigmoid and denoise (profiled)
from the template, let darktable insert its defaults for the rest (as-shot
white balance, no color calibration), and raise exposure from 0.7 to
2.9 EV, which matches the JPEG's mean on the wall (G 0.501 against 0.497)
and the bird (0.509 against 0.482). The white balance coefficients are
the same as the template's (2.414, 1, 1.828, the camera's Cloudy), so the
data denoise (profiled) sees does not change. (Checked after session 10:
the default white balance is "as shot" with "prepare data for color
calibration" on, `temperature.c:1729-1731`. With no color calibration
in the history, input color profile then rescales to the camera
reference coefficients (2.511, 1, 1.663; `colorin.c:910`, `-d pipe`
prints it), so the final color is camera reference, not as shot. Plain
as shot differs on the wall by 1 in L and 0.2 in a and b. Denoise
(profiled) runs before input color profile and sees the as-shot data
either way.) New mode: Wiener luma, r 8,
leave-block-out 1, despeck 2, strength 1.1. Old mode: strength 3, chroma
0.8, shadows 0.5.

| full frame | wall noise | bird detail | wall chroma | wall mottle | specks | grass specks |
|---|---|---|---|---|---|---|
| old 3.0 | 0.0063 | 0.101 | 0.199 | 0.0018 | 104 | 69 |
| new | 0.0066 | 0.139 | 0.175 | 0.0009 | 0 | 59 |
| camera JPEG | 0.0187 | 0.179 | 0.841 | 0.0100 | 30 | 1954 |

**Correction to session 8:** with matched brightness the JPEG has more
feather high-pass than the new mode (0.179 against 0.139), not 12% less.
The earlier figures were measured on renders 1.5 EV darker, where the
tone curve gives the same texture a different contrast relative to the
mean. Comparisons between darktable renders under the same history are
unaffected; comparisons with the JPEG before this session are not
reliable.

Visually (100% crops of the bird's head, the rock, the grass and the
wall):

- The new mode beats old mode everywhere: the rock keeps its grain
  structure instead of melting into blobs, grass blades and the feather
  pattern survive, and the wall is as clean.
- Against the JPEG: our wall is cleaner (the JPEG leaves visible fine
  grain), and the rock texture is comparable. The JPEG is crisper on
  the bird's head and the grass, has stronger color (Vivid) and visible
  sharpening; we have none.
- New issue: the rock shows dark blue-green speckle in its texture that
  the JPEG does not have. Session 10 shows it is a tint tied to the luma
  texture, not chroma noise as first guessed here.

The renders, the side-by-side and the 100% crops are in
`/c/temp/denoise/compare/` on this machine, with the history used.

## Session 10: capture sharpening, and the rock tint follows the luma

New base history (`base_xmp.py`): session 9's, optionally with the
demosaic module's capture sharpening at the values darktable autotunes
for this file (radius 0.53, threshold 0.45; `-d pipe` prints them). This
is the user's normal sharpening. Demosaic runs before denoise (profiled),
so the sharpening changes the noise the module sees. `quick.sh` takes
the base through `TEMPLATE`, the cached band noise is now keyed on the
transform too, and `tradeoff.py --rock` adds a rock region: the Lab a, b
spread in the 1-16 px band, and the correlation of a and b with L in
that band, i.e. color that follows the luma texture.

**Capture sharpening.** Old mode does not know about the sharpened noise:
at strength 3, wall noise goes from 0.0062 to 0.0241 and wall specks from
100 to 1361. The measured-noise mode adapts. At 1.2 with sharpening it
has wall noise 0.0042 and bird detail 0.144, against 0.0065 and 0.139 at
1.1 without, so sharpening first gives more detail at less noise. The gap
to the JPEG's 0.179 narrows to 0.146-0.156 for the variants below.

**The rock speckle is not chroma noise** (session 9 guessed it was). The
same render without denoise has corr(L, a) -0.13 to -0.22 on the rock,
the JPEG -0.15. The new mode has 0.87: the tint is tied to the luma
texture. Cause, in the transformed domain: for a surface of one color,
each channel's detail is its share of the luma detail, so U0 and V0
carry detail that is texture, not noise. The module removes nearly all
chroma detail (session 6) and keeps luma detail, so the backtransform
puts a texture-shaped tint on a neutral rock. The per-channel transform
exponents (from the white balance, `wb_adaptive_anscombe`, the
"whitebalance-adaptive transform" toggle) make it stronger: they bend the
channels differently, so even a gray surface has chroma detail.

Two fixes, both on top of session 8's setting (r 8, Wiener luma,
leave-block-out 1, despeck 2), on the sharpened base:

- **One exponent for all channels** (the toggle off; `bnw` in
  `quick.sh`): corr(L, a) 0.87 to 0.02, but corr(L, b) 0.30 to 0.81. The
  tint moves from teal to blue-gray and stays.
- **Luma-guided chroma detail** (`DT_DN_BNCGUIDE=1`): predict each chroma
  coefficient as luma detail times the coarse chroma-to-luma ratio at
  that pixel, shrink only the residual, and add the prediction back
  scaled by the denoised luma detail. With one exponent: 0.05 and 0.42,
  closest to the JPEG's -0.15 and 0.36. With per-channel exponents it
  overshoots (corr(L, a) -0.56), as expected when the channels are not
  bent alike.

| sharpened base | wall noise | bird detail | wall chroma | specks | grass specks | rock chroma | corr(L,a) | corr(L,b) |
|---|---|---|---|---|---|---|---|---|
| old 3.0 (full) | 0.0241 | 0.108 | 0.311 | 1361 | 1611 | 0.478 | 0.52 | 0.16 |
| old 3.0, one exponent (full) | 0.0054 | 0.087 | 0.126 | 74 | 104 | 0.316 | 0.21 | 0.41 |
| new 1.1 | 0.0109 | 0.150 | 0.160 | 41 | 973 | 0.942 | 0.87 | 0.29 |
| new 1.2 | 0.0042 | 0.144 | 0.128 | 0 | 250 | 0.920 | 0.87 | 0.30 |
| one exponent 1.2 | 0.0042 | 0.149 | 0.121 | 2 | 305 | 0.609 | 0.02 | 0.81 |
| guide, per-channel exp. 1.2 | 0.0042 | 0.149 | 0.127 | 0 | 413 | 0.579 | -0.56 | 0.64 |
| guide, one exponent 1.1 | 0.0111 | 0.153 | 0.158 | 39 | 2060 | 0.436 | 0.05 | 0.42 |
| guide, one exponent 1.2 | 0.0040 | 0.146 | 0.125 | 0 | 472 | 0.416 | 0.06 | 0.43 |
| no denoise | | | | | | | -0.13 to -0.22 | 0.12 to 0.28 |
| camera JPEG | 0.0187 | 0.179 | 0.841 | 30 | 1954 | 0.645 | -0.15 | 0.36 |

(The no-denoise row is from a 1 px and a 3 px pre-blur of the band; the
others use 1 px. The grass speck count rises with the guide because the
grass keeps more color texture, which the count includes.)

Visually (2x crops of rock, bird head and grass): with one exponent and
the guide the rock is neutral gray with a faint purple-blue variation,
like the JPEG's; session 8's setting gives teal speckle, one exponent
alone blue-gray speckle. Bird and grass are as in session 8, slightly
more colored. The JPEG still has more color in the grass and more
feather crispness.

The grass looks more olive than in session 9's render, but that is the
earlier renders drifting, not this one: mean Lab on the grass crop is
L 57.9, a -7.1, b 24.1 without denoise, a -8.4 to -8.9 and b 25.4-25.5
for old 3.0 and the session 8 setting, and a -7.4, b 24.2 with one
exponent and the guide. On the rock the session 8 setting moves a from
+0.63 to -0.57 (the teal), the guide leaves +0.30.

Side finding for stock darktable: with sharpening, old mode at 3.0 and
the "whitebalance-adaptive transform" toggle off has a quarter of the
wall noise, a twentieth of the wall specks and less rock tint, but 19%
less bird detail. The toggle changes how strength maps to the actual
noise level, so this is not a like-for-like comparison; a lower strength
with the toggle off was not tried.

Crop sets were checked against full frames again (guide, one exponent,
1.2: identical in every column but one grass speck). Switched off, the
patch is still bit-identical to the unpatched module; session 8's
setting renders unchanged.

## Session 11: 79 holiday images, ISO 200 to 25600

The user's holiday set (`C:\temp\denoise\holiday`, 370 G9 RW2 + JPG
pairs, Vivid, Cloudy WB; JPEG noise reduction "Standard", i.e. 0, on 175,
-5 on 195). Tested: all 39 above ISO 200 (ISO 250-1000: 35, ISO 6400,
20000 and two at 25600) and 40 random ISO 200 shots.

`holiday.py` does per image what sessions 9-10 did by hand, with no
hand-picked regions:

- tiles from the camera JPEG, 4x downscaled so noise does not count: the
  two flattest and the two most textured 360x260 tiles at mid brightness,
  away from the borders;
- exposure: the base history (`base_xmp.py`) gets the EV whose 1000 px
  render matches the JPEG's mean gray (bisection), then capture sharpening
  on and autotuned by darktable;
- renders: no denoise, old mode at its defaults for the ISO
  (`wav_default`, so what a user gets without touching it), and session
  10's setting (one exponent, r 8, Wiener luma, leave-block-out 1,
  despeck 2, guide) at strength 0.75, 0.9, 1.1 and 1.2;
- per tile: `tradeoff.py`'s high-pass RMS, specks, chroma and mottle.

`holiday_summary.py` reports per image and per ISO band: noise (flat
tiles), detail (textured tiles, relative to no denoise), specks, chroma.
About 1 minute per image and variant set; 79 images took 79 minutes,
the two extra strengths 33 more.

Medians per ISO band (noise = flat-tile high-pass over mean; detail =
textured-tile high-pass relative to no denoise):

| band | | JPEG | none | old default | new 0.75 | new 0.9 | new 1.1 | new 1.2 |
|---|---|---|---|---|---|---|---|---|
| 200 (40) | noise | 0.0047 | 0.0062 | 0.0042 | 0.0045 | 0.0040 | 0.0033 | 0.0030 |
| | detail | 1.47 | 1.00 | 0.99 | 0.95 | 0.93 | 0.92 | 0.91 |
| 250-500 (17) | noise | 0.0107 | 0.0197 | 0.0143 | 0.0113 | 0.0083 | 0.0047 | 0.0033 |
| | detail | 1.26 | 1.00 | 0.98 | 0.94 | 0.93 | 0.91 | 0.90 |
| 640-1000 (18) | noise | 0.0096 | 0.0277 | 0.0177 | 0.0163 | 0.0134 | 0.0084 | 0.0056 |
| | detail | 1.18 | 1.00 | 0.95 | 0.90 | 0.88 | 0.87 | 0.86 |
| | specks | 0 | 58 | 16 | 0 | 0 | 0 | 0 |
| 6400-25600 (4) | noise | 0.0200 | 0.0851 | 0.0620 | 0.0437 | 0.0315 | 0.0140 | 0.0095 |
| | detail | 0.66 | 1.00 | 0.86 | 0.67 | 0.58 | 0.49 | 0.46 |
| | specks | 166 | 15475 | 8441 | 3750 | 1312 | 51 | 5 |

What it says:

- **The JPEG's detail number is not comparable.** Above 1 at low ISO
  means its in-camera sharpening adds high-pass the raw does not have
  (1.47 at ISO 200). Only the darktable columns compare with each other.
- **ISO 200: the new mode costs texture for nothing.** Old mode at its
  defaults already reaches the JPEG's noise level with 99% of the
  texture; the new mode at the same noise (0.75) keeps 95%. Visually the
  ISO 200 tiles are hard to tell apart.
- **ISO 250-1000: the new mode removes much more noise and all specks,
  at 5-10% less texture.** Many of these are f/1.4 shots whose "textured"
  tiles are out-of-focus background, where much of the high-pass is
  noise; there the new mode and the JPEG are both smooth and old mode
  keeps grain (2x crops, `iso200_800_texture_zoom.jpg`). The detail
  number overstates the loss on such tiles; a noise-corrected version
  (subtracting the flat tiles' noise in quadrature) gave the same
  ranking, within 0.01-0.02.
- **ISO 6400 and up (4 images, P1378616 among them):** as in sessions
  8-10, specks go from thousands to tens and the flat areas get cleaner
  than the JPEG's. At the JPEG's noise level (strength about 1.0) the
  new mode keeps about 0.55 of the textured high-pass against the JPEG's
  0.66, which includes sharpening.
- **New problem at ISO 25600 (P1378610, P1378612): color loss.** The new
  mode washes out color variation in texture, such as purple leaves and
  green grass, which old mode (noisy) and the JPEG (Vivid) keep.
  Chroma detail is removed at all scales at this noise level (session 6),
  and the guide only restores chroma that follows luma texture. Not
  measured; seen in the tile montages.
- **Strength:** to match the JPEG's noise, the new mode needs about 0.75
  at ISO 200, 0.8-0.9 at 250-1000 and 1.0-1.1 at 6400 and up. The
  measured-noise mode was meant to make strength mean the same at every
  ISO, so this is a sign that its noise estimate is off at low ISO.

Why low ISO costs texture, tested on 20 images (10 at ISO 200, 10 at
640-1000), strength 0.9:

- Not despeck and not Wiener: turning off either or both changes detail
  by 0.01 at most.
- **The noise estimate.** The block 10th percentile counts faint
  structure as noise when the noise is low. At ISO 200 the estimated
  scale-1 luma noise is 0.54-0.77 of the finest band's (P1378441,
  P1378497, P1378726), against 0.36 where noise dominates (P1378616,
  ISO 20000, and P1378294, ISO 800); at scale 3, 0.21-0.26 against 0.09.
  Demosaic should give the noise the same shape at every ISO.
  `DT_DN_BNSHAPE` caps each band's estimate at P1378616's shape (min mode,
  `DT_DN_BNSHAPEMODE=set` replaces it): ISO 200 detail 0.93 to 0.96 at
  0.9 and 0.90 to 0.95 at 1.1, noise up by 15-20%. No change at 640-1000
  and above, where the estimate already has that shape.

Not done: a fixed shape is one camera and one demosaic; it would have to
come from the profile or from a measurement at a known noise level. The
color loss at very high ISO is unexplored. OpenCL, other cameras.

Montages for 8 images, the 2x texture crops and the per-image table are
in `C:\temp\denoise\compare\holiday\`. The renders are in
`/tmp/hol/run` (1.3 GB, tiles only).

## Session 12: the noise shape is fixed, the low-ISO loss is elsewhere

`shape_log.py` logs the per-scale noise estimates on every image, relative
to scale 0, with capture sharpening on and (28 images) off:

- **ISO 640 and up (22 images): one shape.** Scale-1 luma 0.379 of scale
  0, scale 2 0.187, scale 3 0.099 (chroma 0.72-0.76, 0.46-0.49,
  0.25-0.27), the 10%-90% range within a few percent at scales 1-2.
  Capture sharpening does not change it (identical to three decimals),
  nor does the image. ISO 6400+ adds noise at scales 4-6 that the others
  do not have, possibly low-frequency (pattern) noise; four images only.
- **ISO 200: scale-1 luma 0.57 median, 0.44-0.74 across images**, scale
  3 0.25. The estimate there includes image structure, as session 11
  suspected.

`DT_DN_BNSHAPEREL=1` makes `DT_DN_BNSHAPE` relative: each scale is capped
at the median shape above times this image's own scale-0 estimate, so it
needs no absolute level. On all 79 images, strength 0.9:

| ISO | | new 0.9 | shape cap 0.9 | old default |
|---|---|---|---|---|
| 200 | noise | 0.0040 | 0.0043 | 0.0042 |
| | detail | 0.93 | 0.95 | 0.99 |
| 250-500 | noise | 0.0083 | 0.0095 | 0.0143 |
| | detail | 0.93 | 0.93 | 0.98 |
| 640-1000 | | unchanged | | |

So the cap is right but small: at ISO 200 it trades a little noise for
two points of detail, and the new mode is still behind old mode.

What else was tried at ISO 200 (10 images, strength 0.75, old mode at
noise 0.0037, detail 0.987):

| variant | noise | detail |
|---|---|---|
| session 10 setting | 0.0039 | 0.945 |
| per-channel exponents | 0.0038 | 0.955 |
| no guide | 0.0039 | 0.939 |
| window r 4 | 0.0038 | 0.945 |
| no local thresholds (session 6 global BayesShrink) | 0.0044 | 0.949 |

None closes the gap, and session 11 already ruled out despeck and Wiener.

Where the texture goes (`holiday_bands.py`: Lab L energy per spatial
band, relative to no denoise, flat tiles | textured tiles):

| ISO | variant | fine 0-1 px | mid 1-3 px | coarse 3-8 px |
|---|---|---|---|---|
| 200 | old | 0.68 \| 1.00 | 0.62 \| 0.99 | 0.89 \| 1.00 |
| | new 0.75 | 0.69 \| 0.93 | 0.72 \| 0.94 | 0.87 \| 0.98 |
| | JPEG | 1.02 \| 1.24 | 0.94 \| 1.32 | 1.02 \| 1.21 |
| 250-500 | old | 0.71 \| 0.97 | 0.54 \| 0.98 | 0.63 \| 1.00 |
| | new 1.1 | 0.32 \| 0.69 | 0.24 \| 0.90 | 0.26 \| 0.97 |
| 640-1000 | old | 0.72 \| 0.88 | 0.53 \| 0.95 | 0.50 \| 0.99 |
| | new 1.1 | 0.33 \| 0.40 | 0.30 \| 0.86 | 0.37 \| 0.96 |
| | JPEG | 0.32 \| 0.68 | 0.49 \| 1.14 | 0.76 \| 1.15 |
| 6400+ | old | 0.78 \| 0.88 | 0.60 \| 0.87 | 0.69 \| 1.00 |
| | new 1.1 | 0.19 \| 0.24 | 0.22 \| 0.60 | 0.43 \| 0.85 |
| | JPEG | 0.21 \| 0.28 | 0.28 \| 0.74 | 0.60 \| 1.05 |

- **At ISO 200 old mode is the better design**: it takes the same share
  of the fine noise out of flat areas as the new mode and leaves texture
  untouched in every band. Its fine-scale luma threshold is a small
  fraction of the noise (session 5's misnormalization), and a small soft
  threshold barely touches coefficients well above it. The new mode's
  local rules (Wiener or soft, any window) shrink texture whose fine-band
  energy is only a few times the noise, which at ISO 200 is most
  texture.
- **The camera does no fine-scale noise reduction at ISO 200** (flat fine
  band 1.02); from ISO 640 it removes about as much fine noise as the new
  mode at 1.1 (0.32-0.33 against 0.33) and keeps more mid-band texture.
- At ISO 640-1000 the new mode's textured tiles lose 60% of the fine band,
  the JPEG's 32%. Many of these tiles are out-of-focus (session 11), so
  part of that is noise; the mid band (0.86 against 1.14 for the
  sharpened JPEG) is the safer comparison.

Conclusion for the defaults: below about ISO 400 the new mode should do
less than old mode, not more, and the strength that matches the JPEG
rises with ISO. A real mode would need an ISO- or noise-dependent
strength, or a gentler rule (a small fixed soft threshold) where the
noise is low. Not tried.

## Session 13: "preserve shadows" 0.5 was the hidden cost

Subset: the 10 ISO 200 and 10 ISO 640-1000 images of session 11 plus the
4 above ISO 6400. `holiday_cmp.py` prints, per variant, Lab L energy in
the fine (0-1 px) and mid (1-3 px) bands on flat | textured tiles,
relative to no denoise, plus flat-tile specks and chroma.

**A gentler luma rule does not help.** `DT_DN_BNLUMAK=k` replaces the
luma Wiener step with a soft threshold at k times the band noise
(`DT_DN_BNLUMAW=w` mixes the two). At ISO 200, k 0.5 gives flat 0.69 |
texture 0.90 in the fine band, the same trade as Wiener at 0.75 (0.70 |
0.91); larger k is worse on both. Old mode has 0.67 | 0.99.

**What does help: darktable's inferred "preserve shadows"** instead of
the 0.5 used since session 4. The new mode's sessions 6-12 all ran with
shadows 0.5 (chosen then to reduce old mode's specks). darktable infers
it from the profile (`infer_shadows_from_profile`, 1.34 at ISO 200, 0.94
at ISO 20000 for the G9). Same everything else (one exponent, r 8,
Wiener luma, leave-block-out 1, despeck 2, guide, shape cap), `bnwi` in
`variants_xmp.py`:

| ISO | variant | fine flat \| tex | mid flat \| tex | specks | chroma |
|---|---|---|---|---|---|
| 200 | old | 0.67 \| 0.99 | 0.55 \| 0.99 | 0 | 0.43 |
| | shadows 0.5, 1.1 | 0.53 \| 0.85 | 0.51 \| 0.90 | 0 | 0.45 |
| | inferred, 0.6 | 0.60 \| 0.95 | 0.59 \| 0.98 | 0 | 0.46 |
| | inferred, 1.0 | 0.11 \| 0.93 | 0.24 \| 0.97 | 0 | 0.42 |
| 640-1000 | old | 0.71 \| 0.88 | 0.52 \| 0.95 | 20 | 0.31 |
| | shadows 0.5, 1.1 | 0.29 \| 0.38 | 0.27 \| 0.84 | 0 | 0.26 |
| | inferred, 0.75 | 0.44 \| 0.67 | 0.38 \| 0.91 | 0 | 0.27 |
| | inferred, 1.0 | 0.10 \| 0.50 | 0.08 \| 0.87 | 0 | 0.25 |
| | JPEG | 0.32 \| 0.68 | 0.48 \| 1.13 | 0 | 0.47 |
| 6400+ | old | 0.78 \| 0.88 | 0.60 \| 0.87 | 8441 | 1.67 |
| | shadows 0.5, 1.1 | 0.19 \| 0.24 | 0.22 \| 0.60 | 51 | 0.90 |
| | inferred, 1.0 | 0.13 \| 0.43 | 0.11 \| 0.70 | 144 | 0.94 |
| | inferred, 1.1 | 0.06 \| 0.32 | 0.07 \| 0.65 | 29 | 0.92 |
| | JPEG | 0.21 \| 0.28 | 0.28 \| 0.74 | 166 | 1.39 |

- With the inferred value, flat areas get much cleaner for the same
  texture at every ISO: at ISO 200 and strength 1.0 the fine-band noise
  left in flat areas falls from 0.53 to 0.11 while texture keeps 0.93,
  and at ISO 6400+ the new mode keeps more fine texture than the JPEG
  (0.43 against 0.28) with less noise in flat areas (0.13 against 0.21).
- Most likely reason, not measured directly: with a transform exponent
  too far from the noise model, the transformed noise is not uniform
  across brightness, and a single measured level per band is wrong in
  darker or brighter parts. Specks, the reason for 0.5 in session 4, are
  now handled by despeck and Wiener (144 at strength 1.0, 29 at 1.1,
  against the JPEG's 166).
- ISO 200 is still the one band where old mode keeps the most texture
  at its flat-area noise (0.99 against 0.95 at strength 0.6), but the
  gap is down from 5-9 points to 4, and at strength 1.0 the new mode
  trades 6 points of texture for flat areas 6x cleaner.
- Visually (montage of 5 images, not kept): at ISO 25600 the inferred
  setting keeps more of the color in leaves and grass than shadows 0.5,
  so it explains part of session 11's color loss, but leaves fine dark
  grain in dark textured areas at strength 0.75-1.0. P1378616's feathers
  at 1.0 are closer to the JPEG than with shadows 0.5. The textured-tile
  fine band at high ISO still holds some leftover noise, so 0.43 against
  the JPEG's 0.28 overstates the texture kept. ISO 200 and 800 look alike in all
  variants at 100%.

Also changed: `holiday.py` writes full renders as uncompressed 16-bit
TIFF (same pixels, 14.4 s to 11.8 s per render and 1.2 s to 0.2 s per
tile cut). It can render measured-noise variants as crops of the tiles
with the full frame's noise passed in (`HOLIDAY_TILES=1`), but with r 8
those do not match full frames (coarse-scale windows reach past the 300
px margin), so it is off.

Strength for this setting, matching old mode's flat-area noise or the
JPEG's: about 0.6 at ISO 200, 0.75 at 640-1000, 1.0 at 6400 and up.
That still rises with ISO, less steeply than before; whether it should
be automatic is open.

## Session 14: the user's own workflow, raw neural denoise and Topaz

Five images in `C:\temp\denoise\workflow` (`GUIDE.txt` there), each as
the user's default render (their history: color balance rgb with
saturation +0.2, shadows +0.25; demosaic LMMSE with capture sharpening
radius 0.87; denoise (profiled) "Denoise chroma", wavelets Y0U0V0 at
strength 1.2 with the luma curve at 0, so chroma only), with darktable's
raw neural denoise at 25, 50 and 75 instead, and for the three high-ISO
ones Topaz DeNoise AI 3.7.1 on the default export (P1378607 Low Light,
sharpness 20, recover detail 21; P1378610 and P1378616 Severe Noise,
sharpness 100). The user's notes: at ISO 200 and 800 nothing on top of
the chroma-only preset was worth it in Topaz; a little luma grain looks
crisper. Their darktable is their own branch (`master-plus-my-fixes`).

`workflow.py` renders, from the user's own XMP with this build: their
history unchanged (a check), with denoise (profiled) off, and with it
replaced by the session 13 setting at two strengths per ISO. Tiles are
chosen as in `holiday.py`. My render of their default differs from their
export by an RMSE of 5.5%, mostly a large ring pattern over the frame
(lens correction or vignetting in their branch, not examined); Lab L in
the fine and mid bands matches within 1%, chroma does not (2.78 against
3.35 on P1378616's flat tiles), so comparisons below use L only and are
relative to my "denoise off" render.

Lab L energy relative to no denoise, flat | textured tiles:

| image | version | fine flat \| tex | mid flat \| tex | flat specks |
|---|---|---|---|---|
| P1378395 ISO 200 | their default | 1.00 \| 1.01 | 1.00 \| 1.00 | 19510 |
| | neural 50 | 0.69 \| 0.75 | 0.98 \| 0.98 | 9487 |
| | new 0.75 | 0.88 \| 0.88 | 0.94 \| 0.96 | 15142 |
| P1378550 ISO 800 | neural 50 | 0.64 \| 0.68 | 0.93 \| 0.97 | 3832 |
| | new 0.9 | 0.63 \| 0.70 | 0.83 \| 0.90 | 3528 |
| P1378607 ISO 6400 | neural 50 | 0.37 \| 0.56 | 0.43 \| 0.80 | 0 |
| | neural 75 | 0.14 \| 0.28 | 0.22 \| 0.70 | 0 |
| | Topaz | 0.27 \| 0.46 | 0.33 \| 0.79 | 0 |
| | new 0.9 | 0.36 \| 0.41 | 0.35 \| 0.69 | 0 |
| P1378610 ISO 25600 | neural 75 | 0.18 \| 0.30 | 0.28 \| 0.75 | 2592 |
| | Topaz | 0.12 \| 0.28 | 0.25 \| 0.80 | 340 |
| | new 1.0 | 0.11 \| 0.19 | 0.18 \| 0.56 | 1428 |
| P1378616 ISO 20000 | neural 75 | 0.15 \| 0.32 | 0.18 \| 0.82 | 38 |
| | Topaz | 0.11 \| 0.31 | 0.08 \| 0.93 | 0 |
| | new 1.0 | 0.14 \| 0.22 | 0.14 \| 0.65 | 244 |

(The speck count is high at low ISO because it counts fine texture and
grain.)

- **At the same flat-area noise, the neural denoise keeps more mid-band
  texture than the new mode at every ISO** (P1378550: 0.97 against 0.90
  with the same fine-band noise; P1378616: 0.82 against 0.65), and
  Topaz more still at high ISO (0.93 on P1378616, with sharpening 100).
  The new mode is last of the three denoisers on this measure in the
  user's workflow.
- Visually (2x crops of the textured tiles, not kept): Topaz is the
  cleanest and crispest, with strong edges and local contrast, and on
  P1378607 bark it draws brush-stroke-like texture that is not in the
  raw. Neural 75 is clean and soft, colors kept. **The new mode leaves
  fine grain and magenta/green colored specks in dark textured areas**,
  amplified here by the user's +0.25 shadow saturation. At ISO 200 and
  800 all versions look alike at 100%, as the user found.
- The colored specks are not the chroma guide (gone with `BNCGUIDE`
  off: unchanged), not luma-only Wiener (Wiener on all channels:
  unchanged) and not the inferred "preserve shadows" (0.5 instead:
  worse). Not found yet.

**Addendum: the render difference is the lens module.** The user's
exports came from their branch at `3ad3ebf6de` (upstream master at
`71a00aad99`, 46 commits newer than this branch's base `46908385e6`,
with `rw2-tca-pr` merged: Panasonic chromatic aberration correction from
the RW2 metadata, in `src/common/exif.cc` and `src/iop/lens.cc`), built
and rendered on Windows. Built from that commit in a separate worktree
(`/home/smuj/git/darktable-3ad3ebf6de`, its own `build/`) and run under
WSL, their default history reproduces their export to an RMSE of 0.26
and at most 11 of 65535 (P1378616, P1378395); the remainder is
presumably the platform (Windows build, possibly OpenCL, against CPU
under WSL), not examined. With the lens module off, this branch's build
and theirs render byte-identically, so the ring pattern and the chroma
difference are the metadata CA correction alone; the 46 upstream
commits change nothing here. `denoiseprofile.c` is the same in both
trees, and `bandnoise.patch` applies to theirs unchanged.

Rerun of `workflow.py` with their build and the patch (`BUILD=` the
worktree's build): their default now matches exactly in chroma as well
(P1378616 flat tiles 3.35 against 3.35, was 2.78). The L-band numbers
above change by at most 0.02 (P1378607 textured fine band), so the
conclusions stand. Flat | textured chroma, now comparable: P1378616
neural 75 1.48 | 3.91, Topaz 2.17 | 3.96, new 1.0 2.04 | 3.97;
P1378607 neural 75 0.30 | 3.73, Topaz 0.08 | 1.16, new 1.0 0.47 | 4.16.

So, against the two learned denoisers in the user's own workflow, the
measured-noise mode does not win at any ISO. It does beat old mode
(sessions 11-13) and the user's chroma-only preset at high ISO. The
user's verdict that neural restore is "nothing like Topaz" is borne out
on detail; on these numbers neural 75 is closer to Topaz than the new
mode is.

Renders and montages: `C:\temp\denoise\compare\workflow\` (tile
montages, 2x crops, the new mode at strength 1.0 for the three high-ISO
images); full renders in `/tmp/wf/run` (2.4 GB).

## Session 15: fixing the Y0 row, rendered from the user's history

`y0fix.patch` (switch `DT_DN_Y0FIX=1`) sets the Y0 row of
`set_up_conversion_matrices` to 1/(sqrt(3) wb_c), the unit-variance row
its comment describes, instead of sqrt(3) sum(1/wb) / wb_c
(`denoiseprofile.c:1311`). The old row is larger by 3 sum(1/wb), about 6x
for this file. Unchanged on upstream master `e4f691d8f7`. Applied to the
user's build (`3ad3ebf6de`); `y0fix.py` renders P1378616 from
`P1378616_1_default.xmp` (`/tmp/y0`, montage and JPEGs in
`C:\temp\denoise\compare\y0fix\`).

Tile stats (fine and mid Lab L energy, chroma spread; none = denoise off):

| version | flat_0 fine | flat_0 chroma | tex_0 mid | tex_0 chroma | tex_1 chroma |
|---|---|---|---|---|---|
| none | 0.0641 | 4.40 | 0.0485 | 4.72 | 7.09 |
| their export | 0.0641 | 3.30 | 0.0480 | 3.42 | 6.48 |
| their history | 0.0641 | 3.30 | 0.0480 | 3.42 | 6.48 |
| their history, fix | 0.0641 | 3.01 | 0.0481 | 3.09 | 6.24 |
| module defaults | 0.0551 | 2.15 | 0.0462 | 2.64 | 6.00 |
| module defaults, fix | 0.0103 | 0.96 | 0.0154 | 1.56 | 2.61 |

- In the user's chroma-only preset (Y0 curve at 0, so the luma threshold
  is 0) the fix still lowers chroma spread by 4-10% at unchanged luma.
  The wavelet decomposition is edge-aware, with weights from the 3D
  distance in Y0U0V0 (`dn_weight`, `src/common/eaw.c:264`); the
  oversized Y0 makes luma noise dominate that distance, so the old row
  also weakens chroma smoothing. Visually a small change.
- At the module's defaults the fix leaves 5-7x less luma band energy on
  the flat tiles (fine 5.4x, mid 7.0x less) and the result is plastic, with bright specks left in flat areas. The 2.5
  Y0U0V0 compensation, `adjt` 8 and the default curves are tuned around
  the old row, so a real fix is a retune of luma strength, not this line
  alone, and needs a params version.

Then with the 2.5 Y0U0V0 compensation removed as well (`DT_DN_Y0COMP=1`,
CPU and OpenCL paths; OpenCL checked on PoCL later, see What is not
claimed here), against module
defaults in RGB mode, which the 2.5 was added to match (`e8ba78b89a`,
2021, a year after the row: the 1/wb weighting came in `2447cd0b68`,
the sqrt(3) and the unit-variance comment that make it 3 sum(1/wb) too
large in `2a1da03998`, both 2020-01-15):

| version | flat_0 fine | flat_0 mid | flat_0 chroma | tex_0 mid | tex_1 mid | tex_1 chroma |
|---|---|---|---|---|---|---|
| module defaults | 0.0551 | 0.0210 | 2.15 | 0.0462 | 0.0442 | 6.00 |
| defaults, fix, comp. 1 | 0.0449 | 0.0144 | 1.78 | 0.0400 | 0.0359 | 5.59 |
| defaults, RGB mode | 0.0424 | 0.0145 | 7.07 | 0.0404 | 0.0368 | 8.51 |
| their history, fix | 0.0641 | 0.0245 | 3.01 | 0.0481 | 0.0454 | 6.24 |
| their history, fix, comp. 1 | 0.0641 | 0.0244 | 3.01 | 0.0480 | 0.0455 | 6.31 |

- With the fixed row and no compensation, Y0U0V0 luma lands on RGB
  mode's luma within 1-9% on every tile (mid band within 3%, fine band
  5-9% above it), which is what the 2.5 was
  for. It denoises luma more than today's defaults and is not plastic.
- Chroma comes out lower than today's defaults although its scaling
  drops 2.5x: the chroma detail is discarded at the threshold floor
  either way (session 5), and the smaller Y0 lets the edge-aware weights
  smooth chroma further. In the user's chroma-only preset the
  compensation makes no measurable difference.
- RGB mode's chroma spread is above denoise-off, from a green cast in
  the dark areas (visible in the montage); not looked into.
- With switches off the render is byte-identical to before (`dflt`).
- So on this file both the 2.5 and the row can go together, `adjt` 8
  (`c2051d2d81`, 2013, which raised an earlier factor 2 from
  `00fa1ddae2`; shared with RGB mode) stays. One file, one ISO, one demosaic.

## Session 16: the Y0 row fix on 15 cameras from raw.pixls.us

`rpu_pick.py` lists raw.pixls.us samples whose camera has a darktable
noise profile (`data/noiseprofiles.json`, exact maker/model match;
full-size raws only) and takes the highest-ISO sample per camera. The
integration test images (`src/tests/integration/images`) are ISO 50-250
apart from `mire1.cr2` (EOS 40D, 1600, a test chart), so they were not
used. Picked: 15 cameras, ISO 1600-32000, from Canon, Nikon, Sony,
Fujifilm (one X-Trans), Panasonic, Pentax and Olympus (raws in
`C:\temp\denoise\rpu\raw\`). `rpu_y0.py` renders each at
darktable's auto-applied defaults plus one denoise (profiled) entry at
the module's defaults: off, Y0U0V0 as shipped, Y0U0V0 with
`DT_DN_Y0FIX=1 DT_DN_Y0COMP=1`, and RGB mode. Tiles picked on the
denoise-off render. Results in `C:\temp\denoise\compare\rpu\`.

Ratios to denoise off (flat tiles' fine band, textured tiles' mid band,
chroma spread over all tiles):

| camera | ISO | flat fine: shipped / fix / RGB | tex mid | chroma |
|---|---|---|---|---|
| Canon EOS R50 | 32000 | 0.80 / 0.54 / 0.53 | 0.95 / 0.76 / 0.77 | 0.49 / 0.38 / 0.64 |
| Nikon D5600 | 12800 | 0.81 / 0.46 / 0.35 | 1.00 / 0.96 / 0.97 | 0.32 / 0.22 / 0.40 |
| Sony ILCE-7C | 12800 | 0.78 / 0.32 / 0.20 | 0.82 / 0.65 / 0.66 | 0.87 / 0.87 / 0.87 |
| Fujifilm X70 | 6400 | 0.81 / 0.60 / 0.52 | 0.99 / 0.99 / 0.99 | 0.48 / 0.43 / 0.65 |
| Nikon 1 J5 | 6400 | 0.79 / 0.40 / 0.26 | 0.80 / 0.35 / 0.30 | 0.24 / 0.18 / 0.36 |
| Panasonic DC-S5 | 6400 | 0.78 / 0.43 / 0.35 | 0.95 / 0.85 / 0.87 | 0.39 / 0.35 / 0.52 |
| Canon EOS M3 | 5000 | 0.83 / 0.52 / 0.36 | 0.93 / 0.75 / 0.74 | 0.45 / 0.39 / 0.53 |
| Fujifilm X-T10 | 4000 | 0.86 / 0.64 / 0.35 | 1.00 / 0.99 / 0.99 | 0.60 / 0.55 / 0.72 |
| Canon EOS 77D | 3200 | 0.77 / 0.35 / 0.20 | 0.85 / 0.67 / 0.65 | 0.32 / 0.28 / 0.40 |
| Panasonic DC-G9 | 3200 | 0.75 / 0.41 / 0.33 | 0.97 / 0.89 / 0.89 | 0.23 / 0.16 / 0.38 |
| Panasonic DC-S1RM2 | 3200 | 0.63 / 0.08 / 0.03 | 0.99 / 0.97 / 0.98 | 0.49 / 0.46 / 0.48 |
| Pentax K-7 | 3200 | 0.89 / 0.67 / 0.47 | 0.93 / 0.76 / 0.73 | 0.39 / 0.30 / 0.67 |
| Pentax K-x | 2000 | 0.79 / 0.22 / 0.14 | 0.88 / 0.66 / 0.68 | 0.27 / 0.20 / 0.26 |
| Nikon D7200 | 1600 | 0.78 / 0.31 / 0.20 | 0.95 / 0.75 / 0.77 | 0.37 / 0.33 / 0.40 |
| Olympus E-PL1 | 1600 | 0.87 / 0.69 / 0.48 | 0.98 / 0.96 / 0.97 | 0.59 / 0.53 / 0.73 |

- As shipped, the default leaves 63-89% of the fine luma noise on flat
  areas on every camera: the oversized Y0 row is not G9-specific.
- With the fix and no 2.5, the mid band on textured tiles matches RGB
  mode's ratio to denoise-off within 0.03 on 14 of 15 cameras (Nikon 1
  J5: 0.35 against 0.30), within 3% relative on 12 (also not the D7200
  and K-7); median fix/RGB 1.00. On flat areas it leaves more fine grain
  than RGB mode (median 1.45x RGB's residual). Chroma is lower than as
  shipped on all 15 (median 0.88x; the ILCE-7C only 0.8% lower) and at
  or below RGB mode on all.
- Visually, matching RGB mode's luma smoothing is too much for fine
  texture at the module's default strength: the D7200 fur and the K-x
  surface come out painterly in both. So the 2.5 can go with the fix,
  but the default strength for the fixed mode is a separate choice.
- The R50 at ISO 32000 keeps dark specks after the fix (session 4).
- `-d pipe` runs (by the reviewer below) confirm that darktable matched
  a real noise profile for all 15 cameras and that the pipe runs
  temperature, demosaic, denoiseprofile, colorin. The script bypasses
  `reload_defaults()` and hardcodes `compensate_hilite_pres` 0; none of
  these 15 raws has a highlight-preservation ISO shift, but a wider set
  could. Not checked: anything beyond one sample per camera; OpenCL.
- The metrics are post-pipeline Lab band energies and chroma spread,
  which mix noise and texture. "Matches RGB mode" holds for the mid-band
  metric only, and the texture judgement is visual.

Independent review (gpt-reviewer agent, after commit `84b8d4d536`):
claims about the row, the unit-variance U0/V0 rows, the fallback, the
edge-aware chroma effect and the strength-migration argument verified by
arithmetic and code reading; the patch renders pixel-identical with the
switches unset (PFM `cmp` against an unpatched build). Corrections it
asked for are applied above. It also noted that `DT_DN_Y0COMP` set to an
empty, invalid or zero value divides by zero (experiment only), and that
maintainers may ask for covariance-aware normalization, since demosaic
correlates the channels and even the fixed row is not unit-variance on
real data.

## Session 17: per-channel transform exponents, like-for-like

Hypothesis (Round 3 triage A): the "whitebalance-adaptive transform"
(`wb_adaptive_anscombe`, on by default, `5c4d6750ba`, 2019) gives each
channel its own exponent and scale, p_c = shadows + 0.1 log(in_scale /
wb_c) (`denoiseprofile.c:1497`, `:2326`), applied before the Y0U0V0
matrix (`:1155-1158`). The matrix comment (`:1318-1322`) keeps U0 and V0
unadapted so that they cancel the signal; unequal exponents break that,
so a gray texture leaks into chroma, which is then removed: the rock
tint of session 10. Session 10's toggle-off comparison also changed the
matrices and the strength mapping.

`wbexp.patch` (on top of `y0fix.patch`, switch `DT_DN_WBEXP=1`, CPU and
OpenCL, the latter checked on PoCL later) sets all three exponents from the mean
coefficient, as toggle-off does, and leaves the per-channel matrices.
Switched off, PFM byte-identical to an unpatched build (G9 sample with
capture sharpening). `rpu_wbexp.py` renders as shipped (`ship`), `eq`
(the switch) and `off` (toggle off), each with and without capture
sharpening (demosaic radius 0 so darktable autotunes it, `_cs`), and
measures per tile the chroma that follows the luma texture in the 1-16
px band: "locked" = 100 sqrt((corr(L,a) sd_a)^2 + (corr(L,b) sd_b)^2),
computed in python (`tradeoff.rock_chroma`'s `-fx` product quantizes at
Q16 and gave |corr| > 1 on flat tiles). Capture sharpening only
autotunes on an unaltered history (`src/iop/demosaic.c:925`); the XMPs
carry equal basic and current history hashes for that, checked to
change nothing else. Results in `C:\temp\denoise\compare\wbexp\`.

At the module's defaults (strength 1, 15 cameras), eq against ship:
median flat-tile chroma 0.97x, flat-tile locked chroma 0.82x but tiny in
absolute terms, textured-tile locked chroma 1.00x, fine luma 1.01x.
Nothing visible.

At strength 3, P1378616 (ISO 20000, with session 10's rock and wall as
fixed tiles) and six cameras:

| tile | version | fine luma | chroma | locked | corr(L,a) | specks |
|---|---|---|---|---|---|---|
| rock | ship | 0.0057 | 0.96 | 0.238 | +0.58 | 888 |
| rock | eq | 0.0053 | 0.92 | 0.135 | +0.29 | 715 |
| rock | off | 0.0030 | 0.85 | 0.108 | +0.43 | 13 |
| wall | ship | 0.0032 | 0.11 | 0.021 | +0.98 | 626 |
| wall | eq | 0.0029 | 0.08 | 0.001 | +0.29 | 472 |
| wall | off | 0.0006 | 0.07 | 0.000 | +0.11 | 14 |

- On P1378616 one exponent removes 43% of the texture-locked chroma on
  the rock and nearly all of it on the wall, at the same luma and chroma
  level: the mechanism holds like-for-like. Visually the rock's faint
  teal speckle turns more neutral; a subtle difference.
- On the six other cameras at strength 3 the textured tiles' locked
  chroma changes by -9% to +5% (G9 ISO 3200 sample -8% and -9%).
- Specks barely depend on the exponents (rock 888 to 715). Toggle-off's
  drop to 13 comes with half the fine luma: its other effects denoise
  luma harder, so session 10's speck result was mostly not the
  exponents.
- The user's chroma-only preset has "preserve shadows" 0, which clamps
  every p_c to 0 when the coefficients are at least 1, so all channels
  already share one exponent there.
- Verdict: a real inconsistency with the matrix's design, but its effect
  is small except at very high ISO, strong white balance, high strength
  and neutral texture. Not worth an issue of its own; worth a sentence
  if the Y0U0V0 conversion is reworked for #23265 (the same params
  version could use one exponent in Y0U0V0 mode). Posted as a comment
  on #23265 (text as drafted, no image: the side-by-side shows no
  visible difference at 100%).

Capture sharpening at the module's defaults (input to triage B): flat
fine luma relative to the unsharpened, undenoised render rises above 1.0
on 8 of 15 cameras (R50 0.80 to 1.45, M3 0.83 to 1.63, ILCE-7C 0.78 to
1.38): the default then leaves more grain than an unsharpened image
without denoise. Speck counts rise 1.1-3.7x. It depends strongly on the
camera and the autotuned values (G9 sample unchanged at 0.75, autotuned
radius 0.61, threshold 0.45). The exponent switch changes it by under
1% (median; at most 4.6%). These speck counts are over all tiles;
session 18 counts flat tiles only.

## Session 18: capture sharpening's threshold at high ISO

Capture sharpening (demosaic) only sharpens where a 21-pixel local
sqrt(variance / mean) of luminance exceeds a sigmoid threshold set by
`cs_thrs` (`_modify_blend`, `src/iop/demosaicing/capture.c:769`; the
raw sigmoid weight is 0.5 at log(1 + sqrt(var/mean)) = 0.3 cs_thrs^2 -
0.0125, before the clip mask, blur and merge). The autotuned `cs_thrs`
comes from EXIF ISO clamped to 100-1000 plus raw white point
adjustments (`_get_variance_threshold`, `:49-77`; its comment calls it
a rough estimate for ISO 50-1000 and "automatic noise detection" is a
TODO at `:32`), so above ISO 1000 it is fixed for a given white point:
0.45, 0.37 or 0.35. The noise profile is not used. Upstream master
behaves the same (it only dropped the fast-math pragmas). The GUI
tooltip already suggests raising the threshold for dark or noisy
images (`src/iop/demosaic.c:2206-2210`).

`csmask.patch` (user's build, `DT_CS_DUMP=<file>`) writes the
sharpening mask and its luminance as PFM and prints the mask's mean
weight and the fraction of pixels above 0.5; unset, nothing changes
(semantics; byte identity not checked). `rpu_cs.py` and `rpu_cs2.py` (written by the
render agent, `.kiro/agents/dt-render-runner.json`, claude-sonnet-5.5)
render the 15 raw.pixls.us cameras plus P1378616 with capture
sharpening at the autotuned radius and swept thresholds, with denoise
off and at the module's defaults, on session 17's tiles. Results in
`C:\temp\denoise\compare\cs\` and `cs\fine\`.

- At the autotuned threshold the mask's mean weight is 0.16-99.9% of
  the frame at ISO 1600+, at least 15% on 14 of 16 (R50 at 32000:
  99.9%, M3 at 5000: 79%; Pentax K-7 14.8%, K-x 0.16%). Flat-tile fine
  luma rises to 1.0-1.77x the unsharpened render and specks up to 18.5x;
  with denoise at its defaults the flat-tile fine luma is above the
  undenoised, unsharpened image's on 8 of 16 files (K-7 borderline,
  1.049).
- At 0.6 the mean mask weight is at most 2% on 12 of 16 files (rounds
  to 0-2% on 14), so sharpening is effectively off. In between, `rpu_cs2.py` splits each
  tile into edge pixels (top 15% gradient of the denoised render) and
  flat pixels (bottom 50%) and compares high-pass RMS with the
  unsharpened reference. Best threshold with flat gain <= 1.05, eight
  files:

| file | ISO | green a | auto | best | edge / flat gain at best | at auto |
|---|---|---|---|---|---|---|
| Fujifilm X-T10 | 4000 | 1.98e-5 | 0.35 | 0.45 | 1.29 / 1.04 | 1.43 / 1.26 |
| Fujifilm X70 | 6400 | 2.14e-5 | 0.35 | 0.40 | 1.22 / 1.02 | 1.34 / 1.18 |
| Canon EOS 77D | 3200 | 8.98e-5 | 0.35 | 0.50 | 1.16 / 1.01 | 1.75 / 1.65 |
| Sony ILCE-7C | 12800 | 1.04e-4 | 0.35 | 0.45 | 1.25 / 1.03 | 1.75 / 1.62 |
| Canon EOS M3 | 5000 | 1.62e-4 | 0.37 | 0.55 | 1.15 / 1.02 | 1.86 / 1.81 |
| G9 P1378616 | 20000 | 2.18e-4 | 0.45 | 0.50 | 1.19 / 1.05 | 1.34 / 1.18 |
| Nikon 1 J5 | 6400 | 2.54e-4 | 0.45 | 0.55 | 1.05 / 1.01 | 1.56 / 1.41 |
| Canon EOS R50 | 32000 | 4.62e-4 | 0.35 | 0.65 | 1.18 / 1.04 | 1.54 / 1.53 |

  (denoise off; denoise on gives the same thresholds within 0.05.)
- A threshold 0.05-0.30 above the autotuned one stops the noise
  sharpening and keeps 9-69% of the edge high-pass gain (X-T10 69%, X70
  65%, G9 56%, 77D 22%, 7C and R50 33%, M3 17%, J5 9%). The edge metric
  is high-pass RMS on the top 15% gradient pixels, so it includes noise
  and says nothing about halos; the X70's edge gain at a near-empty
  mask comes from the mask being concentrated on its strongest edges.
- The needed threshold associates with the profile's green a (Pearson
  0.86, Spearman 0.85) more than with log ISO (0.47, 0.27): the X70 at
  ISO 6400 needs 0.40, the M3 at 5000 needs 0.55. A hypothesis, not a
  formula: eight hand-picked files, 0.05 steps, a 5% tolerance that
  moves the correlation between 0.67 and 0.91, one image per camera
  (sensor size, raw mode and demosaic confounded), and green a ignores
  b, signal level, white balance and demosaic correlation.
- For the G9 in this RCD setup: ISO 3200 needs nothing (auto 0.45 adds
  no flat grain), ISO 20000 needs 0.50 without denoise and 0.55 with it.
  The user's own history is different: LMMSE, green matching, 5 color
  smoothing passes, radius 0.87, threshold 0.33
  (`P1378616_1_default.xmp`), and it was not tested; nor was ISO 6400.
- Visually (P1378616, 2x crops): at the autotuned threshold the dark
  background gets visibly more speckle under denoise; at 0.50 it does
  not, and edges stay slightly crisper than without sharpening.
- Not checked: low ISO (where the threshold formula lowers the value and
  is meant to sharpen more), a profile-based formula itself, OpenCL
  (the mask dump is CPU-only), and that capture sharpening is off by
  default (`cs_enabled` FALSE, `src/iop/demosaic.c:170`), so this
  concerns users who enable it.

Independent review (gpt-reviewer, GPT-5.6 Sol; the work above by Claude
Opus 5.5 and Sonnet 5.5): code reading and the sigmoid algebra
verified, numbers recomputed from the stored metrics; corrections
applied above (mean weight is not coverage, two table cells, the edge
retention, the correlation as a hypothesis, the G9 advice).

## Session 19: the user's own capture sharpening setting

All five workflow histories carry the same demosaic setting: LMMSE,
local green matching, 5 color smoothing passes, capture sharpening on
with radius 0.87 and threshold 0.33, pinned for every ISO, below the
autotuned 0.45 (G9, 12-bit). `rpu_cswf.py` (render agent,
claude-sonnet-5.5) renders each history unchanged except for the
threshold (and a no-sharpening reference), tiles picked on the camera
JPEG, gains relative to no sharpening. Results in
`C:\temp\denoise\compare\cs\workflow\`.

| image | ISO | mask mean at 0.33 | edge / flat gain at 0.33 | best with flat gain <= 1.05 |
|---|---|---|---|---|
| P1378395 | 200 | 0.70 | 1.77 / 1.66 | 0.55: 1.31 / 1.03 |
| P1378550 | 800 | 0.71 | 1.68 / 1.53 | 0.50: 1.31 / 1.04 |
| P1378607 | 6400 | 0.97 | 1.72 / 1.71 | 0.55: 1.05 / 1.01 |
| P1378616 | 20000 | 0.99 | 1.69 / 1.68 | 0.55: 1.17 / 1.04 |
| P1378610 | 25600 | 1.00 | 1.66 / 1.67 | 0.60: 1.13 / 1.02 |

- At ISO 6400 and up the 0.33 mask covers essentially the whole frame:
  the sky and dark backgrounds get the same sharpening as edges. The
  user's denoise is chroma-only, so this sharpened luma grain reaches the
  output untouched; it is part of why their high-ISO renders looked
  worse than the camera JPEG. Visually (P1378616, 2x crops) 0.33 turns
  the sky into coarse grain; 0.55 looks like no sharpening on the sky
  and keeps some edge crispness on feathers and grass.
- At ISO 200 the "flat" tile is meadow grass, i.e. texture, so its gain
  at 0.33 is sharpened detail, not noise. Visually 0.33 is crisper than
  the higher thresholds and looks clean; the 1.05 criterion does not
  apply there, and the user's own preference ("a little luma noise
  makes it crispier") favors keeping 0.33 at low ISO.
- Suggested for this setup: keep 0.33 up to about ISO 800, 0.55 from
  ISO 6400, 0.60 at 25600. Not measured between 800 and 6400.
- Addendum (`rpu_csmid.py`, render agent): the holiday set has only one
  image between ISO 800 and 6400 (P1378783, ISO 1000; the histogram is
  331 at ISO 200, the rest at 250-1000 and 6400+), so the raw.pixls.us
  G9 sample (ISO 3200, a test scene, tiles from its own render) was
  added; both rendered with the P1378550 history (lens correction set
  for a different lens, the same across versions). Flat-tile fine luma
  relative to no sharpening at 0.33 / 0.40 / 0.45 / 0.50: ISO 1000 1.29 /
  1.02 / 1.00 / 1.00; ISO 3200 1.64 / 1.19 / 1.02 / 1.00. The edge/flat
  split's flat class picks up the 3200 scene's fine fabric texture, so
  its flat gain stays above 1.05; the flat tiles are the better
  measure there. Rough rule for this setup: 0.33 to ISO 800, 0.45 at
  1000-3200, 0.55 from 6400, 0.60 at 25600. ISO 1600 and 4000-5000 have
  no samples.

## Session 20: raw denoise before capture sharpening

Raw denoise already runs before demosaic (`hotpixels, rawdenoise,
demosaic` in the user's module order), so it is the one classic
denoiser capture sharpening sees the result of. `rpu_rawdn.py` (render
agent, claude-sonnet-5.5) adds it at thresholds 0.005-0.03 to the
user's histories (their chroma-only denoise kept), with capture
sharpening at 0.33 and 0.55, on P1378607/616/610 with session 19's
tiles, against no sharpening and the user's neural 50 and Topaz exports
(Windows build). Results in `C:\temp\denoise\compare\cs\rawdenoise\`.

P1378616 (ISO 20000), flat-tile fine luma (noise) and textured-tile
mid luma (texture), relative to no sharpening and no raw denoise:

| version | flat fine | tex mid |
|---|---|---|
| user's setting (cs 0.33) | 1.80 | 1.18 |
| cs 0.55 | 1.02 | 1.06 |
| raw denoise 0.01, cs 0.33 | 1.31 | 1.03 |
| raw denoise 0.02, cs 0.33 | 0.86 | 0.88 |
| raw denoise 0.03, cs 0.33 | 0.53 | 0.75 |
| raw denoise 0.02, cs 0.55 | 0.53 | 0.76 |
| neural 50 (export) | 0.77 | 1.05 |
| Topaz (export) | 0.19 | 1.11 |

- Raw denoise does calm the sharpening mask (mean 0.99 to 0.87 at 0.02,
  0.69 at 0.03), but only by removing texture with the noise: every
  setting that brings flat grain below no sharpening also loses 12-25%
  of the texture. The neural export has less flat grain than raw
  denoise 0.02 and keeps all the texture; Topaz is far ahead of both.
  P1378607 and P1378610 behave the same.
- Raw denoise at 0.02-0.03 leaves isolated dark specks on the flat sky
  (visible in the montage), as soft thresholding of outliers does
  (session 4).
- So for this workflow: raw denoise is not worth it; at high ISO either
  capture sharpening at 0.55 (keeps the look, removes the sharpened
  grain) or neural restore first and the usual 0.33.
- The edge/flat gain metric is not meaningful across denoisers (any
  denoiser lowers both); the table uses noise and texture instead.

## Session 22: the fix as a versioned change

Branch `denoiseprofile-y0-normalization` (user's fork), from upstream
master `b8f5ae8fa9`, two commits:

- `f6c3d3c2b3` "denoiseprofile: fix Y0U0V0 luma normalization": params
  v13 adds `fix_y0u0v0_norm` ($DEFAULT TRUE, also set in
  `reload_defaults()` and the "wavelets: chroma only" preset, which now
  registers with `self->version()`). On: Y0 row 1/(sqrt(3) wb_c) and
  Y0U0V0 strength compensation 1.0, CPU and OpenCL through one helper
  (`_wavelets_compensate_strength()`). Off: the old row and 2.5, kept
  byte for byte. `legacy_params()` upgrades v12 to v13 with the flag off
  (calloc, append-only). The GUI shows the toggle only while off,
  hidden again from `gui_changed()` once enabled. `Fixes #23265`.
- `8816de0ba1`: the `RELEASE_NOTES.md` entry under Bug Fixes.

Verification (`y0pr_verify.py`, render agent, claude-sonnet-5.5; results
`C:\temp\denoise\compare\y0pr\`, archive `scratch\y0pr.tar`): 5 images
(G9 ISO 3200 and 20000, Nikon D7200, Olympus E-PL1, the user's own
history) x 6 variants (Y0U0V0 defaults and strong, wavelets auto, the
user's chroma-only preset, RGB defaults, non-local means auto), CPU and
OpenCL on PoCL, PFM byte comparison:

- v12 edits and v13 with the flag off render identically to upstream;
  v13 with the flag on renders identically to `y0fix.patch` with
  `DT_DN_Y0FIX=1 DT_DN_Y0COMP=1`; RGB and non-local means do not change.
- Integration tests 0013, 0143 and 0027 pass on CPU and PoCL; their
  XMPs are versions 10/11 and go through the upgrade chain with the flag
  off, so no reference changes.
- CPU against OpenCL agrees to about 1e-5 untiled. On the D7200 file,
  which PoCL processes in tiles, it differs by max 3.8e-3 / RMS 2.8e-4
  with the flag on, against max 4.8e-3 / RMS 5.4e-5 upstream; the
  OpenCL path computes its thresholds per tile, the CPU path over the
  whole image, and the change does not touch that.
- Builds with OpenCL on and off without warnings.

Review (gpt-reviewer, GPT-5.6 Sol; implementation by Claude Opus 5.5):
math checked over a million white balances, struct layouts and the
whole upgrade chain from v1 under sanitizers, generated introspection,
preset behavior in the database (built-ins are recreated at startup,
user presets upgrade with the flag off), builds with OpenCL on and off.
One blocking defect, the toggle staying visible once enabled, fixed in
`gui_changed()`, with the tooltip wording and the preset version; the
re-review found nothing blocking, and a re-render confirmed the fixes
changed no output. The user then tried the build in the GUI.

Not covered: the tiled OpenCL path matched against CPU tiles, an
integration test for the fixed path.

Real GPU (2026-12-04, the user's Windows machine, Radeon 780M `gfx1103`,
AMD driver 3661.0, build `8816de0ba1`): the darkroom log shows
denoiseprofile as `process CL0` on every full-pipe render, no fallback
and no tiling. CPU and OpenCL 16-bit TIFF exports of P1366517 with the
fix on (module defaults on top of the user's chroma preset) differ by
RMSE 7.2e-6 and at most 76/65535, no pixel by 0.5/255 or more; that
includes the other modules running on the GPU. No pipe log of the
export itself.

## Session 23: one transform exponent in the PR

rawfiner on #23265 (2026-12-18): "I agree that wb adaptive p can result
in worse U0 and V0 cancellation. I am ok with the fact of having a
unique p for all channels." Added to #23353 as two more commits under
the same v13 flag, as the user decided (same PR, reuse the flag, Y0U0V0
only):

- `a98195acdb` "denoiseprofile: one transform exponent for all channels
  in Y0U0V0 mode": `_wavelets_exponent_wb()` gives `process_wavelets()`
  and `process_wavelets_cl()` the mean coefficient for all three
  exponents when the mode is Y0U0V0 and the flag is on, and wb unchanged
  otherwise; the matrices keep the per-channel coefficients. The flag is
  renamed `fix_y0u0v0` ("fix Y0U0V0 conversion"), and the tooltip covers
  both fixes. `Related: #23265`.
- `0ecee6c529`: the release note covers both fixes.

The exponent comes from the mean of the coefficients, as `wbexp.patch`
measured in session 17 and as the transform already does with the
adaptive option off. The user had no preference; the reply leaves the
choice to rawfiner.

Verification (`y0pr_verify.py` with `Y0PR_WBEXP=1`, the env reference
being upstream + `y0fix.patch` + `wbexp.patch`, plugins in
`/tmp/y0exp/plugins`; render agent, claude-sonnet-5.5, plus the E-PL1
run by hand after the agent's re-run skipped it; results
`C:\temp\denoise\compare\y0exp\`, archive `scratch\y0exp.tar`), the
same 5 images x 6 variants as session 22, CPU and PoCL:

- v12 and v13 with the flag off byte-identical to upstream; flag on
  byte-identical to the env build with `DT_DN_Y0FIX=1 DT_DN_Y0COMP=1
  DT_DN_WBEXP=1`; RGB and non-local means unchanged with the flag on.
- Flag on vs off (Y0U0V0 variants): RMS 0.005-0.07, max 0.15-0.90.
- CPU vs OpenCL untiled max 1.2e-5 to 6.9e-5. The tiled D7200 differs
  by max 3.6e-3 / RMS 2.2e-4, the same as the env build (E2), against
  4.8e-3 upstream: the per-tile thresholds of the OpenCL path again.
- Integration tests 0013, 0143, 0027 pass on CPU and PoCL.
- Full build without warnings; the module's translation unit also
  compiles without `HAVE_OPENCL`. A later tooltip and comment rewording
  left the machine code identical (objdump).

Review (gpt-reviewer, GPT-5.6 Sol; implementation by Claude Opus 5.5):
no blocking findings. Checked by execution: bit-identical p on the
unchanged paths over 4.5 million samples, re-averaging equal
coefficients changes no bit, gray input cancels in U0/V0 only with one
exponent, struct sizes 416/420 from DWARF, rename complete. Two wording
fixes taken: the tooltip read as if the corrected normalization caused
the weak denoising, and the helper comment claimed a per-channel `/ wb`
scaling that only the RGB transform has (Y0U0V0 keeps wb in the
matrices and the backtransform bias).

Rebase (2026-12-22, after the 5.8.0 release; denoise (profiled) is
still v12 in `release-5.8.0`, so v13 is unreleased): the four commits
were re-applied on upstream master `bc1c87af7a` and force-pushed (old
head kept locally as `y0-pre-rebase`). New hashes: `61c29f4f9e`
(was `f6c3d3c2b3`), `118ec915b7` (`8816de0ba1`), `63ee998409`
(`a98195acdb`), `02bd875943` (`0ecee6c529`). Two changes: the release
note replaces the `- N/A` of the reset template under Bug Fixes, and
`_wavelets_exponent_wb()` uses upstream's new `mean3f()` (`485aaa4fb9`)
as `compute_wb_factors()` now does. Every commit builds on its own, no
warnings. Re-verified (render agent plus one re-run by hand; results
`C:\temp\denoise\compare\y0rebase\`, archive `scratch\y0rebase.tar`):
G9 ISO 20000 and E-PL1, all variants, CPU and PoCL, 0 FAIL, with the
env reference also switched to `mean3f()`; CPU vs OpenCL max 1.2e-5 and
4.5e-5; integration tests 0013, 0143, 0027 pass. The first E-PL1 run
had 17 FAIL rows because its upstream OpenCL renders ran on CPU: the
changed kernels had to be rebuilt, and two renders writing the kernel
cache at once failed ("problems while writing OpenCL kernel files",
`basic.cl` failed to compile). Kept as
`olympus_epl1.kernelcache-race.json`; the re-run with a warm cache
passed. Review of the rebase (gpt-reviewer, GPT-5.6 Sol): no blocking
findings; only the two intended differences, messages and release-note
text unchanged.

## Session 24: specks at the module's defaults with the fix

The user's test of the PR: a fresh instance at the defaults, fix on, in
their P1378616 history (capture sharpening radius 0.87, threshold
0.33), leaves "plenty of specks all around the image". Not a PR
problem; the question is why the method leaves them.

`specks2.py` renders P1378616 with the user's history and the PR build,
changing only denoise (profiled), capture sharpening and an appended hot
pixels entry, and cuts the `tradeoff.py` regions (results
`C:\temp\denoise\compare\specks2\`, montages `wall_2x.jpg`,
`grass_2x.jpg`). Its 10%-off-the-5x5-median count turned out to be a
grain count at this ISO (tens of thousands per region), and
`specks_tail.py`'s count relative to the grain breaks down where the
grain is smoothed to zero, so the numbers here count isolated speck
centres (strict 3x3 extrema of the 5x5-median residual) beyond a fixed
step of 20% and 40% of the region mean, bright / dark:

| variant | wall > 20% | wall > 40% | grass > 40% | rock > 40% |
|---|---|---|---|---|
| camera JPEG | 0/0 | 0/0 | 0/0 | 0/0 |
| no denoise, no capture sharpening | 6223/6588 | 2009/2502 | 916/1327 | 91/387 |
| defaults, capture sharpening 0.33 (the user's test) | 6857/6588 | 4176/3506 | 3731/3368 | 1054/1088 |
| defaults, capture sharpening off | 1946/2267 | 144/306 | 111/332 | 9/27 |
| defaults, capture sharpening 0.60 | 1988/2311 | 158/313 | 147/371 | 67/70 |
| defaults, preserve shadows 0.5 | 6689/6366 | 3860/2827 | 3172/2196 | 1073/893 |
| defaults, preserve shadows 0.5, no capture sharpening | 1559/1515 | 127/131 | 74/71 | 12/8 |
| defaults, preserve shadows 0 | 6599/6219 | 3778/2452 | 2886/1334 | 1217/839 |
| defaults, strength 4 (with or without capture sharpening) | 0/0 | 0/0 | 0/0 | 0/0 |
| defaults, no capture sharpening, hot pixels 0.5 | 1942/2267 | 144/306 | 111/332 | 9/27 |

- **Most of the user's specks come from capture sharpening at 0.33**:
  with it, the defaults leave twice as many 40% specks on the wall as
  an undenoised, unsharpened render. Its mask covers the frame at this
  ISO (session 18), so it turns grain into specks before denoise. At
  0.60 the count is back at the unsharpened level, as sessions 18-19
  predict.
- **Without it, the defaults still leave specks**: about 450 per region
  beyond 40% on the wall and about 4200 beyond 20%, where the JPEG has
  none. Dark ones outnumber bright 2:1 at 40%. "Preserve shadows" 0.5
  makes them symmetric and removes the dark excess (127/131), as session
  4's dark-tail mechanism predicts; the bright ones it does not touch.
- **Strength 4 removes them on these regions** but flattens everything
  (wall fine band 0.0001, bird fine 0.0022 against 0.0247): plastic. The
  user's report of specks at strength 4 is not reproduced on these four
  regions.
- **Hot pixels changes nothing** at strength 0.25-1.0: it only replaces
  a photosite brighter than all four same-color neighbors by a factor of
  2/strength (`src/iop/hotpixels.c:102-132`, `:480`), which ISO 20000
  grain does not reach. Whatever the user removes with it is not these.

Trace (scratch worktree `/home/smuj/git/darktable-specks` on the PR
branch with `instrumentation.patch`, its own build; `specks_trace.py` on
the wall and grass crops, defaults with the fix, capture sharpening
off; log `/tmp/kiro-logs/specks-trace-20261223-102214.log`):

- **The specks are ordinary grain, not input outliers.** Bright specks
  have a median input z of 2.3, dark ones 2.0 (controls 0.6); only 5%
  and 0% exceed 4 sigma at the input. Every speck (100%) has a finest
  band (scale 0) luma coefficient beyond its threshold, at a median 2.7
  thresholds; at scale 1 only 17-19% do, about as many as for random
  pixels. So the specks are the finest band's largest noise
  coefficients, kept minus the threshold.
- **The cause: the finest band's luma noise is 3.1x what the module
  assumes, and BayesShrink reads the excess as signal.** The module
  assumes unit noise in Y0 at scale 0 and varf^s below it. Measured on
  the wall (robust sigma of the Y0 detail bands): 3.14, 1.02, 0.44,
  0.22, 0.12 against 1, 0.52, 0.27, 0.14, 0.075. The threshold is
  `adjt * sb^2 / sqrt(var_y - sb^2)` (`variance_stabilizing_xform`),
  so unmodeled noise raises var_y, the "signal" estimate, and lowers the
  threshold: 2.33 at scale 0, which is 0.74 of the real noise sigma (46%
  of coefficients pass), against 1.6-1.8 sigma at scales 1-4. Scale 0 is
  the outlier.
- **Why scale 0 is so far off:** before the matrix the three channels
  have nearly the same noise (0.0082 per pixel, against the profile's
  0.0029-0.0034, the profiling-convention gap of sessions 2-3) and are
  almost fully correlated at the finest scale: U0 and V0 carry 0.18 and
  0.15 there. Demosaic puts the fine noise into luma, common to R, G and
  B. The Y0 row's normalization assumes independent channels: weights
  w_c = 1/(sqrt(3) wb_c) give sigma sqrt(sum w^2) = 0.70 per unit, but
  correlated channels give sum w = 1.13, 1.6x more. With the measured
  per-channel 2.7 that is 3.06, matching the 3.03-3.14 measured. This is
  the covariance point left out of #23353 and the low-priority profiling
  TODO, now with a visible consequence.
- **Strength 4 removes them** because strength divides the transformed
  signal: var_y / 16 falls below sb^2, the signal estimate hits its
  floor and every band is wiped, hence plastic.

Test of the explanation, in GUI terms: raise only the Y0 curve's
finest point (the threshold scales with its square; `luma_fine`
variants), capture sharpening off. Specks as before (wall, grass, rock),
texture as bird and rock 1-3 px band:

| variant | wall > 20% | wall > 40% | grass > 40% | rock > 40% | bird mid | rock mid |
|---|---|---|---|---|---|---|
| defaults | 1946/2267 | 144/306 | 111/332 | 9/27 | 0.0284 | 0.0262 |
| finest point 0.65 | 689/1042 | 53/118 | 43/132 | 3/12 | 0.0271 | 0.0243 |
| finest point 0.78 | 217/483 | 13/35 | 19/45 | 0/5 | 0.0263 | 0.0231 |
| finest point 0.9 | 67/172 | 4/6 | 5/14 | 0/3 | 0.0259 | 0.0226 |
| finest 0.78, preserve shadows 0.5 | 157/73 | 12/1 | 11/1 | 2/1 | 0.0248 | 0.0236 |
| finest 0.9, preserve shadows 0.5 | 45/5 | 3/0 | 3/0 | 1/0 | 0.0246 | 0.0231 |
| strength 4 | 0/0 | 0/0 | 0/0 | 0/0 | 0.0066 | 0.0030 |
| capture sharpening 0.33, finest 0.78 | 5344/4540 | 2438/1543 | 2176/1697 | 552/433 | 0.0378 | 0.0394 |

Raising the finest point to 0.9 and "preserve shadows" to 0.5 removes
99% of the specks at a 12-13% loss in 1-3 px texture, where strength 4
loses 77-89%. The finest point removes the bright and most dark ones;
"preserve shadows" removes the dark excess the transform's tail adds.
With capture sharpening at 0.33, nothing in denoise helps enough.
Montage: `C:\temp\denoise\compare\specks2\fine_2x.jpg`.

In the module, a fix would estimate the finest band's noise from the
data (as the measured-noise mode did, sessions 6-7), or account for the
channel correlation in the Y0 normalization. Not designed yet.

## Session 25: the finest band on other cameras, and the demosaicer

`specks_breadth.py` (instrumented scratch build, with a centered-crop
option added: `instrumentation_center.patch`; results
`C:\temp\denoise\compare\specks_breadth\breadth.txt`): each raw at
darktable's defaults (RCD, capture sharpening off) plus denoise
(profiled) at the module's defaults with the fix, a centered 1536x1024
crop of the Y0U0V0 detail bands dumped, robust sigma per 64 px block,
"flat" = the quarter of blocks with the lowest scale-1 luma sigma.

- On crops without flat areas the flat-block estimate measures texture:
  every scale comes out 3-4x the model (G9 ISO 200 and 800, E-PL1,
  X-T10, K-7, M3, X70, R50, the ISO 25600 G9 file). Those rows say
  nothing about the noise and are left out below.
- Where the coarser scales are within about 2x of the model (seven
  cameras, ISO 1600-20000), the finest band is consistently further off
  than scale 1, by 1.31-1.37x: S1RM2 1.57 / 1.18, ILCE-7C 2.34 / 1.71,
  D7200 2.32 / 1.77, S5 2.74 / 2.02, D5600 2.84 / 2.10, G9 ISO 6400
  2.28 / 1.68, G9 ISO 20000 2.05 / 1.50. The threshold lands at 0.9-1.7
  sigma at scale 0 (12-35% of the coefficients pass) against 1.8-4.6
  at scale 1 (under 8%). So the finest band is under-thresholded on
  every camera checked, moderately.
- **The demosaicer moves it.** P1378616 with the user's demosaic entry
  (LMMSE, color smoothing five times): scale 0 at 3.02x the model,
  threshold 0.77 sigma, 44% pass. LMMSE without color smoothing: 3.04x.
  RCD with color smoothing: 1.82x; RCD without: 1.98x. LMMSE leaves
  1.5x more finest-band luma noise; color smoothing only empties U0/V0
  (0.05 of Y0 against 0.3). The module's noise model comes from the
  profile and cannot know which demosaicer ran. The user manual
  recommends LMMSE for high ISO and noisy images.
- Specks with RCD in the user's history (`specks2.py` variant
  `luma_nocs_rcd`, capture sharpening off; wall, bright/dark): 330/284
  beyond 20% and 18/16 beyond 40%, against 1946/2267 and 144/306 with
  their LMMSE; with RCD and the finest luma point at 0.78, 11/14 and
  0/3. Bird 1-3 px texture 0.0257 against 0.0284 with LMMSE (some of
  LMMSE's extra is noise). Montage `compare\specks2\rcd_2x.jpg`: the RCD
  wall is visibly cleaner, RCD plus the finest point nearly clean; on
  the rock, 2-3 px dots remain in every variant.

So most of session 24's specks came from three settings stacked: capture
sharpening at 0.33, LMMSE and the module's general under-thresholding
of the finest band. The last one is a real, camera-independent flaw but
moderate with darktable's default demosaicer; with LMMSE the finest
band carries 1.5x more noise and the specks multiply 7-13x.

## Round 1 TODOs

1. **Done (session 4): what produces the dark specks.** The concave
   variance-stabilizing transform turns the low-signal noise dark-skewed,
   clipped photosites push the tail further, and soft thresholding at
   about 1.5 sigma passes the 4-5 sigma outliers. Fix directions for a
   later round, none tried: treat negative and zero input without the
   clamps (extend the transform below 0 instead), test isolated outliers
   against their neighbors before or during thresholding (soft, hard and
   garrote thresholding all pass large coefficients by design), or choose
   the exponent by signal level instead of a global `shadows`.
2. **Closed (session 5): the per-channel profile entries do not fit the
   module**, see there; the experiment is kept as `perchannel.patch`.
   Original entry: use the profile's per-channel a and b in the wavelet and
   non-local means paths instead of the green entry (`denoiseprofile.c:1532`,
   `:1688`, `:1731`). The transforms take scalar a and b today. Check
   with `bands.py` that the per-channel s0 levels move toward each other,
   then compare renders. It changes the output of every existing edit, so
   it needs a params version bump with the old behavior kept for old
   histories, unchanged results on integration tests 0013 and 0027, and
   the OpenCL path kept in sync. Whether the kernels in
   `data/kernels/denoiseprofile.cl` take scalar a and b has not been
   checked.

## Round 3 TODOs (updated after session 20)

State: the measured-noise wavelet mode (`bandnoise.patch`, sessions
6-13) beats old mode and the user's chroma-only preset at high ISO but
loses on texture to darktable's raw neural denoise and to Topaz
(session 14). **Not continued**: neural restore covers the same ground
better. Since then the main findings were a bug in the Y0U0V0 matrix
(sessions 15-17) and capture sharpening sharpening the noise before
denoise sees it (sessions 18-20).

Open, waiting on maintainers:

1. **The Y0 row, darktable-org/darktable#23265** (posted 2026-11-26,
   with a follow-up comment on the per-channel exponents, session 17).
   rawfiner confirmed the bug on 2026-12-02 ("good catch"), agreed with
   the fix and with a backward-compatibility flag on the `use_new_vst`
   pattern, said the 2.5 "can be removed or changed" (he can test values
   in about three weeks), agreed the demosaic correlation is out of
   scope, and questioned the exponent point; the reply (2026-12-03) gave
   the per-channel slopes and the chroma figure
   (`C:\temp\denoise\compare\wbexp\chromaviz\`, `chromaviz.py`), shared
   P1378607/610/616 with a note that the user's capture sharpening was
   much of their G9 trouble, and offered a draft PR.
   The fix is on branch `denoiseprofile-y0-normalization` of the user's
   fork, worktree `/home/smuj/git/darktable-y0`, opened as
   darktable-org/darktable#23353 on 2026-12-04 after the user's GUI and
   Radeon 780M tests (session 22). rawfiner agreed to one exponent for
   all channels on 2026-12-18; added to the PR under the same flag
   (session 23). Rebased on 2026-12-22 onto upstream master
   `bc1c87af7a` (after 5.8.0): `61c29f4f9e`, `118ec915b7`,
   `63ee998409`, `02bd875943`. Still open for
   rawfiner: the compensation value and the default strength, an
   integration test for the fixed path (darktable-tests repo).
2. **Capture sharpening's threshold** (sessions 18-19), not yet drafted:
   held until #23265 gets a response. Report as a bounded finding (the
   ISO-based estimate is fixed above ISO 1000 and the mask opens on noise
   at high ISO), with the noise-profile-based threshold as a hypothesis,
   per the session 18 review.

Low priority:

3. **Profiling convention** (round 2 candidate 3): profiles are measured
   without white balance and with the finest Haar diagonal coefficient
   (sessions 3, 5), both unlike what the module sees. A hypothesis that
   would need a simulation study (white CFA noise through demosaic,
   measured both ways) before it means anything.
4. **Specks with the fix on** (the user's test, 2026-12-22): on
   P1378616 with the PR build the default is usable and strength 4 is
   far too strong, but single-pixel specks remain at both, and the user
   removes them with the hot pixels module. Expected from session 4 (the
   transform's dark tail through soft thresholding) and session 10
   (capture sharpening multiplies them). Deferred by the user. When
   resumed: count specks with the fix on over capture sharpening
   threshold (0.33 to 0.6) and "preserve shadows" (0.5 to inferred).

Closed:

- The specks (sessions 4, 8), capture sharpening breaking old mode
  (session 10, explained by sessions 18-19), the per-channel profile
  entries (session 5) and the rock tint (sessions 10, 17): algorithm
  limitations or design choices, not bugs; no separate upstream reports.
- The colored specks in dark texture (session 14): only in the
  measured-noise mode, which is not continued.
- Neural restore against Topaz (session 14): Topaz is commercial and
  trained at a different scale; neural restore being behind is expected,
  not a darktable defect.
- The white balance late correction (session 9): intended behavior.
- `HOLIDAY_TILES` not matching full frames at r 8: only used by the
  measured-noise mode.
- The user's workflow (session 19): they tune capture sharpening by hand
  per image; no presets.

Scratch data: kept in `C:\temp\denoise\scratch\` are `y0.tar`,
`rpu.tar` and `wbexp.tar` (sessions 15-17, evidence for #23265) and
`cs.tar`, `cs2.tar`, `cswf.tar`, `rawdn.tar`, `csmid.tar` (sessions
18-20). The
archives of sessions 9-14 (`hol.tar`, `wf.tar`, `wf_tif.tar`, `wf2.tar`,
`dn11.tar`) were deleted with the measured-noise mode; their results are
in the notes and in `C:\temp\denoise\compare\`.

## Round 2 candidates

1. **Y0U0V0 noise normalization.** Luma 5x, chroma 0.25x the model
   (session 5). **Tried in sessions 6-8** by measuring the noise per
   band; normalization works, and local Wiener (luma) / BayesShrink
   (chroma) with a despeck pass gives the best result seen (session 8).
   Open before it could become a real mode: the edge halo, strength
   entering once and its steep response, the OpenCL path (the local
   variance needs a box filter there too), other files and ISOs, and a
   params version with the old behavior kept for old histories.
2. **The specks** (session 4 has the fix directions). Removed in the
   local mode by session 8; the clipping and transform-exponent directions
   were not needed and not tried. Next in that line: the grain halo along
   edges.
3. **Profiling convention.** Profiles are measured without white balance
   (`tools/noise/profiling-shot.xmp`) and with the finest Haar diagonal
   coefficient (session 3); both differ from what the module sees.

## Later

1. Is the low absolute level specific to high ISO? Run `bands.py` on a flat
   area of an ISO 200 G9 file and on another camera.
2. Does the profiling-tool convention (Haar HH after demosaic) explain the
   gap quantitatively? Simulating white CFA noise through RCD and PPG and
   measuring both HH and per-band sigma would answer it.
3. How far is darktable from the JPEG once color and sharpening match? Build
   a proper history for P1378616 (its own WB and color calibration, some
   sharpening or diffuse or sharpen) before judging detail.

## What is not claimed here

- That the G9 or its JPEG engine does anything in particular; none of its
  processing was inspected.
- That the findings hold beyond this one ISO 20000 file and one patch.
- Anything about a GPU OpenCL path. Sessions 1-20 ran on the CPU only.
  The machine is WSL2 (kernel 6.18.58.1-microsoft-standard-WSL2); the
  AMD OpenCL driver (`/etc/OpenCL/vendors/amdocl64_60402_120.icd`) finds
  0 devices, ROCm sees only the CPU, and WSL's `/dev/dxg` carries
  graphics, not OpenCL. Since 2026-12-03 PoCL (CPU OpenCL,
  `pocl-opencl-icd`, PoCL 5.0) runs darktable's OpenCL code here, enabled
  per run with `--conf opencl=TRUE --conf
  clplatform_portablecomputinglanguage=TRUE` (darktable allows PoCL as
  its only CPU OpenCL device, `src/common/opencl.c:812-816`).
  `pocl_check.py` (render agent) checked `y0fix.patch` and `wbexp.patch`
  on both G9 raws: denoiseprofile ran as `process CL0`, CPU and OpenCL
  agree to max 1.7e-4, the switches change both backends alike (the
  difference of the changes is under 4.6e-7 RMS), and integration tests
  0013, 0143 and 0027 pass with OpenCL on PoCL (run from a copy in /tmp,
  since `run` hard-codes `clplatform_other=TRUE`). Results in
  `C:\temp\denoise\compare\pocl\`. Not covered: the tiled OpenCL path and
  real-GPU precision, image and memory limits.
