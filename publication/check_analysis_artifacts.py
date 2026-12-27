"""Check fixed-test artifact invariants and generated manuscript numbers."""
import hashlib,json,re
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import f1_score,accuracy_score
from audit_and_baseline import normalize,split_once
from audit_source_mirror import exact
P=Path(__file__).resolve().parent
source=P.parent/'Assignment 3/code_switched_sentiment_dataset_merged.csv'
d=pd.read_csv(source); d['text']=d.text.map(exact); d['clean']=d.text.map(normalize)
f=P/'analysis/fixed_test'; r=json.loads((f/'results.json').read_text())
assert hashlib.sha256(source.read_bytes()).hexdigest()==r['source_sha256']
assert hashlib.sha256((P/'fixed_test_sensitivity.py').read_bytes()).hexdigest()==r['script_sha256']
train,_,test=split_once(d,42)
assert test.index.tolist()==r['fixed_test_rows']
overlap=set(train.index[train.clean.isin(set(test.clean))]); kept=set(train.index)-overlap
assert len(overlap)==2170
for row in r['records']:
 seed=row['control_seed']; stem=f"{row['condition']}_{seed}"
 p=pd.read_csv(f/f'{stem}_predictions.csv'); indices=pd.read_csv(f/f'{stem}_train_indices.csv').row_index.tolist()
 assert p.row_index.tolist()==test.index.tolist()
 assert p.gold.tolist()==test.sentiment.tolist()
 assert len(indices)==len(set(indices))==row['train_n']
 assert set(indices)<=set(train.index)
 assert abs(f1_score(p.gold,p.prediction,average='macro')-row['macro_f1'])<1e-12
 assert abs(accuracy_score(p.gold,p.prediction)-row['accuracy'])<1e-12
 frame=d.loc[indices]
 assert int(test.clean.isin(set(frame.clean)).sum())==row['test_inputs_seen_in_train']
 if row['condition']=='remove_overlapping_inputs': assert set(indices)==kept
 if row['condition']=='matched_nonoverlap_deletion':
  assert overlap<=set(indices)
  assert frame.sentiment.value_counts().to_dict()==d.loc[sorted(kept)].sentiment.value_counts().to_dict()
s=json.loads((P/'analysis/statistics.json').read_text())
assert hashlib.sha256((P/'statistical_analysis.py').read_bytes()).hexdigest()==s['analysis_script_sha256']
assert hashlib.sha256((P/'analysis/clean_group_ids.csv').read_bytes()).hexdigest()==s['clean_group_ids_sha256']
assert len(s['comparisons'])==6 and len(s['conditional_comparisons'])==30
assert sum(c['reject_holm_005'] for c in s['comparisons'])==1
text=(P/'paper.tex').read_text(encoding='utf-8-sig'); bib=(P/'references.bib').read_text()
keys=set(re.findall(r'@\w+\{([^,]+)',bib)); cited={k for group in re.findall(r'\\cite\w*\{([^}]+)\}',text) for k in group.split(',')}
assert cited<=keys, cited-keys
report={'status':'PASS','fixed_test_fits_verified':len(r['records']),'paired_comparisons':6,'conditional_bootstrap_intervals':30,'bibliography_keys_resolved':len(cited),'checks':['all fixed test gold labels, indices and metrics','training set containment and unique indices','overlap removal and class-matched control invariants','input and analysis script hashes','all LaTeX citations resolve']}
(P/'analysis/FINAL_CHECKS.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
