# About this build

This documentation was built on **2026-12-26 13:19 UTC** from commit 5369146 on branch main, for **paces 0.0.67** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 53691461518c59f7986acbd922cc2686f49fa05b |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/reeleehq/paces        |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | reeleehq/paces                                                                |
| Run          | 51953111267                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 4ff263a8bca6805f0b7e26f0feafc5bf3fded496 (in the history of the built commit) |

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

Latest release: 0.0.67, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/reeleehq/paces && cd paces
git checkout 53691461518c59f7986acbd922cc2686f49fa05b
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
