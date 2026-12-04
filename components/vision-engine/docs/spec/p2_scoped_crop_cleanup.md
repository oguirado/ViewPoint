# U24-P2-CAND1 scoped crop cleanup

## Ownership and activation

With cleanup enabled, the shared crop writer attaches
`user.vision_engine.crop.v3` to each staged crop inode before the existing
atomic replacement. The attribute binds the directory, canonical filename,
file inode, owner, mode, size, mtime and SHA-256 of the PNG bytes. A new
process can validate a prior crop without a registry, process history, or a
previous reply. Files bearing an earlier marker and untagged files are
preserved. The output contract covers the canonical names emitted by the
current call.

The marker has no persisted ctime. An unchanged VE-owned crop moved out of
its slot and back retains its ownership and is retired when that slot becomes
stale. This is an accepted limitation for VE output returned to its original
slot. A rename to another directory or slot fails the marker identity check.

Cleanup probes the canonical slots from the current count to the existing
cap. It requires a singly linked regular file owned by the effective user,
with matching provenance. It opens without following a symlink or updating
atime and rechecks the named entry, including its live ctime, before unlink.
An advisory directory lock serializes participating writers. While that
lock is held, staging,
publication and removal all resolve relative to the locked directory
descriptor. Callers must coordinate direct edits to the output directory
with describe calls. A caller with write access to the file and its metadata
can fabricate an attribute.

When the cleanup APIs or lock are unavailable or tagging fails, the writer
still publishes the requested crops and skips the stale sweep. Direct
callers can emit crops beyond the wire cap. Those slots receive no marker and
are outside the sweep.

## Foreign files and write scope

Non-crop names, lookalike names, zero-padded names, and nested entries are
outside the lookup set. A caller-owned crop_0.png, crop_4.png or crop_7.png
outside the current emission range is preserved because it lacks matching
provenance. Crop_8.png and crop_99.png are outside the cap. A byte-for-byte
copy or an attribute copied to another inode carries no valid provenance for
that inode. Slots within the current emission range remain output targets
under the incumbent contract.

The attribute lives on the crop inode and the lock lives in the kernel.
The writer stages and removes temporary names only in the output directory.
The scope gate recursively inventories the run-root parent, its private
tmpfs tree, the private TMPDIR and the current directory across fresh CLI
and warm vserve calls. It also checks the identity, mode and xattrs of the
shared tmpfs roots and inspects candidate names directly under those roots.
The inventory includes xattrs on the output directory itself. Controls
exercise a new file, grown files, a same-size rewrite and xattrs on both
directories and files.

## Wire and PNG bytes

Both settings use the existing PNG encoder for crops and marks. Cleanup adds
no PNG chunks or reply fields. The only new output metadata when enabled is
the crop inode attribute. The stage sink, wire schemas, and crop cap retain
their existing formats and values. With cleanup disabled the legacy path
runs without ownership checks, directory locking, or attribute writes.

Arm B uses the candidate checkout with cleanup enabled by default. The
pinned judge supplies its own worker environment and uses the arm label
for measurement. Set VE_STALE_CROP_CLEANUP=0 in a product process to exercise
the legacy path. The activation gate is the pinned acquisition on the clean
candidate checkout. OFF is the negative control for stale-file removal.
