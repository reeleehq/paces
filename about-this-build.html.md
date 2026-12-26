# About this build

This documentation was built on **2026-12-26 12:29 UTC** from commit 2621e31 on branch main, for **paces 0.0.66** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 2621e31fbf8f9f917f96d85d86b5212a915ebe3e |
| Branch              | main                                     |
| Tags at this commit | 0.0.66                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/reeleehq/paces        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | reeleehq/paces                                                                |
| Run          | 51947490617                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 87f405921e0f7048f0efb851acca3b3ce04248be (in the history of the built commit) |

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

Latest release: 0.0.66, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/reeleehq/paces && cd paces
git checkout 2621e31fbf8f9f917f96d85d86b5212a915ebe3e
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
