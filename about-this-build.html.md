# About this build

This documentation was built on **2026-12-24 02:24 UTC** from commit 074bf94 on branch main, for **paces 0.0.65** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.65) is ahead of the latest release on PyPI (0.0.64): these docs describe unreleased code.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 074bf945f9ca5dd7cd68453fddd4042795ca9999 |
| Branch              | main                                     |
| Tags at this commit | 0.0.65                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/reeleehq/paces        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | reeleehq/paces                                                                |
| Run          | 51490503762                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 6e963b0dae561ab7edf756dbd378c0295779d029 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                             |
|---------------|-----------------------------|
| theme         | auto (Sphinx theme shibuya) |
| accent        | #923719                     |
| api_generator | autosummary                 |
| ignore        | tests/, scrap/, examples/   |
| agent_outputs | true                        |
| aggregates    | md                          |
| ai_artifacts  | true                        |

## Package on PyPI

Latest release: 0.0.64, older than the documented version (0.0.65).

## Reproduce

```bash
git clone https://github.com/reeleehq/paces && cd paces
git checkout 074bf945f9ca5dd7cd68453fddd4042795ca9999
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
