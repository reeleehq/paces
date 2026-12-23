# About this build

This documentation was built on **2026-12-23 16:38 UTC** from commit 12da7fc on branch main, for **paces 0.0.63** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 12da7fc0db3c4751c644ef883f4ae46479545305 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/reeleehq/paces        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | reeleehq/paces                                                                |
| Run          | 51380130005                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | ae9a2bebcbd02e90180d905e90ebd0e8ac5ffe63 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.29  |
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

Latest release: 0.0.63, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/reeleehq/paces && cd paces
git checkout 12da7fc0db3c4751c644ef883f4ae46479545305
pip install "epythet==0.2.29"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
