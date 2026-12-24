# About this build

This documentation was built on **2026-12-24 01:15 UTC** from commit 1c94aa7 on branch main, for **paces 0.0.63** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.63) is behind the latest release on PyPI (0.0.64): `pip install paces` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 1c94aa7324219f4add8c3755e7909eb3be0c62df |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/reeleehq/paces        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | reeleehq/paces                                                                |
| Run          | 51480180363                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 1c94aa7324219f4add8c3755e7909eb3be0c62df (in the history of the built commit) |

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

Latest release: 0.0.64, newer than the documented version (0.0.63).

## Reproduce

```bash
git clone https://github.com/reeleehq/paces && cd paces
git checkout 1c94aa7324219f4add8c3755e7909eb3be0c62df
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
