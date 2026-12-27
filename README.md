# Sentiment evaluation audit and reproducibility artifact

**Beyond Raw Deduplication: A Provenance and Evaluation Audit of a Project-Derived Hinglish Sentiment Corpus**  
Jalal Ur Rahman — Independent Researcher, Pakistan

[Read the public preprint](https://doi.org/10.5281/zenodo.25676672) · [Archived software and results](https://doi.org/10.5281/zenodo.25677959) · [PDF](publication/paper.pdf) · [Reproduction instructions](publication/README.md)

This repository extends a university assignment project with a corpus provenance audit, preprocessing-aware grouped evaluation, and statistical analysis. The historical repository name refers to Urdu-English; the audited corpus is largely consistent with a **Hinglish (Hindi-English)** source. There is no validated Urdu-English test set. These are project-derived splits, not official SentiMix benchmark results.

The manuscript is a **preprint**, not an accepted peer-reviewed journal article. The current paper's sole author is Jalal Ur Rahman. Historical assignment filenames retain the original group labels and are not the paper's author list.

## Verified grouped results

Mean macro-F1 ± sample SD across seeds 17, 42, 123, 2025 and 2026:

| Pipeline | Macro-F1 |
|---|---:|
| Word TF-IDF + LR | 0.6157 ± 0.0071 |
| Word + character TF-IDF + LR | 0.6234 ± 0.0069 |
| BiLSTM | 0.5974 ± 0.0074 |
| mBERT | 0.6141 ± 0.0165 |

Word + character LR has the highest observed mean, but its advantage over mBERT is not established by the exploratory corrected comparison (Holm p=0.6014). Only its comparison with BiLSTM meets the adjusted threshold under that approximate procedure (p=0.0069). Five overlapping splits are not independent corpora.

Training budgets, class weights, preprocessing and token units differ. BiLSTM selects the final allowed epoch in two runs and mBERT in one, so training-budget sensitivity remains unresolved. These results do not establish universal architecture superiority or fully tuned/equal-compute performance.

A fixed-test diagnostic removes overlapping training inputs and changes word LR macro-F1 from 0.7039 to 0.6995. The much larger legacy/grouped protocol gap cannot be attributed solely to leakage.

## Reproduce the statistical analysis

Python 3.10 was used for local analysis. From this repository root:

```bash
python -m pip install -r publication/requirements-analysis.txt
python publication/statistical_analysis.py
python publication/build_tables.py
```

Saved predictions and opaque group IDs allow statistical reproduction without raw posts. Full retraining and corpus-dependent verification require original inputs that are not supplied in the current research artifact. See [the detailed README](publication/README.md) for input paths and limits.

## Repository layout

- `publication/`: current manuscript, analysis code, verified predictions, statistics, figures and rights notice.
- `Assignment 1/`, `Assignment 2/`, `Assignment 3/`, `assignment1_text.txt`: historical coursework. Claims, language labels and results there may be superseded; use the manuscript and verified export for current findings.

## Data and history

The current branch no longer tracks the two original dataset CSVs. They were committed in older versions and may remain accessible in Git history. Legacy reports and figures may contain examples; they are historical coursework, not a newly licensed dataset release. No upstream dataset redistribution permission is asserted. The `publication/` research artifact excludes raw posts, source-mirror text and pretrained weights.

## Rights and research assistance

[Rights and reuse](publication/RIGHTS_AND_REUSE.md): original research code under MIT; original manuscript, figures and analytical outputs under CC BY 4.0. This scope does not relicense legacy third-party materials, underlying tweets, dependencies or model weights. AI assistance in code, analysis and drafting is disclosed in the paper.

## Cite

Jalal Ur Rahman. Beyond Raw Deduplication: A Provenance and Evaluation Audit of a Project-Derived Hinglish Sentiment Corpus. Preprint, 2026. https://doi.org/10.5281/zenodo.25676672

Contact: jalalurrahman620@gmail.com

The versioned software artifact is archived at https://doi.org/10.5281/zenodo.25677959 and linked to the preprint as a supplement.
