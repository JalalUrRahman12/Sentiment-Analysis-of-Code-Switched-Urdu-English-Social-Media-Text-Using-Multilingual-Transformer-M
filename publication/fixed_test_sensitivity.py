"""One-split, fixed-test contamination sensitivity with class/size-matched controls.

Prespecified in this script before execution: split 42; word LR; 20 control
removals, RNG seeds 0..19. All test rows are unchanged. This is a local diagnostic,
not an estimate of universal leakage inflation. No model tuning uses these scores.
"""
import json
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score
from threadpoolctl import threadpool_limits
from audit_and_baseline import normalize, make_model, split_once
from audit_source_mirror import exact

PUB=Path(__file__).resolve().parent

def main():
    out=PUB/'analysis'/'fixed_test'; out.mkdir(parents=True,exist_ok=True)
    source=PUB.parent/'Assignment 3/code_switched_sentiment_dataset_merged.csv'
    data=pd.read_csv(source); data['text']=data.text.map(exact); data['clean']=data.text.map(normalize)
    train,_,test=split_once(data,42)
    flagged=train.clean.isin(set(test.clean))
    removed_counts=train[flagged].sentiment.value_counts().to_dict()
    clean=train[~flagged]
    records=[]
    def fit(name,frame,seed=None):
        model=make_model('word')
        with threadpool_limits(limits=1):
            model.fit(frame.clean,frame.sentiment)
            pred=model.predict(test.clean)
        row={'condition':name,'control_seed':seed,'train_n':len(frame),
             'test_n':len(test),'macro_f1':f1_score(test.sentiment,pred,average='macro'),
             'accuracy':accuracy_score(test.sentiment,pred),
             'test_inputs_seen_in_train':int(test.clean.isin(set(frame.clean)).sum())}
        records.append(row)
        pd.DataFrame({'row_index':test.index,'gold':test.sentiment,'prediction':pred}).to_csv(out/f'{name}_{seed}_predictions.csv',index=False)
        pd.DataFrame({'row_index':frame.index}).to_csv(out/f'{name}_{seed}_train_indices.csv',index=False)
        print(row,flush=True)
    fit('original',train)
    fit('remove_overlapping_inputs',clean)
    for seed in range(20):
        rng=np.random.default_rng(seed); drop=[]
        for label,n in sorted(removed_counts.items()):
            candidates=train.index[(~flagged)&(train.sentiment==label)].to_numpy()
            assert len(candidates)>=n
            drop.extend(rng.choice(candidates,size=n,replace=False).tolist())
        control=train.drop(index=drop)
        assert control.sentiment.value_counts().to_dict()==clean.sentiment.value_counts().to_dict()
        assert set(train[flagged].index)<=set(control.index)
        fit('matched_nonoverlap_deletion',control,seed)
    baseline=records[0]['macro_f1']; corrected=records[1]['macro_f1']
    values=[r['macro_f1'] for r in records[2:]]
    report={'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'split_seed':42,'control_seeds':list(range(20)),'removed_train_rows':int(flagged.sum()),
            'removed_train_rows_per_class':removed_counts,
            'fixed_test_rows':test.index.tolist(),'records':records,
            'original_minus_overlap_removed':baseline-corrected,
            'matched_controls_mean':float(np.mean(values)),'matched_controls_sd':float(np.std(values,ddof=1)),
            'matched_controls_range':[min(values),max(values)],
            'caveat':'One split, fixed original row-weighted test set, one model; controls match training count and class distribution but remove different lexical content. Not a universal causal estimate; repeated controls are not independent test samples.'}
    (out/'results.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    pd.DataFrame(records).to_csv(out/'conditions.csv',index=False)

if __name__=='__main__': main()
