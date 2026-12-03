# Manual test: thumbnail cache write and read path on Windows

Checks the thumbnail disk cache changes made for section 2 of
[windows_performance_investigation.md](windows_performance_investigation.md).
The change was built and run on Linux only. This guide is for confirming it
on Windows, in an MSYS2 UCRT64 build, and for finding out whether it makes a
measurable difference there.

## What changed

1. `_mipmap_cache_deallocate_dynamic` (`src/common/mipmap_cache.c`) no longer
   opens the target file itself before `dt_imageio_jpeg_write` opens it again.
   The free-space check runs `statvfs` on the cache directory instead of on
   the file.
2. `_mipmap_cache_allocate_dynamic` closes a cached JPEG before unlinking it
   when decoding fails. It used to unlink while the file was still open.
3. `dt_imageio_jpeg_write_with_icc_profile` (`src/imageio/imageio_jpeg.c`)
   closes its file on the libjpeg error path. It used to leak the handle, so
   the caller's `g_unlink` ran against an open file.

What each change should do on Windows, all of it untested there:

- Items 2 and 3 only matter if Windows refuses to delete an open file. The
  CRT `fopen` does not pass `FILE_SHARE_DELETE`, so the baseline may keep a
  bad cache file. The fixed build should replace it.
- Item 1 saves one open and one close per thumbnail written.

Not changed, so do not expect improvement from it: the cache lock held across
file I/O, and `statvfs` failing on UNC cache directories.

## 1. Build two copies

You need a baseline and the fix to compare. The baseline is the notes commit
`6264790ade`, the parent of the fix commit on branch `win-perf-investigation`.

In the MSYS2 UCRT64 shell, with the dependencies from the README installed:

```bash
# baseline
git worktree add ../darktable-base 6264790ade
cd ../darktable-base
./build.sh --build-type Release --build-generator Ninja \
    --prefix /c/dt-base --install

# fix
cd ../darktable
git switch win-perf-investigation
./build.sh --build-type Release --build-generator Ninja \
    --prefix /c/dt-fix --install
```

No `--sudo`. Use the same build type and options for both, otherwise the
timings in test B are not comparable. Binaries then live in `C:\dt-base\bin`
and `C:\dt-fix\bin`.

If you only want to check that it works and not compare, build the fix only
and skip tests B and C.

## 2. Test data

- Pick a folder of images on a local drive, not a network share. For test B
  you want several hundred raw files. Copies of a few files are fine.
- Every run below uses throwaway directories, so it does not touch your real
  library or cache. Make a fresh set per run:

```bash
RUN=/c/dt-test/run1
rm -rf "$RUN"
mkdir -p "$RUN"
# options after --core go to the darktable core, for the generate-cache tool
CORE="--core --configdir C:/dt-test/run1/conf --cachedir C:/dt-test/run1/cache --library C:/dt-test/run1/lib.db --conf cache_disk_backend=true"
```

Antivirus can dominate the numbers. Run once with the test directory
`C:\dt-test` excluded from scanning and once without, and say which is which.

## Test A: write path works, no empty files

Goal: the fixed build writes valid thumbnails and leaves no 0-byte files.

1. Import the images with the fixed build: start `C:\dt-fix\bin\darktable.exe`
   with `--configdir`, `--cachedir` and `--library` pointing at the run
   directory, import the folder, wait for thumbnails, close darktable.
2. Generate all sizes:

   ```bash
   /c/dt-fix/bin/darktable-generate-cache.exe --max-mip 4 $CORE
   ```

3. Count the files, and look for empty ones:

   ```bash
   find "$RUN/cache" -name '*.jpg' | wc -l
   find "$RUN/cache" -name '*.jpg' -size 0
   ```

Expected: a file count of images times 5 (mips 0 to 4) for images that
processed successfully, and no output from the second `find`. Fewer files
usually mean an image failed to load. Check a few jpgs open in an image viewer.

Repeat with the baseline build. Report whether it also gives no empty files.
If it does produce some, that confirms the open-handle problem.

