---
title: Code quality baseline
status: current
last_reviewed: 2026-12-17
---

# Code quality baseline, 17 December 2026

## Question

Does the workspace pass its Rust checks? What would fail if CI checked the formatting, lint rules and types of the portal too?

## Method

Checked [1d35e7f](https://github.com/CrackedOnTiti/VigilanSee/tree/1d35e7fce97364ec4060dfb22e6a2daab9a8dd7d) on 17 December 2026. All checks ran locally on Ubuntu 24.04 under WSL, with Rust 1.99.0, Node 22.24.0 and npm 11.13.0. The [portal image](../../portal/Dockerfile) also builds with Node 22. The [Rust checks](../../.github/workflows/ci.yml) already run in CI. The portal checks below are a trial.

## Result

The Rust workspace and the [portal](../../portal) both build. The portal build misses five untyped parameters and a call that can pass `null` to the renderer.

| Check | Result |
| --- | --- |
| Rustfmt, Clippy and locked build | No formatting changes, 0 warnings, 0 errors |
| Rust tests | 9 passed, 3 [live R2 tests](../../vigilansee-parser/src/lib.rs#L100-L120) ignored |
| Portal install and production build | Passed |
| Biome lint | 0 errors, 1 warning, 1 information message |
| Biome format | 1 file would change |
| TypeScript with `checkJs` and `strict` | 6 errors |

Count each type diagnostic once and each file the formatter would change once. Keep the counts separate. Biome and TypeScript both report on the same Webpack parameter.

## Debt to track

| Where | Finding | Next step |
| --- | --- | --- |
| [Webpack](../../portal/webpack.config.js#L1-L5) | Biome flags the unused `env` argument and suggests `node:path`. Both arguments lack types (TS7006). | Keep the first argument in place, rename it to `_env`, type both arguments and use `node:path`. |
| [Link helper](../../portal/src/index.js#L16) | `sel`, `href` and `text` lack types (TS7006). | Give them string types in JSDoc. |
| [Mount point](../../portal/src/index.js#L66) | `getElementById` can return `null` (TS2345). | Check the element before calling `patch`. |
| [Portal entry point](../../portal/src/index.js) | The file differs from Biome's output. | Format it with the settings below. |

## Rules and limits

- Rustfmt uses its defaults. Clippy treats warnings as errors so a new warning fails the build.
- Biome uses the recommended rules. None were switched off. Use two spaces to match the existing indentation. Fix the line width at 100 so that repeat runs use the same wrapping.
- TypeScript checks JavaScript without emitting files. Strict mode catches missing types and unchecked nulls. The declarations below cover the CSS and PNG imports handled by [Webpack](../../portal/webpack.config.js).
- The [HTML template](../../portal/public/index.html) contains Webpack expressions. The production build processes it. Biome checks the source files listed below. Generated bundles, dependencies and the lockfile are outside the formatting count.
- The Rust tests did not contact R2. They give no result for a live bucket.

## Repeat the checks

From the repository root with the Rust dependencies cached:

~~~sh
cargo fmt --all -- --check
cargo clippy --workspace --locked --offline --all-targets --all-features -- -D warnings
cargo build --workspace --locked --offline --all-targets
cargo test --workspace --locked --offline --all-features
~~~

For the portal, start from a clean checkout with LF line endings. Create a temporary `tools/` directory next to `portal/` and put the three files below in it. This keeps the trial tools out of the portal lockfile. Run the commands separately. The format and type checks return a non-zero exit code on this commit.

~~~sh
npm install --prefix tools --ignore-scripts --no-audit --no-fund @biomejs/biome@2.6.11 typescript@5.9.3 @types/node@22.20.8
cd portal
npm ci --ignore-scripts --no-audit --no-fund
../tools/node_modules/.bin/biome lint --config-path ../tools/biome.json src/index.js src/style.css webpack.config.js
../tools/node_modules/.bin/biome format --config-path ../tools/biome.json src/index.js src/style.css webpack.config.js package.json
../tools/node_modules/.bin/tsc -p ../tools/tsconfig.json --pretty false
npm run build
~~~

`tools/biome.json`

~~~json
{
  "$schema": "https://biomejs.dev/schemas/2.6.11/schema.json",
  "formatter": { "indentStyle": "space", "lineWidth": 100 },
  "linter": { "rules": { "preset": "recommended" } }
}
~~~

`tools/tsconfig.json`

~~~json
{
  "compilerOptions": {
    "allowJs": true,
    "checkJs": true,
    "noEmit": true,
    "strict": true,
    "noUncheckedSideEffectImports": true,
    "target": "ES2022",
    "module": "Preserve",
    "moduleResolution": "Bundler",
    "lib": ["ES2022", "DOM"],
    "types": ["node"],
    "typeRoots": ["./node_modules/@types"]
  },
  "include": ["../portal/src/**/*.js", "../portal/webpack.config.js", "./portal-assets.d.ts"]
}
~~~

`tools/portal-assets.d.ts`

~~~ts
declare module "*.png" {
  const url: string;
  export default url;
}
declare module "*.css" {}
~~~
