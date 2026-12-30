// Validates the entries against their schema, downloads what they link to, and checks that it matches its hash and has
// what the entry says.

import { createHash } from 'node:crypto';
import { readdir, readFile } from 'node:fs/promises';
import { join, posix, relative } from 'node:path';

import Ajv from 'ajv/dist/2020.js';
import { unzipSync } from 'fflate';
import { entriesSync } from 'tar';
import { parse } from 'yaml';

const ROOT = join(import.meta.dirname, '..');
const MAX_BYTES = 64 * 1024 * 1024;
const TIMEOUT = 120_000;
const WORKERS = 4;
const ARCHIVE = /\.(zip|tar\.gz|tgz)$/;
const LOCATION = /^(registry\/[a-z0-9-]+|github\/[a-z0-9-]+\/[a-z0-9._-]+)\.yaml$/;

const readJson = async (path) => JSON.parse(await readFile(join(ROOT, path), 'utf8'));

const ajv = new Ajv({ allErrors: true })
    .addSchema(await readJson('schema/package.schema.json'), 'package.schema.json')
    .addSchema(await readJson('schema/overlay.schema.json'), 'overlay.schema.json');

/** Lists what is wrong with an entry before anything is downloaded. */
function validate(source, entry) {
    const check = ajv.getSchema(source === 'github' ? 'overlay.schema.json' : 'package.schema.json');

    return check(entry) ? [] : check.errors.map(({ instancePath, message, params }) => [instancePath || '/', message, params.additionalProperty].filter(Boolean).join(' '));
}

/** Reads all entries, keyed by identity such as `github:flaminsarge/tf2attributes`. */
async function load() {
    const packages = join(ROOT, 'packages');
    const files = (await readdir(packages, { recursive: true, withFileTypes: true }))
        .filter((file) => file.isFile())
        .map((file) => relative(packages, join(file.parentPath, file.name)).replaceAll('\\', '/'))
        .sort();

    const entries = new Map();
    const problems = [];

    for (const file of files) {
        if (!LOCATION.test(file)) {
            problems.push(`packages/${file}: entries are at packages/registry/{id}.yaml or packages/github/{owner}/{repository}.yaml, in lowercase`);
            continue;
        }

        const identity = file.replace('/', ':').replace(/\.yaml$/, '');

        try {
            const entry = parse(await readFile(join(packages, file), 'utf8'));
            const invalid = validate(identity.split(':')[0], entry);

            problems.push(...invalid.map((problem) => `${identity}: ${problem}`));

            if (invalid.length === 0) {
                entries.set(identity, entry);
            }
        } catch (error) {
            problems.push(`${identity}: ${error.message}`);
        }
    }

    return { entries, problems, total: files.length };
}

async function download(url) {
    const headers = { 'User-Agent': 'nodex-registry' };

    if (url.startsWith('https://api.github.com/') && process.env.GITHUB_TOKEN) {
        headers.Authorization = `Bearer ${process.env.GITHUB_TOKEN}`;
    }

    try {
        const response = await fetch(url, { headers, signal: AbortSignal.timeout(TIMEOUT) });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const chunks = [];
        let size = 0;

        for await (const chunk of response.body) {
            size += chunk.length;

            if (size > MAX_BYTES) {
                throw new Error(`larger than ${MAX_BYTES / 1024 / 1024} MB`);
            }

            chunks.push(chunk);
        }

        return Buffer.concat(chunks);
    } catch (error) {
        throw new Error(`${url}: ${error.cause?.message || error.message}`, { cause: error });
    }
}

/** Lists the files of an archive. Any other file is only itself. */
function fileNames(filename, contents) {
    if (!ARCHIVE.test(filename)) {
        return [filename];
    }

    const names = [];

    try {
        if (filename.endsWith('.zip')) {
            // The filter sees every file, and refusing them all means nothing is unpacked.
            unzipSync(contents, {
                filter: ({ name }) => {
                    names.push(name);
                    return false;
                },
            });
        } else {
            for (const { path, type } of entriesSync(contents, { strict: true })) {
                if (['File', 'OldFile', 'ContiguousFile', 'SparseFile'].includes(type)) {
                    names.push(path);
                }
            }
        }
    } catch (error) {
        throw new Error(`${filename} cannot be read: ${error.message}`, { cause: error });
    }

    return names.filter((name) => !name.endsWith('/'));
}

