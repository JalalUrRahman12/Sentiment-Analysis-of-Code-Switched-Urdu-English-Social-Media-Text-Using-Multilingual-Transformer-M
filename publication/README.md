# Reproducibility artifact

Companion to **Beyond Raw Deduplication: A Provenance and Evaluation Audit of a Project-Derived Hinglish Sentiment Corpus**, by Jalal Ur Rahman.

This artifact contains analysis code and saved evaluation outputs for a project-derived sentiment corpus. It contains no raw posts, pretrained weights, or original dataset mirror. The results are not official SentiMix benchmark scores.

## Recompute analysis without the corpus

Retain the `publication/` directory layout, install `requirements-analysis.txt`, then from its parent directory run:

```text
python -m pip install -r publication/requirements-analysis.txt
python publication/statistical_analysis.py
python publication/build_tables.py
```

`statistical_analysis.py` uses opaque integer group IDs when the original CSV is absent. This reproduces six corrected paired comparisons and 30 conditional bootstrap intervals from the saved predictions. It does not independently validate source provenance or retrain models. `build_tables.py` regenerates metric tables; the epoch table is derived separately from archived training records by `audit_training_budget.py`.

## Inputs and outputs

- `colab_results/VERIFIED_RESULTS.json`: labels, predictions, indices, metrics and environment for 20 runs.
- `analysis/clean_group_ids.csv`: opaque group IDs for deduplicated row indices.
- `analysis/statistics.json`, CSVs and figures: exploratory paired comparisons, conditional group bootstraps and per-class analysis.
- `analysis/fixed_test/`: 22 fixed-test conditions, predictions and training indices.
- `analysis/epoch_audit.json`, `epoch_audit.csv`, `bilstm_validation_history.csv`: archived checkpoint selections and available validation logs. No longer-training result is implied.
- `source_mirror_audit.json`: source matching counts and hashes, without mirror text.
- `retrain_comparison.py`: preserved original GPU training code.

Full verification and retraining require the original corpus at `Assignment 3/code_switched_sentiment_dataset_merged.csv`, outside this package. The archive verifier additionally requires the original five Colab ZIPs and group split manifest. `audit_training_budget.py` requires the final cumulative Colab ZIP. These are not supplied by this public artifact. `fixed_test_sensitivity.py` requires the corpus; it trains the diagnostic word LR and its controls. The mirror audit additionally needs the pinned upstream files described in the paper.

## Interpretation

Five overlapping holdouts are not independent corpora. Corrected t inference is approximate and post hoc, with Holm adjustment over six comparisons; reported intervals are marginal. Bootstrap intervals condition on fixed trained models. LR and neural pipelines differ in class weighting, preprocessing, context units and optimization budget. Final-epoch checkpoint selections leave budget sensitivity unresolved. No universal LR superiority, equal-compute benchmark, convergence claim or causal attribution of the between-protocol score gap is supported.

## Environment and integrity

The local analysis environment is pinned in `requirements-analysis.txt`. GPU environment and immutable training-script hash are in `VERIFIED_RESULTS.json`. Source identity:

```text
164472624e3bbafb5a60dfda67332eb4b3469f147807b5f3af7c028c7fb63985
```

This hash identifies the private project CSV; it does not authenticate its acquisition history. Neural checkpoints and full mBERT validation trajectories were not exported. The pretrained model revision was not pinned, and bitwise deterministic GPU training is not guaranteed.

`PUBLIC_MANIFEST.json` records each packaged file's checksum. Re-running analyses can regenerate files and change checksums; retain the supplied manifest when checking the original archive.

## Rights and citation

See `RIGHTS_AND_REUSE.md` for the scope of the prepared release licenses. No rights to upstream posts, pretrained weights, or dependencies are granted. Cite the manuscript by its actual repository identifier or journal reference once assigned; no identifier is invented in this package. The existence of this artifact does not imply external peer review or journal acceptance.
