"""Post-hoc exploratory statistics for verified Colab predictions.

Five overlapping holdouts are NOT independent datasets. Corrected resampled
t inference is an approximation for group splits and macro-F1. Bootstrap CIs
are conditional on each fixed fitted model and split, not training uncertainty.
"""
import hashlib
import itertools
import json
import platform
from pathlib import Path
import numpy as np
import pandas as pd
import scipy
from scipy.stats import t
from sklearn.metrics import classification_report, f1_score
from threadpoolctl import threadpool_limits
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from audit_and_baseline import normalize
from audit_source_mirror import exact

PUB = Path(__file__).resolve().parent
MODELS = ['lr_word','lr_word_char','bilstm','mbert']
NAMES = {'lr_word':'Word LR','lr_word_char':'Word + character LR','bilstm':'BiLSTM','mbert':'mBERT'}
LABELS = ['negative','neutral','positive']
B = 5000

def holm(p):
    p=np.asarray(p); order=np.argsort(p)
    out=np.empty(len(p)); out[order]=np.minimum(1,np.maximum.accumulate((len(p)-np.arange(len(p)))*p[order]))
    return out

def macro_from_cm(cm):
    cm=np.asarray(cm).reshape(*np.asarray(cm).shape[:-1],3,3)
    tp=np.diagonal(cm,axis1=-2,axis2=-1)
    den=cm.sum(axis=-1)+cm.sum(axis=-2)
    return np.divide(2*tp,den,out=np.zeros_like(tp,dtype=float),where=den!=0).mean(axis=-1)

