---
name: release-package
description: Assemble or refresh a release package from an explicit folder-only release manifest. Use when a user asks to prepare a distributable subset of this repository, copy approved directories into packages/, or verify that a package excludes private and research material.
---

# Release Package

Treat the repository as the source workspace, not as a release artifact. Do
not create a package unless the user explicitly asks to apply a named release
manifest.

## Input

Use a user-reviewed TOML file that contains only an output directory and
source-to-destination folder mappings. Start from
[assets/release_folders.toml](assets/release_folders.toml). Do not add
file-level allowlists, site paths, credentials, environment values, or package
metadata to this manifest.

## Procedure

1. Read the manifest and resolve each source and destination from the
   repository root. Require the output to be under `packages/`.
2. Reject a source or destination in `private/`, `research/`, `.git/`, cache
   directories, or outside the repository. Reject duplicate destinations and
   any destination which would contain the output root.
3. In plan mode, report the exact directory mappings and excluded roots; make
   no filesystem changes.
4. On explicit apply, copy each complete source directory into a fresh package
   directory. Never modify or remove source directories. Refuse an existing
   output unless the user explicitly authorizes replacement.
5. Inspect the resulting package tree. Confirm it contains only the declared
   destination folders and no private, research, OA, PDK, raw-run, or cached
   content. Report the copied directory list and verification result.

The AI performs this procedure directly; this skill intentionally provides no
build script. Keep templates and any future release-specific resources inside
this skill.
