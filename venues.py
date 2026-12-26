"""Run with Python 3.12, pandas and numpy. Downloads two public Tardis sample files."""
from pathlib import Path
import subprocess
import numpy as np
import pandas as pd

start=1735689600000000
grid=start+np.arange(864000)*100000
size=0.1
def sweep(price,qty):
    take=np.clip(size-(qty.cumsum(axis=1)-qty),0,qty)
    return np.where(qty.sum(axis=1)>=size-1e-12,(price*take).sum(axis=1)/size,np.nan)
assert np.isclose(sweep(np.array([[100,102]]),np.array([[.05,.1]]))[0],101)
assert np.isnan(sweep(np.array([[100]]),np.array([[.01]]))[0])
def book(exchange,symbol,path):
    url=f'https://datasets.tardis.dev/v1/{exchange}/book_snapshot_5/2025/01/01/{symbol}.csv.gz'
    if not Path(path).exists():
        subprocess.run(['curl','-fsSL',url,'-o',path+'.tmp'],check=True)
        Path(path+'.tmp').rename(path)
    df=pd.read_csv(path,compression='gzip',usecols=lambda c:c=='local_timestamp' or '[' in c)
    print(exchange,len(df),'rows')
    df=df.sort_values('local_timestamp',kind='stable')
    ts=df.local_timestamp.to_numpy()
    i=np.searchsorted(ts,grid,side='right')-1
    age=np.where(i<0,np.inf,(grid-ts[i])/1000)
    out={}
    for side,sign in [('asks',1),('bids',-1)]:
        p,q=[df[[f'{side}[{j}].{field}' for j in range(5)]].to_numpy()[i] for field in ('price','amount')]
        age[~((p>0).all(1)&(q>0).all(1)&(np.diff(p,axis=1)*sign>=0).all(1))]=np.inf
        out[side]=(p[:,0],sweep(p,q))
    age[out['asks'][0]<=out['bids'][0]]=np.inf
    return age,out
a,B=book('binance','BTCUSDT','b.gz')
for venue,symbol,path in [('kraken','XBT-USDT','k.gz'),('okex','BTC-USDT','ok.gz'),('bybit-spot','BTCUSDT','by.gz')]:
    b,K=book(venue,symbol,path)
    valid=np.maximum(a,b)<=250
    edges=np.fmax(K['bids'][1]/B['asks'][1],B['bids'][1]/K['asks'][1])
    x=(edges[valid & np.isfinite(edges)]-1)*10000
    depth=np.isfinite(K['bids'][1])&np.isfinite(K['asks'][1])
    print(venue,'fresh',int((b<=250).sum()),'two-sided depth among fresh',depth[b<=250].mean(),'joint',valid.sum(),'priceable',len(x),'max',max(x),'counts over 0/5/10/20/50 bp',[(x>t).sum().item() for t in [0,5,10,20,50]])
