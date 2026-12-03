# Windows performance investigation

Source-reading notes on why darktable can be slower on Windows than on Linux.
They were written on Linux, with no Windows build and no profiler, so nothing
here was measured except the thumbnail cache items in section 2, which were
tested on Windows afterwards. Each item says whether it is a fact about the
code or an assumption about Windows runtime behavior.

Findings were reviewed independently by `gpt-5.6-sol` (headless, read-only,
agent `darktable-reviewer`). Corrections from that review are folded in.
Line numbers are for the checkout this was written against and will drift.

## Status

Done, on branch `win-perf-investigation`:

- Thumbnail cache write and read path fixed in `49ab4c169b`
  (`src/common/mipmap_cache.c`, `src/imageio/imageio_jpeg.c`):
  - the write path no longer opens the target file only to give `statvfs` a
    path, and the free-space check runs on the cache directory;
  - the read path closes a cached JPEG before unlinking it when decoding
    fails;
  - the libjpeg error path in `dt_imageio_jpeg_write_with_icc_profile` closes
    its file.
- The fix was built without warnings and run on Linux
  (`darktable-generate-cache` wrote all five mip levels, no empty files). It
  was reviewed independently by a GPT model (a Claude model wrote the change),
  with no code defects found.
- It was then tested on Windows in an MSYS2 UCRT64 build, against a baseline
  build, using
  [windows_thumbnail_cache_manual_test.md](windows_thumbnail_cache_manual_test.md).
  Results are in section 2: the open-file unlink bug is real on Windows and
  the fix removes it, and there is no timing regression.

Not done:

1. UNC or mapped cache directories cannot be written on any build, because
   `src/win/statvfs.c` builds the drive root from the first character of the
   path. Use `GetDiskFreeSpaceExW` on the real path instead. Needs another
   Windows test round.
2. The cache mutex is held across file I/O (section 2). A cross-platform
   locking design change, to be discussed before it is written.
3. CPU dispatch and generic baseline on Windows binaries (section 1). The
   largest probable gap, but a packaging and toolchain decision. First check
   whether `target_clones` can work on MinGW at all.
4. Short sleeps with no timer resolution control (section 3), once GLib's
   `g_usleep` behavior on Windows is confirmed.
5. Everything in sections 4 to 8 is untouched and unmeasured.
6. Upstream: no pull request and no `RELEASE_NOTES.md` entry. A PR for the
   thumbnail cache fix needs the entry in its own commit and a disclosure of
   the AI assistance. The two dev-doc files are notes, and need not be part of
   it.

Not recorded and open: the Windows version and drive type of the test machine,
and a Windows test of the libjpeg error-path change.

## 1. No runtime CPU dispatch, generic baseline (code fact, effect unmeasured)

- `src/common/darktable.h:155-160`: `__DT_CLONE_TARGETS__` is empty on
  `_WIN32`. On glibc Linux it expands to `target_clones("default", "sse2",
  ... "avx2", "avx512f", "fma4")`.
- The Windows nightly builds with `-DBINARY_PACKAGE_BUILD=ON`
  (`.github/workflows/nightly.yml:212`), which gives only `-mtune=generic`
  (`cmake/march-mtune.cmake`). `-mtune` does not raise the instruction set, so
  x86-64 builds run at the compiler baseline (SSE2).
- 51 annotations in 12 files use the macro, among them `iop_profile.c`,
  `colorspaces.c`, `nlmeans_core.c`, `toneequal.c`, `contrastntexture.c`,
  `imagebuf.h` and the guided filters. Those paths do not get AVX2 or FMA on
  Windows. Unannotated loops are baseline on every binary package.
- The same workflow also builds CLANGARM64, where "SSE2" does not apply.
- Unverified: that `target_clones` cannot work on MinGW because it needs
  ifunc, which is ELF-only. If true, removing the guard is not a fix.
- Workaround for users: build from source without `BINARY_PACKAGE_BUILD`, so
  `-march=native` is used.

## 2. Thumbnail disk cache (mostly code fact)

Files: `src/common/cache.c`, `src/common/mipmap_cache.c`,
`src/imageio/imageio_jpeg.c`, `src/win/statvfs.c`.

Commit `49ab4c169b` fixed the double open and the unlink-while-open cases
below, and the results are in "Windows test results" at the end of this
section. The line numbers and descriptions in this section are for the code
before that commit.

- The cache mutex is held across file I/O. `dt_cache_get_with_caller` takes
  `cache->lock` at `cache.c:150` and releases it only after the allocate
  callback (`cache.c:216-239`), which opens, reads and decodes the cached JPEG
  (`mipmap_cache.c:538-566`). `dt_cache_gc` (called under the lock,
  `cache.c:197-204`) and `dt_cache_remove` call the cleanup callback under the
  lock, and that callback encodes and writes a JPEG
  (`mipmap_cache.c:614-697`). Not Windows-only, but on-access scanning makes
  file opens slower on Windows.
