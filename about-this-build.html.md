# About this build

This documentation was built on **2026-12-27 05:50 UTC** from commit 65f465a on branch main, for **paces 0.0.69** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 65f465aca4b1c4cbc69de0e0f23a7a8d23eaf00f |
| Branch              | main                                     |
| Tags at this commit | 0.0.69                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/reeleehq/paces        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | reeleehq/paces                                                                |
| Run          | 52064702315                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | bf984f2ef6c4ecc7b8f935d2f347c7de0a3a3bdd (in the history of the built commit) |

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

Latest release: 0.0.69, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/reeleehq/paces && cd paces
git checkout 65f465aca4b1c4cbc69de0e0f23a7a8d23eaf00f
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
