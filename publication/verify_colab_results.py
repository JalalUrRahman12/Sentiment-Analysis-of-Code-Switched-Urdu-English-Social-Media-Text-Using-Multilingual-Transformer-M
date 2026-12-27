"""Verify returned Colab archives without extracting or executing their contents."""
import hashlib
import io
import json
import statistics
import zipfile
from pathlib import Path
import pandas as pd
from sklearn.metrics import accuracy_score, precision_recall_fscore_support, confusion_matrix
from audit_and_baseline import normalize
from audit_source_mirror import exact

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT/'publication'
SEEDS = [17,42,123,2025,2026]
MODELS = ['lr_word','lr_word_char','bilstm','mbert']
LABELS = ['negative','neutral','positive']

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    source = ROOT/'Assignment 3/code_switched_sentiment_dataset_merged.csv'
    frame = pd.read_csv(source)
    frame['exact'] = frame.text.map(exact)
    frame = frame.drop_duplicates('exact').reset_index(drop=True)
    frame['clean'] = frame.text.map(normalize)
    reference = pd.read_csv(PUB/'grouped_runs/split_manifest.csv')
    seen, runs, archives, environments = {}, [], [], []
    for seed in SEEDS:
        path = PUB/'colab_results'/f'results_seed_{seed}.zip'
        with zipfile.ZipFile(path) as z:
            assert z.testzip() is None, f'Corrupt archive: {path}'
            assert len(z.namelist()) == len(set(z.namelist())), 'Duplicate ZIP paths'
            for name in z.namelist():
                if name.endswith('pip_freeze.txt'): continue
                digest = hashlib.sha256(z.read(name)).hexdigest()
                assert name not in seen or seen[name] == digest, f'Conflicting cumulative copy: {name}'
                seen[name] = digest
            names = [n for n in z.namelist() if '/results_' in n and n.endswith(f'_seeds_{seed}.json')]
            assert len(names)==1, f'Missing/ambiguous summary: {seed}'
            data = json.loads(z.read(names[0]))
            assert data['source_sha256']==sha(source), 'Different source CSV'
            assert data['script_sha256']==sha(PUB/'retrain_comparison.py'), 'Different training script'
            assert data['seeds']==[seed] and data['models']==MODELS
            assert data['group_clean'] and data['device']=='cuda'
            assert data['max_length']==60 and data['epochs_bilstm']==5 and data['epochs_mbert']==3
            assert data['batch_size_mbert']==16 and data['n_unique_exact_texts']==len(frame)
            manifests=[n for n in z.namelist() if '/split_manifest_' in n and n.endswith(f'_seeds_{seed}.csv')]
            assert len(manifests)==1
            manifest=pd.read_csv(io.BytesIO(z.read(manifests[0])))
            assert len(manifest)==len(frame) and manifest.row_index.is_unique
            assert set(manifest.row_index)==set(frame.index) and set(manifest.seed)=={seed}
            groups={}
            for split in ['train','validation','test']:
                ids=manifest.loc[manifest.split==split,'row_index'].tolist()
                expected=reference[(reference.seed==seed)&(reference.split==split)]
                assert set(ids)==set(expected.row_index), f'Local split differs: {seed} {split}'
                groups[split]=set(frame.loc[ids,'clean'])
            assert not (groups['train']&groups['test'] or groups['train']&groups['validation'] or groups['test']&groups['validation'])
            test_ids=manifest.loc[manifest.split=='test','row_index'].tolist()
            assert len(data['results'])==4 and {r['model'] for r in data['results']}==set(MODELS)
            for row in data['results']:
                assert row['seed']==seed and row['test_row_indices']==test_ids
                assert row['gold_labels']==frame.loc[test_ids,'sentiment'].tolist()
                pred=row['predicted_labels']; gold=row['gold_labels']
                assert len(pred)==len(gold)==row['test_n'] and set(pred)<=set(LABELS)
                for split,key in [('train','train_n'),('validation','valid_n'),('test','test_n')]:
                    assert row[key]==int((manifest.split==split).sum())
                p,r,f,_=precision_recall_fscore_support(gold,pred,labels=LABELS,average='macro',zero_division=0)
                for key,value in [('accuracy',accuracy_score(gold,pred)),('macro_precision',p),('macro_recall',r),('macro_f1',f)]:
                    assert abs(row[key]-value)<1e-12, f'Metric mismatch: {seed} {key}'
                assert row['confusion_matrix']==confusion_matrix(gold,pred,labels=LABELS).tolist()
                completed=[n for n in z.namelist() if n.endswith(f"/completed_{row['model']}_seed_{seed}.json")]
                assert len(completed)==1 and json.loads(z.read(completed[0]))==row
                if row['model'] in ['bilstm','mbert']:
                    assert 1<=row['selected_epoch']<=data['epochs_'+row['model']]
                runs.append(row)
            log=z.read(next(n for n in z.namelist() if n.endswith(f'/run_{seed}.log'))).decode()
            assert 'Traceback (most recent call last)' not in log and 'Saved results to ' in log
            archives.append({'file':path.name,'sha256':sha(path),'members':len(z.namelist())})
            environments.append({k:data[k] for k in ['gpu_name','python_version','torch_version','transformers_version','scikit_learn_version','script_sha256','source_sha256']})
    assert all(e==environments[0] for e in environments)
    summary={m:{key:{'mean':statistics.mean(r[key] for r in runs if r['model']==m),
                     'sample_sd':statistics.stdev(r[key] for r in runs if r['model']==m)}
                for key in ['accuracy','macro_precision','macro_recall','macro_f1']} for m in MODELS}
    report={'status':'PASS','seeds':SEEDS,'models':MODELS,'verified_runs':len(runs),
            'checks':['ZIP CRC and cumulative copies','source and script hashes','common hyperparameters and environment','complete disjoint partitions matching local manifests','zero cleaned-text overlap','all gold labels and test row order','20 prediction-based metric and confusion-matrix recalculations','completed-record agreement and log completion'],
            'limitations':['No training checkpoints in result ZIPs','mBERT epoch-by-epoch validation scores are not logged; checkpoint selection supported by source code, not independently reconstructed','No official benchmark or near-duplicate guarantee','No statistical significance claim from mean ordering'],
            'environment':environments[0],'archives':archives,'summary':summary,'runs':runs}
    (PUB/'colab_results'/'VERIFIED_RESULTS.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    table=['# Colab verification — 26 December 2026','','Status: PASS. All 20 expected runs verified.','','| Model | Accuracy (mean ± sample SD) | Macro-F1 (mean ± sample SD) |','|---|---:|---:|']
    for m in MODELS:
        a=summary[m]['accuracy']; f=summary[m]['macro_f1']
        table.append(f"| {m} | {a['mean']:.4f} ± {a['sample_sd']:.4f} | {f['mean']:.4f} ± {f['sample_sd']:.4f} |")
    table+=['','Verified checks:']+['- '+s for s in report['checks']]+['','Limits:']+['- '+s for s in report['limitations']]
    (PUB/'colab_results'/'VERIFICATION_REPORT.md').write_text('\n'.join(table)+'\n',encoding='utf-8')
    print('\n'.join(table))

if __name__=='__main__':
    main()
