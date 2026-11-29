# Release licence receipts

The release pipeline must produce redistribution and corresponding-source
receipts for the exact final Linux ARM64 and Linux x64 prodesk archives. Publish
ViewPoint's own code on GitHub under `AGPL-3.0-only`. Identify the terms of every
shipped dependency and other redistributed item, and verify AGPL compatibility
where shipped code is combined with ViewPoint. Check separately distributed
works against their own terms.

## Inventory and redistribution evidence

Answers: what must a release archive's licence inventory identify?

- Bind each receipt to the release version, architecture, signed source commit,
  build job, final archive name and SHA-256 digest. Verify against the final
  archive bytes.
- Inventory the files in each archive, including nested archives and images.
  Map shipped code and assets to archive paths, digests, exact upstream
  versions or source commits, applicable SPDX identifiers or licence texts,
  and the included notice paths. Use the actual build inputs to account for
  linked and bundled dependencies. Record rights evidence for components with
  separate terms and record any obligations those terms impose.
- Account for the engine, native tools, guest-command broker, Rewind broker,
  BusyBox, guest kernel, VM images and Browser/Program images when included.
  Inventory image contents by immutable digest. For an operator-supplied item
  omitted from the archive, verify its absence and record that disposition.
  See the [ARM64 capsule asset notices](ARM64_CAPSULE_ASSET_NOTICES.md).
- Verify the included licence and notice bytes against the applicable upstream
  grants. Carry the [Wails MIT grant](../components/OpenSuperficies/cockpit/frontend/wailsjs/LICENSE)
  and the DejaVu/Bitstream Vera font terms when their payloads ship. Preserve
  the Android robot attribution and both Vision Engine wheel notices when
  those assets ship. See the [repository notice](../NOTICE-EVALUATION.md).

## Source correspondence and publication

Answers: what must the pipeline prove about corresponding source?

- Map each shipped work with a source obligation to its exact corresponding
  source. Record the source archive digest or immutable revision, the build
  inputs linking it to the binary, and the recipient-accessible publication
  location. Include the relevant source files, dependencies that form part of
  that work's corresponding source, modifications, configuration, and build
  and installation scripts. Provide installation information where the
  applicable licence requires it.
- Verify source correspondence to the actual builds of separately licensed
  binaries such as BusyBox and the guest kernel. For redistributed VM and
  Browser/Program images, apply the same check to the works they contain.
- Publish the receipts, notices and required source access with the release.
  Verify that recipients can obtain the exact source and that the delivery
  method meets each licence's requirements for that form of distribution.
  A branch name or a link to an unmodified upstream tree cannot identify
  unpublished changes used in a build.

## Release decision and model slots

Answers: what blocks archive publication and who licenses models?

The release owner holds publication for an archive when inventory, applicable
rights, notices, required source correspondence, source access or verification
evidence is missing. Receipts for the final ARM64 and x64 archives are
**ABSENT — do not invent** in this repository at the rehearsal candidate.

Models are user-supplied slots. Users are responsible for the licences of the
models they obtain and use. Record the absence of model weights from release
archives. These publication checks do not gate product features by licence.
