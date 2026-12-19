import pandas as pd,glob,os,numpy as np
R=os.path.expanduser('~/mnt/NUC-brone-gaze-system/data/runs')
for i in range(1,12):
    d=f'{R}/20261219_AV_SA5_t{i}'
    try: g=pd.read_csv(d+'/csv/gaze_metrics.csv'); a=pd.read_csv(d+'/csv/audio_cue.csv')
    except Exception as e: print(i,'NODATA');continue
    if len(g)<20: print(i,'too short',len(g));continue
    t0=g.bag_epoch_sec.iloc[0]
    a['t']=a.bag_epoch_sec-t0; g['t']=g.bag_epoch_sec-t0
    sp=a[(a.is_speech==True)]
    out=sp[sp.direction_deg.abs()>39]
    on=out.t.iloc[0] if len(out) else np.nan
    s=g[g.audio_search_active==True]
    ss=s.t.iloc[0] if len(s) else np.nan
    # episodes
    ep=((g.audio_search_active==True)&(g.audio_search_active.shift(fill_value=False)==False)).sum()
    lock=s.audio_search_lock_deg.dropna(); 
    dirs=s.audio_direction_deg.dropna()
    after=g[g.t>=on] if on==on else g.iloc[:0]
    ot=after[after.is_on_target==True]; tot=ot.t.iloc[0]-on if len(ot) else np.nan
    tg=after[after.target_id.notna()]; ttg=tg.t.iloc[0]-on if len(tg) else np.nan
    print(f"t{i} dur={g.t.iloc[-1]:.0f}s fps={g.fps.median():.1f} speechfr={len(sp)} onset_out={on:.1f} dir_med={out.direction_deg.median():.0f} dir_IQR={out.direction_deg.quantile(.25):.0f}..{out.direction_deg.quantile(.75):.0f} search_lat={ss-on:.2f} episodes={ep} searchdir_med={dirs.median():.0f} head_az_max={g.head_azimuth_deg.abs().max():.0f} sign={np.sign(g.head_azimuth_deg.iloc[g.head_azimuth_deg.abs().idxmax()]):.0f} t_target={ttg:.1f} t_ontarget={tot:.1f} ontarget%={100*g.is_on_target.mean():.0f} states={g.audio_search_state.value_counts().to_dict()}")
