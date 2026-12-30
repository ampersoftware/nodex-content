# Contributing to the Nodex registry

Thanks for helping out. New entries, newer versions and corrections are all welcome.

Security issues don't belong in a public issue: see [`SECURITY.md`](SECURITY.md).

## Adding an overlay

Add an overlay when a repository has releases with compiled files, and either other plugins need it or its releases have
several archives. Create `packages/github/{owner}/{repository}.yaml`, in lowercase:

```yaml
# yaml-language-server: $schema=../../../schema/overlay.schema.json
name: Freak Fortress 2 Rewrite
asset: New-Install-Package-*.zip
provides:
  - sm-lib:freak_fortress_2
```

- `asset` is the archive to install. Leave it out when there is only one. `*` stands for the version. Choose the archive
  for Linux and SourceMod 1.12, which is what Nodex runs.
- `provides` lists what other plugins need it for: `sm-ext:` and the name of an extension file up to `.ext`, or
  `sm-lib:`
  and the name of a `.smx` file, in lowercase.

## Adding a package

Add a package when the author publishes compiled files somewhere else than in GitHub releases. Create
`packages/registry/{id}.yaml`. [`tf2items.yaml`](packages/registry/tf2items.yaml) is an example.

- Link to where the author publishes the files. We don't accept copies hosted by somebody else, or builds of your own.
- A link must always lead to the same file. For a file in a repository, use a link with the commit, not the branch.
- An archive is unpacked at the directory of the game, so its paths start with `addons/`. `skip` leaves files out.
- A single file needs a `path`, where it goes from the directory of the game.
- When you add a version, put it first and keep the older ones.

To get the hash of a file:

```shell
curl -sL https://example.com/plugin.zip | sha256sum
```

## Both kinds

`requires` lists what a plugin needs that its compiled files don't say. This is rare: Nodex reads the plugins and
extensions a `.smx` asks for by itself.

The files in [`schema/`](schema) describe every field. Editors with a YAML language server check them as you type.

## Checks

You need Python 3.10 or later:

```shell
pip install -r requirements.txt
python scripts/verify.py
```

It downloads what the entries link to and compares the hashes. It also checks that the newest GitHub release has what the
overlay says. Set `GITHUB_TOKEN` if GitHub refuses the requests because there were too many.

Every pull request runs it, and validates the entries against the schemas. Both also run every week, to find links that
stopped working.

If you change `scripts/verify.py`, run its tests with `python -m unittest discover tests`.

## Pull requests

- Keep each pull request to one plugin.
- Write the title as a plain sentence, such as "Add TF2Items".
