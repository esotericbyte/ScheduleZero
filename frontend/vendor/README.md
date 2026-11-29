# Vendored packages

## app-shell-0.4.0.tgz

The shared app shell on Skeleton 5: the top bar, the app header, the body, the
version dialog and the table scroll container. Its `package.json` declares the
MIT licence.

1. Source: the `rlp` repository, `packages/app-shell`, commit
   `104db92a711f2359c3c5c50cf3a4841d5401aaf9` (rlp main, 2026-11-27).
2. Made with `npm pack` in that directory. The package is its Svelte and TypeScript
   source; this app's Vite and Svelte compile it.
3. sha256 `f574c64880d329d6817e78d53f5f64f7311299f2f13eacb519ccb2b8fc55b1e2`.
   Check it with `sha256sum vendor/app-shell-0.4.0.tgz`.
4. `package.json` depends on it as `file:vendor/app-shell-0.4.0.tgz`, so an install
   needs nothing outside this repository and the npm registry. Its peers (Skeleton 5,
   Svelte, Tailwind, Lucide) are this app's own dependencies.

To take a later version, pack it again from its source, replace the tarball, update
the `file:` reference and run `npm install`, then record the new commit and checksum
here. What a consumer has to change for each version is in the package's own
`CHANGELOG.md`.
