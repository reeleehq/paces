# About this build

This documentation was built on **2026-12-21 14:43 UTC** from commit 7b785c2 on branch main, for **paces 0.0.62** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 7b785c2ce1a6004c46c0b4a9142d8b0a95620f55 |
| Branch              | main                                     |
| Tags at this commit | 0.0.62                                   |
| Working tree        | clean                                    |
| Remote              | https://github.com/reeleehq/paces        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | reeleehq/paces                                                                |
| Run          | 50824579714                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 9b0630814b868fd3baa4c6e0d099a73cf5145a4b (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.26  |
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

Latest release: 0.0.62, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/reeleehq/paces && cd paces
git checkout 7b785c2ce1a6004c46c0b4a9142d8b0a95620f55
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
