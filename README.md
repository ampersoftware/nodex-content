<p align="center">
  <img src="art/nodex_github.png" alt="Nodex">
</p>

<p align="center">
  <strong>Nodex Registry</strong>
</p>

<p align="center">
  <a href="https://github.com/ampersoftware/nodex-registry/actions/workflows/check.yml"><img src="https://github.com/ampersoftware/nodex-registry/actions/workflows/check.yml/badge.svg" alt="Check"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="#what-an-entry-does">What an entry does</a> ·
  <a href="#adding-an-entry">Adding an entry</a> ·
  <a href="#license">License</a>
</p>

---

Nodex is a control panel for running dedicated game servers on your own hardware. It installs SourceMod plugins straight
from their GitHub releases, and reads from the compiled files what a plugin needs. This registry holds what those files
don't say, such as where to get an extension that has no GitHub releases.

The registry holds no plugins, only links to where their authors publish them, with the hash of each file where we list
it ourselves.

> The Nodex panel does not read the registry yet. Until it does, the format may still change.

## What an entry does

There are two kinds of entries, each a YAML file:

| Kind    | File                                        | Use it for                                                                                                    |
|---------|---------------------------------------------|---------------------------------------------------------------------------------------------------------------|
| Package | `packages/registry/{id}.yaml`               | A plugin or extension without usable GitHub releases. Lists every version with its files and their hashes.    |
| Overlay | `packages/github/{owner}/{repository}.yaml` | A repository with releases. Names the archive to install when there are several, and what others need it for. |

Both list under `provides` what other plugins can need them for. `sm-ext:tf2items` is the extension `tf2items`, and
`sm-lib:tf2attributes` the plugin `tf2attributes.smx`. That is how Nodex can find the package a plugin is missing.

A plugin that installs from its GitHub link and that no other plugin needs doesn't have to be here.

## Adding an entry

Everyone may propose one. [`CONTRIBUTING.md`](CONTRIBUTING.md) explains the format and the checks.

An entry means that its files are the ones the author published. It doesn't mean that we reviewed what the plugin does.

## License

The entries and scripts are released under the [MIT License](LICENSE). The plugins they link to have licenses of their
own.

The registry is not affiliated with AlliedModders, Valve or the authors of the plugins.