- Each thumbnail write does `g_mkdir_with_parents`, `g_file_test`,
  `g_fopen("wb")` and `statvfs` (`mipmap_cache.c:630-694`). The Windows
  `statvfs` allocates a UTF-16 string and calls `GetDiskFreeSpaceW`
  (`src/win/statvfs.c:50-83`). `dt_imageio_jpeg_write` then opens the same
  path a second time (`imageio_jpeg.c:520`), so two handles exist and two
  close events follow.
- `g_unlink(filename)` runs while `FILE *f` is still open
  (`mipmap_cache.c:572-577` and `690-696`). On Windows the CRT `fopen` omits
  `FILE_SHARE_DELETE`, so the unlink fails (confirmed, see the results
  below). A failed write leaves a 0-byte file, `g_file_test(EXISTS)` blocks any rewrite
  (`mipmap_cache.c:645-650`), and the read path sees `len <= 0` and
  regenerates the thumbnail on every access.
- `statvfs` builds `X:\` from `path[0]` (`statvfs.c:56-66`). A UNC cache
  directory makes it fail, and a failure aborts the write
  (`mipmap_cache.c:653-670`). The shim's only caller is this cache write, so
  this affects the cache directory only, not the image library.
- `dt_mipmap_cache_copy_thumbnails` copies 11 files with GIO on duplicate
  creation and ignores errors (`mipmap_cache.c:1706-1735`).

### Windows test results

Tested with the procedure in
[windows_thumbnail_cache_manual_test.md](windows_thumbnail_cache_manual_test.md):
an MSYS2 UCRT64 build of the commit before the fix (baseline) and of the fix,
406 raw images, test directory excluded from Defender. Windows version and
drive type were not recorded.

- Write path, all five sizes (test A): both builds wrote 2030 files, none
  empty. The normal path was never the problem.
- Write timing (test B), three alternating runs of a cold cache:

  | Run | Baseline | Fix |
  |---|---|---|
  | 1 | 36.4 s | 36.1 s |
  | 2 | 45.9 s | 36.7 s |
  | 3 | 37.9 s | 36.4 s |

  The medians are 37.9 s and 36.4 s, but the gap comes mostly from one slow
  baseline run. This is no regression, and at most a small gain. Three runs
  cannot separate it from noise.
- Damaged cached thumbnail (test C): the baseline did not replace it, the
  fix did. This confirms that unlinking a file that is still open fails on
  Windows. The read path now closes the file first.
- Cache directory given as a UNC path (test D): neither build can write
  thumbnails there, since the `statvfs` shim only reads the drive letter and
  reports it cannot determine free space. The baseline left 0-byte files in
  that directory, because it created the file before the check and could not
  unlink it. The fix creates only the empty directories. Making UNC cache
  directories work needs a change to `src/win/statvfs.c`, not done yet.
- Not exercised: the libjpeg error path change in `imageio_jpeg.c`. It
  relies on the same open-file behavior, but no test triggered it.
- Not changed, so not tested: the cache mutex held across file I/O.

## 3. Sleeps and timer resolution (grep fact, effect unverified)

- No `timeBeginPeriod`, `SetThreadPriority` or `SetPriorityClass` anywhere in
  `src/`.
- `g_usleep(5)` in the cache retry loops: `cache.c:165, 274, 284`.
- `dt_iop_nap(5000)` while waiting for an OpenCL device:
  `opencl.c:2173-2199`. `dt_iop_nap` does `sched_yield()` then `g_usleep()`
  (`src/develop/imageop.c:3993-4001`).
- Not verified, because GLib's Windows `g_usleep` source could not be
  fetched: if it is `Sleep(us / 1000)`, 5 us becomes a yield or spin and
  5 ms can stretch toward the 15.6 ms default tick.

## 4. Import cost per file (code fact)

`_image_import_internal`, `src/common/image.c:2199-2480`, does per image:
`dt_util_normalize_path`, `dt_util_test_image_file`, up to four `g_file_test`
calls for `.wav/.WAV/.txt/.TXT` (`image.c:3680-3743`; the upper-case probes
are redundant on case-insensitive NTFS), the duplicates search, an Exiv2 read,
`dt_mipmap_cache_remove` over 11 mip levels (`mipmap_cache.c:1323-1329`) and a
sidecar sync.

Windows-specific parts:

- `src/win/filepath.c:27-75`: one `FindFirstFileW` per pattern (two patterns
  per image), where Linux uses one `glob()`.
- `src/common/utility.c:824-850`: `dt_util_normalize_path` calls
  `GetLongPathNameW` into a `MAX_PATH` buffer and returns NULL for longer
  paths. That is also a correctness bug: such files are skipped on import.
- `src/control/crawler.c:246-276`: per existing XMP, normalize, convert to
  UTF-16 and `_wstati64`. When the crawler runs at startup without background
  mode it blocks GUI start (`darktable.c:2290-2312`).

## 5. XMP writes (code fact)

`dt_exif_xmp_write`, `src/common/exif.cc:6950-7029`, reads an existing sidecar
twice (`dt_read_file` for the MD5, then `Exiv2::readFile` to parse) and
rewrites changed content in place with `g_fopen(filename, "wb")`. There is no
temp file or rename, so a scanner or sync client can see a truncated file.
Writes are queued: `dt_image_synch_xmp` only enqueues
(`image_cache.c:449-461`), and `sidecar_jobs.c:99` writes in a background job,
so this is not done under the image-cache lock.

A process-wide `Lock` mutex serializes all Exiv2 access (`exif.cc:410-432`),
including `dt_exif_read` during import (`exif.cc:3338-3360`). Cross-platform.

## 6. OpenCL (code fact unless noted)

- `clFlush` is declared (`src/common/dlopencl.h:90,192`) but never loaded
  (`dlopencl.c:175-229`) and never called. Whether that costs anything on
  Windows drivers is unverified.
- Event waits are one `clWaitForEvents(1, ...)` per event
  (`opencl.c:4312-4334`).
- `dt_opencl_finish` blocks on the whole queue (`opencl.c:1823-1836`) at every
  CPU/GPU transition (`pixelpipe_hb.c:3465-3514`) and from `blend.c`,
  gaussian, DWT and bilateral cleanup. This removes GPU/CPU overlap.
- Any OpenCL error restarts the pipe on CPU. After
  `DT_OPENCL_MAX_ERRORS` (5, `opencl.h:25`) OpenCL is off for the session
  (`pixelpipe_hb.c:3932-3980`). There is no general handling of the Windows
  GPU timeout (TDR). `spektrafilm.c:3007-3011` is the one place that splits
  work per pass to stay inside the driver job timeout. Hypothesis, not
  confirmed: TDR resets on slow integrated GPUs explain reports of OpenCL
  being slower than CPU.
- Kernel cache on Windows is `<binary>.<md5>` (`opencl.c:2404-2411,
  2633-2640`). Failure cleanup removes only the current name
  (`opencl.c:2470-2490`), so old hashes stay on disk. Disk space only.
- Host transfers are blocking writes from pageable memory
  (`opencl.c:3390-3395`). Not Windows-specific.

## 7. Measurement tooling

- `src/win/getrusage.c:54-79` calls `GetProcessMemoryInfo` as well as
  `GetProcessTimes`, but the only caller, `dt_get_utime`
  (`darktable.h:765-769`), uses only `ru_utime`. `GetProcessTimes` is coarse
  (assumed about 15 ms, not verified).
- `dt_print` gates argument evaluation on the debug flag
  (`darktable.h:542-556`), so this cost appears under `-d perf` and in the
  `--bench-module` paths, which call `dt_get_times` directly
  (`pixelpipe_hb.c:1725-1736, 2066-2073`).

## 8. Items not specific to Windows

- SQLite sets only `synchronous = OFF`, `journal_mode = MEMORY` and
  `page_size = 32768` (`database.c:4434-4438`), after open and attach. No
  `cache_size`, `temp_store` or `mmap_size` anywhere in `src/`. Whether the
  late `page_size` changes an existing database is not runtime-tested.
- `quick_check` runs on `data.db` and `library.db` when they already exist
  (`database.c:4454, 4625`), so startup grows with library size.
- The memory budget is a fraction of total RAM (default 512/1024,
  `darktable.c:2332-2350`, `3071-3080`), not free RAM. On Windows the
  `GlobalMemoryStatusEx` return value is unchecked (`darktable.c:767-770`).
- With redirected output, stdout and stderr are unbuffered
  (`src/main.c:172-173`). Cost depends on how much is logged.
- Worker threads are `omp_get_num_procs()` (`darktable.h:813-820`). No
  processor-group or hybrid-core policy. Whether it matters depends on the
  OpenMP runtime and the Windows scheduler.

## Not verified

- Timing outside the thumbnail cache write test above. Only that one was run on
  Windows, and with three runs per build.
- winpthreads rwlock and condition variable cost: `dtpthread.h` has no Windows
  branch, so that cost lives outside this repository.
- GLib `g_usleep`, GPU timeout behavior, `GetProcessTimes` resolution, ifunc
  support on MinGW.

## What users can do today

- Compare OpenCL on and off with `darktable -d perf -d opencl`. Integrated
  GPUs are often slower than the CPU. Run `darktable-cltest` to see devices.
- Exclude darktable's config, cache and library directories from antivirus
  scanning.
- Keep library, cache and images on a local SSD, not a network share or a
  cloud-synced folder.
- Raise the memory settings in the processing preferences.
- For a build from source, do not set `BINARY_PACKAGE_BUILD` (section 1).