/** Names what files provide the way the panel does. SourceMod loads no plugin from a disabled or optional folder by itself. */
function capabilities(names) {
    const found = new Set();

    for (const path of names.map((name) => name.toLowerCase())) {
        const name = path.split('/').at(-1);

        if (name.endsWith('.so')) {
            found.add(`sm-ext:${name.split('.ext')[0]}`);
        } else if (name.endsWith('.smx') && !path.includes('/disabled/') && !path.includes('/optional/')) {
            found.add(`sm-lib:${name.slice(0, -'.smx'.length)}`);
        }
    }

    return found;
}

function missingCapabilities(entry, names) {
    const found = capabilities(names);

    return entry.provides
        .filter((capability) => !found.has(capability))
        .map((capability) => `provides ${capability}, but has no such file`);
}

async function verifyRelease(entry, release) {
    const files = release.files.map(({ url, path }) => posix.basename(path ?? new URL(url).pathname));
    const problems = files.filter((name, index) => files.indexOf(name) !== index).map((name) => `has two files called ${name}`);
    const names = [];

    for (const { url, sha256, path, skip = [] } of release.files) {
        const contents = await download(url);

        if (createHash('sha256').update(contents).digest('hex') !== sha256) {
            problems.push(`${url} does not match its sha256`);
            continue;
        }

        if (path) {
            names.push(path);
            continue;
        }

        const archived = fileNames(url, contents);

        problems.push(...skip.filter((name) => !archived.includes(name)).map((name) => `${url} has no ${name} to skip`));
        names.push(...archived.filter((name) => !skip.includes(name)));
    }

    const repeated = new Set(names.filter((name, index) => names.indexOf(name) !== index));

    problems.push(...[...repeated].sort().map((name) => `${name} is in two files of the release`));
    problems.push(...missingCapabilities(entry, names));

    return problems.map((problem) => `${release.version}: ${problem}`);
}

/** Checks the newest stable release, or the newest one of a repository that only has prereleases. */
async function verifyOverlay(repository, entry) {
    const releases = JSON.parse(await download(`https://api.github.com/repos/${repository}/releases`)).filter(({ draft }) => !draft);
    const newest = releases.find(({ prerelease }) => !prerelease) ?? releases[0];

    if (!newest) {
        return ['has no releases'];
    }

    let { assets } = newest;

    if (entry.asset) {
        const pattern = new RegExp(`^${entry.asset.split('*').map(RegExp.escape).join('.*')}$`);

        assets = assets.filter(({ name }) => pattern.test(name));

        if (assets.length !== 1) {
            return [`${newest.tag_name}: ${assets.length} files match ${entry.asset}, not one`];
        }
    }

    const names = [];

    for (const { name, browser_download_url: url } of assets) {
        names.push(...(ARCHIVE.test(name) ? fileNames(name, await download(url)) : [name]));
    }

    return missingCapabilities(entry, names).map((problem) => `${newest.tag_name}: ${problem}`);
}

async function verifyRequirements(entry, entries) {
    const known = new Set([...entries.keys(), ...[...entries.values()].flatMap(({ provides }) => provides)]);
    const problems = [];

    for (const required of entry.requires ?? []) {
        if (required.startsWith('github:')) {
            await download(`https://api.github.com/repos/${required.slice('github:'.length)}`);
        } else if (!known.has(required)) {
            problems.push(`requires ${required}, which no entry is or provides`);
        }
    }

    return problems;
}

async function verifyEntry(identity, entry, entries) {
    const [source, name] = identity.split(':');
    const problems = [];

    try {
        if (source === 'github') {
            problems.push(...(await verifyOverlay(name, entry)));
        } else {
            for (const release of entry.releases) {
                problems.push(...(await verifyRelease(entry, release)));
            }
        }

        problems.push(...(await verifyRequirements(entry, entries)));
    } catch (error) {
        problems.push(error.message);
    }

    return problems.map((problem) => `${identity}: ${problem}`);
}

const { entries, problems, total } = await load();
const queue = [...entries];

await Promise.all(
    Array.from({ length: WORKERS }, async () => {
        while (queue.length > 0) {
            const [identity, entry] = queue.shift();

            problems.push(...(await verifyEntry(identity, entry, entries)));
        }
    }),
);

console.log(problems.sort().join('\n') || `${total} entries are fine`);
process.exitCode = problems.length > 0 ? 1 : 0;