## Test B: write timing, baseline against fix

Goal: see whether dropping the second open changes the time to fill the cache.

Use the same imported library for both builds, and a fresh cache directory
for each run. Copy `lib.db` and `conf` once after importing, then restore
them before every run so both start from the same state.

```bash
rm -rf "$RUN/cache"
time /c/dt-base/bin/darktable-generate-cache.exe --max-mip 4 $CORE
rm -rf "$RUN/cache"
time /c/dt-fix/bin/darktable-generate-cache.exe --max-mip 4 $CORE
```

Run each three times, alternating, and take the median. Note the image count
and whether antivirus was on. Add `-d perf` after `--core` if you want the
tool's own timings.

Expected: the fix is no slower, and possibly a few percent faster. A large
difference either way is worth reporting. Most of the time is JPEG encoding
and image decoding, so a small change here is normal.

## Test C: a damaged cached thumbnail is replaced

Goal: the read path (change 2) removes a bad cache file and the thumbnail is
rewritten, instead of failing on every launch.

1. After test A, with the fixed build's cache, replace one thumbnail with
   non-empty junk that cannot be decoded. Mip 2 is used by the lighttable at common
   sizes; pick any image:

   ```bash
   FILE=$(find "$RUN/cache" -path '*/2/*.jpg' | head -1)
   echo "$FILE"
   printf 'damaged thumbnail\n' > "$FILE"
   ls -l "$FILE"
   ```

2. Start the fixed build with `-d cache` and look at that image in the
   lighttable (scroll to it, or use a collection with only that image). Send
   the log somewhere you can read it:

   ```bash
   /c/dt-fix/bin/darktable.exe -d cache \
       --configdir C:/dt-test/run1/conf --cachedir C:/dt-test/run1/cache \
       --library C:/dt-test/run1/lib.db 2> "$RUN/launch1.log"
   ```

   With stderr redirected like this, `launch1.log` is the log. If it is
   empty, check that `-d cache` was parsed and that the damaged image was
   really displayed. Only a launch without redirection writes to
   `%USERPROFILE%\Documents\Darktable\darktable-log.txt`.
3. Close darktable. Check `grep "failed to decompress" "$RUN/launch1.log"`
   and `ls -l "$FILE"`.
4. Start it again the same way, view the same image, close it, and grep the
   second log (`launch2.log`) for the same message.

Expected with the fix: the message appears in the first launch only, and the
file is a valid JPEG of normal size afterwards. Make sure the image really
was displayed, and that the mip level you damaged is the one it used (the
log lines `grab mip N for ID=...` show which).

Repeat with the baseline build on a freshly damaged copy. Expected there, if
Windows refuses to delete an open file: the message in both launches, and the
damaged file still present with its junk content. If the baseline
behaves the same as the fix, the open-handle theory is wrong for this path.
That is a useful result as well.

## Test D (information only): UNC cache directory

The fix does not address this, but check that nothing got worse.

```bash
/c/dt-fix/bin/darktable-generate-cache.exe --max-mip 2 \
    --core \
    --cachedir //localhost/c$/dt-test/unc-cache \
    --library C:/dt-test/run1/lib.db \
    --configdir C:/dt-test/run1/conf \
    --conf cache_disk_backend=true
```

Expected on both builds: the message `couldn't determine free space available`
and no thumbnails written, since `src/win/statvfs.c` only handles drive
letters. Report whether the fixed build leaves any 0-byte file there. It
should not, since it no longer creates the file before the check.

## What to report

For each test: baseline or fix, pass or fail, anything unexpected, and for B
the three timings per build. Also say:

- the Windows version and the drive type (SSD or HDD, local or not)
- whether antivirus was active on the test directory
- the commit hashes you built (`git log -1 --format=%h` in each tree)
- whether OpenCL was on, if you ran the GUI

Clean up with `git worktree remove ../darktable-base` and by deleting
`C:\dt-test`, `C:\dt-base` and `C:\dt-fix`.
