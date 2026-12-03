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

## 2. Test data and directories

Pick a folder of images on a local drive, not a network share. For test B you
want several hundred raw files. Copies of a few files are fine.

Everything below uses throwaway directories, so it does not touch your real
library or cache. The layout matters:

- One config directory and one library, shared by both builds. The images get
  the same IDs in both, and the cache subdirectory name is a hash of the
  library path, so it comes out the same for both builds.
- One cache directory per build (`cache-base`, `cache-fix`). Never point both
  builds at the same cache. The write path skips thumbnails that already exist,
  so the second build would find the first one's files and write nothing.
- A throwaway cache for the import step, deleted afterwards, so the import
  does not pre-fill either test cache.

```bash
RUN=/c/dt-test/run1
rm -rf "$RUN"
mkdir -p "$RUN"

# the same paths in Windows form, for darktable's own arguments
WRUN=C:/dt-test/run1
CONF=$WRUN/conf
LIB=$WRUN/lib.db

# options after --core go to the darktable core, for the generate-cache tool
CORE_BASE="--core --configdir $CONF --library $LIB --cachedir $WRUN/cache-base --conf cache_disk_backend=true"
CORE_FIX="--core --configdir $CONF --library $LIB --cachedir $WRUN/cache-fix --conf cache_disk_backend=true"
```

Antivirus can dominate the numbers. Run once with the test directory
`C:\dt-test` excluded from scanning and once without, and say which is which.

## Import once

Import with either build (the library format is the same). Start the
GUI with the shared config and library and the throwaway cache:

```bash
/c/dt-fix/bin/darktable.exe --configdir $CONF --library $LIB \
    --cachedir $WRUN/cache-import
```

Import the image folder, wait for the import to finish, close darktable, then
remove the import cache and keep a pristine copy of the library:

```bash
rm -rf "$RUN/cache-import"
cp "$RUN/lib.db" "$RUN/lib-pristine.db"
```

## Test A: write path works, no empty files

Goal: each build writes valid thumbnails and leaves no 0-byte files.

1. Fixed build, all sizes:

   ```bash
   /c/dt-fix/bin/darktable-generate-cache.exe --max-mip 4 $CORE_FIX
   ```

2. Count the files, and look for empty ones:

   ```bash
   find "$RUN/cache-fix" -name '*.jpg' | wc -l
   find "$RUN/cache-fix" -name '*.jpg' -size 0
   ```

3. Baseline build, into its own cache:

   ```bash
   /c/dt-base/bin/darktable-generate-cache.exe --max-mip 4 $CORE_BASE
   find "$RUN/cache-base" -name '*.jpg' | wc -l
   find "$RUN/cache-base" -name '*.jpg' -size 0
   ```

Expected for the fix: a file count of images times 5 (mips 0 to 4) for
images that processed successfully, and no output from the `-size 0` search.
Fewer files usually mean an image failed to load. Open a few jpgs in an image
viewer.

Report whether the baseline also gives no empty files. If it produces some,
that confirms the open-handle problem.

## Test B: write timing, baseline against fix

Goal: see whether dropping the second open changes the time to fill the cache.

Each run starts from an empty cache for that build and from the same library:

```bash
rm -rf "$RUN/cache-base"
cp "$RUN/lib-pristine.db" "$RUN/lib.db"
time /c/dt-base/bin/darktable-generate-cache.exe --max-mip 4 $CORE_BASE

rm -rf "$RUN/cache-fix"
cp "$RUN/lib-pristine.db" "$RUN/lib.db"
time /c/dt-fix/bin/darktable-generate-cache.exe --max-mip 4 $CORE_FIX
```

Run each three times, alternating, and take the median. Note the image count
and whether antivirus was on. Add `-d perf` after `--core` if you want the
tool's own timings. The Test A runs do not count, they are warm-up.

Expected: the fix is no slower, and possibly a few percent faster. A large
difference either way is worth reporting. Most of the time is JPEG encoding
and image decoding, so a small change here is normal.

