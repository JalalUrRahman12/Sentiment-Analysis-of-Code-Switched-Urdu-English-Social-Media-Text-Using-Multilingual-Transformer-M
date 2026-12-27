"""Audit archived checkpoint selections; no training or metric alteration."""
import json,zipfile,hashlib,re
from pathlib import Path
import pandas as pd
P=Path(__file__).resolve().parent
zpath=P/'colab_results/results_seed_2026.zip'
verified=json.loads((P/'colab_results/VERIFIED_RESULTS.json').read_text())
by={(r['seed'],r['model']):r for r in verified['runs']}
rows=[];trajectories=[]
with zipfile.ZipFile(zpath) as z:
 for name in z.namelist():
  if '/completed_' not in name or not name.endswith('.json'): continue
  r=json.loads(z.read(name)); model=r['model']
  if model not in ['bilstm','mbert']:continue
  seed=r['seed']; v=by[seed,model]
  for k in ['macro_f1','test_row_indices','gold_labels','predicted_labels']:assert r[k]==v[k]
  cap={'bilstm':5,'mbert':3}[model]
  assert 1<=r['selected_epoch']<=cap
  log=z.read(f'publication/grouped_model_runs/run_{seed}.log').decode(errors='replace')
  vals=[(int(e),float(f)) for e,f in re.findall(r'BiLSTM epoch=(\d+) validation_macro_f1=([0-9.]+)',log)]
  if model=='bilstm':
   assert vals and r['selected_epoch'] in [e for e,f in vals if f==max(x[1] for x in vals)]
   trajectories.extend({'seed':seed,'epoch':e,'validation_macro_f1_rounded':f} for e,f in vals)
  rows.append({'seed':seed,'model':model,'epoch_cap':cap,'selected_epoch':r['selected_epoch'],'selected_at_cap':r['selected_epoch']==cap,'logged_epoch_count':len(vals) if model=='bilstm' else None,'source_member':name})
rows.sort(key=lambda x:(x['seed'],x['model']))
out=P/'analysis';pd.DataFrame(rows).to_csv(out/'epoch_audit.csv',index=False);pd.DataFrame(trajectories).to_csv(out/'bilstm_validation_history.csv',index=False)
report={'status':'PASS','source_archive_sha256':hashlib.sha256(zpath.read_bytes()).hexdigest(),'audit_script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'records':rows,'selected_at_cap':{m:sum(r['selected_at_cap'] for r in rows if r['model']==m) for m in ['bilstm','mbert']},'interpretation':'Selected-at-cap flags unresolved budget sensitivity, not proven undertraining. Earlier selection does not establish that longer training cannot help. No extended-training experiment was performed. mBERT trajectories are absent; selected epochs are archived metadata.'}
(out/'epoch_audit.json').write_text(json.dumps(report,indent=2))
lines=[r'\begin{tabular}{rrr}\toprule Seed & BiLSTM (cap 5) & mBERT (cap 3) \\\midrule']
for seed in verified['seeds']:
 d={r['model']:r for r in rows if r['seed']==seed};lines.append(f"{seed} & {d['bilstm']['selected_epoch']} & {d['mbert']['selected_epoch']}"+r' \\')
lines.append(r'\bottomrule\end{tabular}')
(out/'epoch_table.tex').write_text('\n'.join(lines)+'\n')
print(json.dumps({'status':'PASS','selected_at_cap':report['selected_at_cap'],'records':[{k:r[k] for k in ['seed','model','selected_epoch','logged_epoch_count']} for r in rows]},indent=2))
