from pathlib import Path
import json
p=Path('publication'); s=json.loads((p/'analysis/statistics.json').read_text()); v=json.loads((p/'colab_results/VERIFIED_RESULTS.json').read_text())
names={'lr_word':'Word LR','lr_word_char':'Word + character LR','bilstm':'BiLSTM','mbert':'mBERT'}
rows=[]
for m,d in s['model_summary'].items():
 rows.append(names[m]+' & '+' & '.join(f"{d[k]['mean']:.4f} $\\pm$ {d[k]['sample_sd']:.4f}" for k in ['macro_f1','accuracy'])+r' \\')
(p/'analysis/model_table.tex').write_text('\n'.join(rows))
rows=[]
for d in s['comparisons']:
 lo,hi=d['ci95_marginal']; rows.append(f"{names[d['a']]} -- {names[d['b']]} & {100*d['difference_a_minus_b']:+.2f} & [{100*lo:+.2f}, {100*hi:+.2f}] & {d['p_holm']:.4f}"+r' \\')
(p/'analysis/comparison_table.tex').write_text('\n'.join(rows))
rows=[]
for seed in s['seeds']:
 by={r['model']:r for r in v['runs'] if r['seed']==seed}; rows.append(str(seed)+' & '+' & '.join(f"{by[m]['macro_f1']:.4f}" for m in names)+r' \\')
(p/'analysis/seed_table.tex').write_text('\n'.join(rows))
rows=[]
for m,d in s['class_f1_mean'].items(): rows.append(names[m]+' & '+' & '.join(f'{d[k]:.4f}' for k in ['negative','neutral','positive'])+r' \\')
(p/'analysis/class_table.tex').write_text('\n'.join(rows))

# Keep the entire alignment in the included file so LaTeX file hooks cannot
# interrupt a booktabs noalign command at a row boundary.
headers={'model':('lcc',r'Model & Macro-F1 & Accuracy'), 'comparison':('lrrr',r'First -- second & Difference & Marginal 95\% CI & Holm $p$'), 'seed':('rrrrr',r'Seed & Word LR & Word + char LR & BiLSTM & mBERT'), 'class':('lrrr',r'Model & Negative & Neutral & Positive')}
for key,(cols,header) in headers.items():
 f=p/('analysis/'+key+'_table.tex')
 body=f.read_text()
 f.write_text(r'\begin{tabular}{'+cols+r'}\toprule'+'\n'+header+r' \\\midrule'+'\n'+body+'\n'+r'\bottomrule\end{tabular}'+'\n')