## Test C: a damaged cached thumbnail is replaced

Goal: the read path (change 2) removes a bad cache file and the thumbnail is
rewritten, instead of failing on every launch.

Run this for each build against its own cache (`cache-fix` for the fixed
build, `cache-base` for the baseline). The last Test B run of each build must
have left that cache populated. Shown for the fixed build:

1. Replace every cached size of one image with non-empty junk that cannot be
   decoded. Which size the lighttable asks for depends on the thumbnail size
   and the screen, so damaging all of them makes sure the one in use is hit.
   Cached files are named `<image id>.jpg` under the mip level directories
   `0` to `4`:

   ```bash
   IMGID=1
   find "$RUN/cache-fix" -name "$IMGID.jpg" | while read -r FILE; do
       printf 'damaged thumbnail\n' > "$FILE"
       ls -l "$FILE"
   done
   ```

2. Start the build with `-d cache` and look at that image in the lighttable
   (scroll to it, or use a collection with only that image). Send the log
   somewhere you can read it:

   ```bash
   /c/dt-fix/bin/darktable.exe -d cache \
       --configdir $CONF --library $LIB --cachedir $WRUN/cache-fix \
       2> "$RUN/fix-launch1.log"
   ```

   With stderr redirected like this, the file is the log. If it is empty,
   check that `-d cache` was parsed and that the damaged image was really
   displayed. Only a launch without redirection writes to
   `%USERPROFILE%\Documents\Darktable\darktable-log.txt`.
3. Close darktable. Check `grep "failed to decompress" "$RUN/fix-launch1.log"`
   and `ls -l "$FILE"`.
4. Start it again the same way, view the same image, close it, and grep the
   second log (`fix-launch2.log`) for the same message.

Expected with the fix: the message appears in the first launch only, and the
file is a valid JPEG of normal size afterwards. Make sure the image really
was displayed: image ID 1 must be visible in the lighttable (the log lines
`grab mip N for ID=...` show which size was requested).

Repeat with `/c/dt-base/bin/darktable.exe` and `cache-base` (logs
`base-launch1.log`, `base-launch2.log`). Expected there, if Windows refuses to
delete an open file: the message in both launches, and the damaged file still
present with its junk content. If the baseline behaves the same as the fix,
the open-handle theory is wrong for this path. That is a useful result as
well.

## Test D (optional, information only): network-style cache path

The fix does not address this. Skip it if you have no way to reach a UNC path.
It checks that nothing got worse when `statvfs` cannot handle the path.

The idea is a cache directory given as a UNC path (`//server/share/...`).
`src/win/statvfs.c` builds the drive root from the first character of the
path, so `//` produces an invalid root and the call fails. A local drive's
administrative share is the easy way to get such a path, if your account can
use it: `C:\` is `\\localhost\C$`. Check it first:

```bash
ls '//localhost/C$/'
```

If that lists your C: drive, use a directory below it, for example when your
tests live in `C:\msys64\opt\dt-test`:

```bash
/c/dt-fix/bin/darktable-generate-cache.exe --max-mip 2 \
    --core \
    --cachedir '//localhost/C$/msys64/opt/dt-test/unc-cache' \
    --library $LIB \
    --configdir $CONF \
    --conf cache_disk_backend=true
```

Expected on both builds: the message `couldn't determine free space available`
and no thumbnails written. Report whether the fixed build leaves any 0-byte
file in that directory. It should not, since it no longer creates the file
before the check. If the `ls` fails, skip this test.

## What to report

For each test: baseline or fix, pass or fail, anything unexpected, and for B
the three timings per build. Also say:

- the Windows version and the drive type (SSD or HDD, local or not)
- whether antivirus was active on the test directory
- the commit hashes you built (`git log -1 --format=%h` in each tree)
- whether OpenCL was on, if you ran the GUI

Clean up with `git worktree remove ../darktable-base` and by deleting
`C:\dt-test`, `C:\dt-base` and `C:\dt-fix`.