def main():
    out=PUB/'analysis'; out.mkdir(exist_ok=True)
    fig=PUB/'figures'; fig.mkdir(exist_ok=True)
    source=PUB/'colab_results/VERIFIED_RESULTS.json'
    data=json.loads(source.read_text(encoding='utf-8'))
    assert data['status']=='PASS'
    seeds=data['seeds']; by={(r['seed'],r['model']):r for r in data['runs']}
    corpus=PUB.parent/'Assignment 3/code_switched_sentiment_dataset_merged.csv'
    group_file=out/'clean_group_ids.csv'
    if corpus.exists():
        raw=pd.read_csv(corpus)
        raw['exact']=raw.text.map(exact)
        raw=raw.drop_duplicates('exact').reset_index(drop=True)
        raw['clean']=pd.factorize(raw.text.map(normalize),sort=True)[0]
        raw[['clean']].rename(columns={'clean':'group_id'}).to_csv(group_file,index_label='row_index')
    else:
        # Opaque integer group IDs allow conditional bootstrap reproduction
        # without distributing posts. Corpus verification still needs input.
        raw=pd.read_csv(group_file,index_col='row_index').rename(columns={'group_id':'clean'})
    comparisons=[]
    ratio=float(np.mean([by[s,MODELS[0]]['test_n']/by[s,MODELS[0]]['train_n'] for s in seeds]))
    for a,b in itertools.combinations(MODELS,2):
        d=np.array([by[s,a]['macro_f1']-by[s,b]['macro_f1'] for s in seeds])
        se=float(np.sqrt((1/len(seeds)+ratio)*d.var(ddof=1)))
        statistic=float(d.mean()/se)
        comparisons.append({'a':a,'b':b,'difference_a_minus_b':float(d.mean()),
            'seed_differences':d.tolist(),'a_wins':int((d>0).sum()),'b_wins':int((d<0).sum()),
            'corrected_se':se,'t':statistic,'df':len(seeds)-1,
            'p_two_sided':float(2*t.sf(abs(statistic),len(seeds)-1)),
            'ci95_marginal':(d.mean()+np.array([-1,1])*t.ppf(.975,len(seeds)-1)*se).tolist()})
    for row,p in zip(comparisons,holm([r['p_two_sided'] for r in comparisons])):
        row['p_holm']=float(p); row['reject_holm_005']=bool(p<.05)
    conditional=[]; per_class=[]; scores=[]; coverage={}
    for seed in seeds:
        first=by[seed,MODELS[0]]; indices=first['test_row_indices']
        groups=raw.loc[indices,'clean']; _,group_idx=np.unique(groups,return_inverse=True)
        g=int(group_idx.max()+1)
        matrices=np.zeros((g,len(MODELS),9),dtype=float)
        gold=np.array([LABELS.index(y) for y in first['gold_labels']])
        for mi,m in enumerate(MODELS):
            row=by[seed,m]; assert row['test_row_indices']==indices
            pred=np.array([LABELS.index(y) for y in row['predicted_labels']])
            np.add.at(matrices[:,mi,:],(group_idx,3*gold+pred),1)
            assert abs(float(macro_from_cm(matrices[:,mi,:].sum(axis=0)))-row['macro_f1'])<1e-12
            cls=classification_report(row['gold_labels'],row['predicted_labels'],labels=LABELS,output_dict=True,zero_division=0)
            for label in LABELS:
                per_class.append({'seed':seed,'model':m,'class':label,**cls[label]})
            scores.append({k:row[k] for k in ['seed','model','accuracy','macro_precision','macro_recall','macro_f1','duration_seconds','train_n','valid_n','test_n']})
        rng=np.random.default_rng(26012026+seed)
        samples=[]
        with threadpool_limits(limits=1):
            for start in range(0,B,100):
                weights=rng.multinomial(g,np.full(g,1/g),size=min(100,B-start)).astype(float)
                cm=(weights @ matrices.reshape(g,-1)).reshape(-1,len(MODELS),9)
                samples.append(macro_from_cm(cm))
        boot=np.concatenate(samples)
        coverage[str(seed)]={'test_rows':len(indices),'test_groups':g}
        for ai,bi in itertools.combinations(range(len(MODELS)),2):
            delta=boot[:,ai]-boot[:,bi]
            conditional.append({'seed':seed,'a':MODELS[ai],'b':MODELS[bi],
                'difference':by[seed,MODELS[ai]]['macro_f1']-by[seed,MODELS[bi]]['macro_f1'],
                'conditional_group_bootstrap_ci95':np.quantile(delta,[.025,.975]).tolist()})
    pd.DataFrame(scores).to_csv(out/'per_seed_metrics.csv',index=False)
    pd.DataFrame(per_class).to_csv(out/'per_class_metrics.csv',index=False)
    pd.DataFrame(comparisons).to_csv(out/'paired_comparisons.csv',index=False)
    pd.DataFrame(conditional).to_csv(out/'conditional_bootstrap.csv',index=False)
    report={'analysis_status':'exploratory_post_hoc','verified_input_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
       'analysis_script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
       'clean_group_ids_sha256':hashlib.sha256(group_file.read_bytes()).hexdigest(),
       'python':platform.python_version(),'numpy':np.__version__,'scipy':scipy.__version__,
       'seeds':seeds,'models':MODELS,'mean_test_train_ratio':ratio,
       'corrected_test':'SE=sqrt((1/5 + mean(n_test/n_train))*sample_variance(paired_differences)); two-sided t with df=4; Holm over all six comparisons',
       'caveats':['Approximate correction, not an exact test for stratified group splits or nonlinear macro-F1','Five seeds, overlapping training and test sets; do not interpret as five independent corpora','Bootstrap intervals condition on one trained model pair and one split, not training randomness','Marginal intervals are not multiplicity-adjusted; p-values are Holm-adjusted','Analysis selected after seeing results; no preregistered confirmatory claim'],
       'comparisons':comparisons,'conditional_group_bootstrap_replicates':B,'bootstrap_seed_rule':'26012026 + split seed',
       'conditional_comparisons':conditional,'coverage':coverage,'model_summary':data['summary'],
       'class_f1_mean':pd.DataFrame(per_class).groupby(['model','class'])['f1-score'].mean().unstack().to_dict(orient='index')}
    (out/'statistics.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    plt.rcParams.update({'font.size':10,'pdf.fonttype':42,'ps.fonttype':42})
    colors=['#2166ac','#1b7837','#b35806','#762a83']
    f,ax=plt.subplots(figsize=(6.6,3.5))
    for i,m in enumerate(MODELS):
        v=np.array([by[s,m]['macro_f1'] for s in seeds])
        ax.scatter(i+np.linspace(-.12,.12,5),v,color=colors[i],s=28,zorder=3)
        ax.errorbar(i,v.mean(),yerr=v.std(ddof=1),fmt='D',color='black',capsize=5,markersize=5)
    ax.set_xticks(range(4),[NAMES[m] for m in MODELS]); ax.set_ylabel('Test macro-F1')
    ax.set_ylim(.56,.66); ax.grid(axis='y',alpha=.2)
    f.tight_layout(); f.savefig(fig/'seed_scores.pdf'); f.savefig(fig/'seed_scores.png',dpi=220); plt.close(f)
    f,axes=plt.subplots(1,4,figsize=(11,3))
    for ax,m in zip(axes,MODELS):
        cms=np.array([by[s,m]['confusion_matrix'] for s in seeds],dtype=float)
        norm=(cms/cms.sum(axis=2,keepdims=True)).mean(axis=0)
        ax.imshow(norm,vmin=0,vmax=1,cmap='Blues')
        for i,j in itertools.product(range(3),repeat=2):
            ax.text(j,i,f'{norm[i,j]:.2f}',ha='center',va='center',color='white' if norm[i,j]>.55 else 'black',fontsize=9)
        ax.set_xticks(range(3),['Neg','Neu','Pos']); ax.set_yticks(range(3),['Neg','Neu','Pos']); ax.set_title(NAMES[m]); ax.set_xlabel('Predicted')
    axes[0].set_ylabel('Gold'); f.tight_layout(); f.savefig(fig/'confusion_matrices.pdf'); f.savefig(fig/'confusion_matrices.png',dpi=220); plt.close(f)
    print(json.dumps({'comparisons':comparisons,'class_f1_mean':report['class_f1_mean']},indent=2))

if __name__=='__main__':
    main()
