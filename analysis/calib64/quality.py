# #64 품질 비교: 26.12.26 A 1Q vs 원스FC 1Q (같은 처리 결과에서 같은 방식으로 셈)
import json, glob, statistics as st, sys
def pct(a, q): a = sorted(a); return a[min(len(a)-1, int(q*len(a)))]
def field(pat, nframes):
    pp, b_obs, b_any, sus, n = [], 0, 0, 0, 0
    for p in sorted(glob.glob(pat)):
        for f in json.load(open(p))['frames']:
            n += 1; sus += f.get('sus', 0)
            pp.append(sum(o['k'] == 'p' for o in f['o']))
            ks = [o.get('conf') for o in f['o'] if o['k'] == 'b']
            b_obs += 'obs' in ks; b_any += bool(ks)
    return {'frames_total': nframes, 'frames_with_field': n, 'field_rate': round(n/nframes, 4), 'sus_rate': round(sus/max(n,1), 4),
            'persons_p10': pct(pp,.1), 'persons_median': st.median(pp), 'persons_p90': pct(pp,.9), 'persons_mean': round(st.mean(pp),2),
            'persons_hist_le9_10to13_14to17_ge18': [sum(x<=9 for x in pp), sum(10<=x<=13 for x in pp), sum(14<=x<=17 for x in pp), sum(x>=18 for x in pp)],
            'ball_obs_rate': round(b_obs/n, 4), 'ball_any_rate': round(b_any/n, 4)}
def raw_ball(d):
    n = h3 = h5 = 0
    for p in sorted(glob.glob(d + '/chunk_*/detections.json')):
        for fr in json.load(open(p))['frames']:
            c = [x['score'] for m in fr['modes'].values() for x in m['candidates'] if x['raw_class'] == 'sports_ball']
            n += 1; h3 += any(s >= .3 for s in c); h5 += any(s >= .5 for s in c)
    return {'sampled_frames': n, 'ball_ge0.3': round(h3/n, 4), 'ball_ge0.5': round(h5/n, 4)}
def raw_persons(d):
    pp = []
    for p in sorted(glob.glob(d + '/chunk_*/detections.json')):
        for fr in json.load(open(p))['frames']:
            pp.append(sum(x['score'] >= .5 for m in fr['modes'].values() for x in m['candidates'] if x['raw_class'] == 'person'))
    return {'frames': len(pp), 'p10': pct(pp,.1), 'median': st.median(pp), 'p90': pct(pp,.9)}
nA = 32780
out = {'A_261206_01_q1': {'field': field('app/auto/261206_01/v5/field-q1-*.json', nA), 'raw_ball': raw_ball('analysis/work/full/261206_01/q1/ball'), 'raw_persons': raw_persons('analysis/work/full/261206_01/q1/persons')},
       'wons_q1': {'field': field('app/auto-v5/field-q1-*.json', int(sys.argv[1])), 'raw_ball': raw_ball('analysis/work/full/q1/ball'), 'raw_persons': raw_persons('analysis/work/full/q1/persons')}}
json.dump(out, open('analysis/work/m64/quality.json', 'w'), indent=1); print(json.dumps(out, indent=1))
