"""Downloads what the entries link to, and checks that it matches its hash and has what the entry says."""

import fnmatch
import hashlib
import io
import json
import os
import re
import sys
import tarfile
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 64 * 1024 * 1024
ARCHIVES = ('.zip', '.tar.gz', '.tgz')
IDENTITY = re.compile(r'registry:[a-z0-9-]+|github:[a-z0-9-]+/[a-z0-9._-]+')


def load(root: Path) -> dict[str, dict]:
    """Read all entries, keyed by identity such as `github:flaminsarge/tf2attributes`."""
    packages = root / 'packages'
    entries = {}

    for path in sorted(packages.rglob('*')):
        if path.is_file():
            source, _, name = path.relative_to(packages).as_posix().partition('/')
            entries[f'{source}:{name.removesuffix(".yaml")}'] = yaml.safe_load(path.read_text('utf-8'))

    return entries


def fetch(url: str) -> bytes:
    headers = {'User-Agent': 'nodex-registry'}

    if url.startswith('https://api.github.com/') and os.environ.get('GITHUB_TOKEN'):
        headers['Authorization'] = f'Bearer {os.environ["GITHUB_TOKEN"]}'

    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
        contents = response.read(MAX_BYTES + 1)

    if len(contents) > MAX_BYTES:
        raise ValueError(f'{url} is larger than {MAX_BYTES // 1024 // 1024} MB')

    return contents


def file_names(filename: str, contents: bytes) -> list[str]:
    """List the files of an archive. Any other file is only itself."""
    if filename.endswith('.zip'):
        with zipfile.ZipFile(io.BytesIO(contents)) as archive:
            return [name for name in archive.namelist() if not name.endswith('/')]

    if filename.endswith(ARCHIVES):
        with tarfile.open(fileobj=io.BytesIO(contents), mode='r:gz') as archive:
            return [member.name for member in archive.getmembers() if member.isfile()]

    return [filename]


def capabilities(names: list[str]) -> set[str]:
    """Name what files provide the way the panel does. SourceMod loads no plugin from a disabled or optional folder by itself."""
    found = set()

    for path in map(str.lower, names):
        name = path.rpartition('/')[2]

        if name.endswith('.so'):
            found.add('sm-ext:' + name.partition('.ext')[0])
        elif name.endswith('.smx') and '/disabled/' not in path and '/optional/' not in path:
            found.add('sm-lib:' + name.removesuffix('.smx'))

    return found


def missing_capabilities(entry: dict, names: list[str]) -> list[str]:
    return [f'provides {capability}, but has no such file' for capability in entry['provides'] if capability not in capabilities(names)]


def verify_release(entry: dict, release: dict) -> list[str]:
    problems = []
    names: list[str] = []

    for file in release['files']:
        contents = fetch(file['url'])

        if hashlib.sha256(contents).hexdigest() != file['sha256']:
            problems.append(f'{file["url"]} does not match its sha256')
            continue

        if 'path' in file:
            names.append(file['path'])
            continue

        archived = file_names(file['url'], contents)
        problems += [f'{file["url"]} has no {path} to skip' for path in file.get('skip', []) if path not in archived]
        names += [name for name in archived if name not in file.get('skip', [])]

    problems += [f'{name} is in two files of the release' for name in sorted({name for name in names if names.count(name) > 1})]

    return [f'{release["version"]}: {problem}' for problem in problems + missing_capabilities(entry, names)]


def verify_overlay(repository: str, entry: dict) -> list[str]:
    """Check the newest stable release, or the newest one of a repository that only has prereleases."""
    releases = [release for release in json.loads(fetch(f'https://api.github.com/repos/{repository}/releases')) if not release['draft']]
    newest = next((release for release in releases if not release['prerelease']), next(iter(releases), None))

    if newest is None:
        return ['has no releases']

    assets = newest['assets']

    if 'asset' in entry:
        assets = [asset for asset in assets if fnmatch.fnmatchcase(asset['name'], entry['asset'])]

        if len(assets) != 1:
            return [f'{newest["tag_name"]}: {len(assets)} files match {entry["asset"]}, not one']

    names = []

    for asset in assets:
        is_archive = asset['name'].endswith(ARCHIVES)
        names += file_names(asset['name'], fetch(asset['browser_download_url'])) if is_archive else [asset['name']]

    return [f'{newest["tag_name"]}: {problem}' for problem in missing_capabilities(entry, names)]


def verify_requirements(entry: dict, entries: dict[str, dict]) -> list[str]:
    known = entries.keys() | {capability for other in entries.values() for capability in other['provides']}
    problems = []

    for required in entry.get('requires', []):
        if required.startswith('github:'):
            fetch(f'https://api.github.com/repos/{required.removeprefix("github:")}')
        elif required not in known:
            problems.append(f'requires {required}, which no entry is or provides')

    return problems


def verify_entry(identity: str, entries: dict[str, dict]) -> list[str]:
    entry = entries[identity]
    source, _, name = identity.partition(':')

    if not IDENTITY.fullmatch(identity):
        return [f'{identity}: entries are at packages/registry/{{id}}.yaml or packages/github/{{owner}}/{{repository}}.yaml, in lowercase']

    try:
        problems = (
            verify_overlay(name, entry)
            if source == 'github'
            else [problem for release in entry['releases'] for problem in verify_release(entry, release)]
        ) + verify_requirements(entry, entries)
    except (OSError, ValueError, zipfile.BadZipFile, tarfile.TarError) as error:
        problems = [str(error)]

    return [f'{identity}: {problem}' for problem in problems]


def main() -> int:
    entries = load(ROOT)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(lambda identity: verify_entry(identity, entries), entries)
        problems = [problem for result in results for problem in result]

    print('\n'.join(problems) or f'{len(entries)} entries are fine')

    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
