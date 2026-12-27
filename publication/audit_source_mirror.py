"""Compare pinned third-party SentiMix mirror with project CSVs; no training."""
from pathlib import Path
import hashlib
import json
import unicodedata
import pandas as pd
from audit_and_baseline import normalize, split_once

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'publication'
SOURCE = OUT / 'source_mirror'
REV = '205f0391fc1f10320ec3c10708eaa27e88db04c7'

def exact(text):
    return unicodedata.normalize('NFC', str(text)).strip()

def parse(path, split):
    records, current, tokens = [], None, []
    for line in path.read_text(encoding='utf-8-sig').splitlines() + ['meta\tEND']:
        fields = line.split('\t')
        if fields[0] == 'meta':
            if current is not None:
                records.append({'source_id': current[1], 'text': ' '.join(tokens),
                                'sentiment': current[2] if len(current) > 2 else None,
                                'source_split': split})
            current, tokens = fields, []
        elif line.strip():
            tokens.append(fields[0])
    return pd.DataFrame(records)

def main():
    parts = [parse(SOURCE / f, s) for f,s in [
        ('train_14k_split_conll.txt','train'), ('dev_3k_split_conll.txt','dev'),
        ('Hindi_test_unalbelled_conll_updated.txt','test')]]
    labels = pd.read_csv(SOURCE/'test_labels_hinglish.txt', dtype=str)
    mapping = dict(zip(labels['Uid'], labels['Sentiment']))
    parts[2]['sentiment'] = parts[2]['source_id'].map(mapping)
    mirror = pd.concat(parts, ignore_index=True)
    mirror['exact'] = mirror.text.map(exact)
    mirror.to_csv(SOURCE/'parsed_mirror.csv',index=False)
    lookup = mirror.groupby('exact')['sentiment'].agg(set).to_dict()
    report = {'mirror_url': 'https://huggingface.co/datasets/RTT1/SentiMix',
              'revision': REV, 'source_status': 'third-party mirror; organizer authenticity and dataset license unverified',
              'mirror_rows': len(mirror), 'split_counts': mirror.source_split.value_counts().to_dict(),
              'missing_test_labels': int(parts[2].sentiment.isna().sum()),
              'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in SOURCE.iterdir() if p.is_file()},
              'project_files': {}}
    for filename in ['code_switched_sentiment_dataset.csv','code_switched_sentiment_dataset_merged.csv']:
        frame = pd.read_csv(ROOT/'Assignment 3'/filename)
        frame['exact'] = frame.text.map(exact)
        matched = frame.exact.isin(lookup)
        record = {'rows':len(frame),'exact_match_rows':int(matched.sum()),
                  'exact_match_unique':int(frame.loc[matched,'exact'].nunique()),
                  'label_mismatch_matched_rows':sum(label not in lookup[text] for text,label in zip(frame.loc[matched,'exact'],frame.loc[matched,'sentiment'])),
                  'matched_rows_by_source_split':{s:int(frame.exact.isin(set(p.text.map(exact))).sum()) for s,p in zip(['train','dev','test'],parts)}}
        if 'merged' in filename:
            unique = frame.drop_duplicates('exact').reset_index(drop=True)
            unique['clean'] = unique.text.map(normalize)
            record['unique_clean_strings'] = int(unique.clean.nunique())
            record['clean_label_conflict_groups'] = int(unique.groupby('clean').sentiment.nunique().gt(1).sum())
            record['residual_clean_overlap'] = []
            for seed in [17,42,123,2025,2026]:
                train,valid,test = split_once(unique,seed)
                record['residual_clean_overlap'].append({'seed':seed,'test_n':len(test),
                    'test_clean_seen_in_train':int(test.clean.isin(set(train.clean)).sum()),
                    'validation_clean_seen_in_train':int(valid.clean.isin(set(train.clean)).sum())})
        report['project_files'][filename] = record
    (OUT/'source_mirror_audit.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__ == '__main__':
    main()
