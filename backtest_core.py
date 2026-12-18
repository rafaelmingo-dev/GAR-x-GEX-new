"""Prospective observation archive and matched touch statistics. No fabricated history.
Run: python backtest_core.py --snapshots .panel_cache/snapshots --out results.csv
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import pandas as pd
import numpy as np
from validation_core import calendar, completed_session, TZ, quote_valid
from cache_manager import atomic_bytes

DTE_MAX = {'30 dias':30,'90 dias':90,'180 dias':180}


def archive_snapshot(payload, folder):
    """Only actual structural runs; quote refresh does not create new observations."""
    rows=[]
    published=pd.Timestamp(payload['generated_at']).tz_convert(TZ)
    for asset,res in payload['resultados'].items():
        price=res.get('Preço atual')
        if not quote_valid(price,res.get('Momento preço atual'),published):
            continue
        for block, data in res['blocos'].items():
            bands=data.get('bandas') or {}
            for layer in ('principal','secundaria'):
                item=data.get(layer)
                if not item:
                    continue
                low,high=float(item['Zona inferior']),float(item['Zona superior'])
                if low <= price <= high:
                    continue # already reached before observation begins
                last=min(pd.Timestamp(bands['periodo_fim']),pd.Timestamp(payload['gex_reference_date'])+pd.Timedelta(days=DTE_MAX[data['config']['gex_horizonte']]))
                rows.append({'asset':asset,'block':block,'layer':layer,'wall':item['Wall/Região GEX'],'rank':int(item['Rank Wall']),'side':item['Wall/Região GEX'].split()[0],'band':item['Banda GARCH'],'wall_price':float(item['Nível Wall/Região']),'band_price':float(item['Nível banda']),'low':low,'high':high,'price':float(price),'confluence_pct':float(item['Diferença Wall↔Banda %']),'until':last.date().isoformat(),'quote_time':str(res.get('Momento preço atual'))})
    snapshot={'schema':1,'published':published.isoformat(),'gex_reference':str(payload['gex_reference_date']),'garch_reference':str(payload['garch_data_reference']),'core_hashes':payload['core_hashes'],'source_hashes':payload.get('gex_metadata',{}).get('source_sha256',{}),'rows':rows}
    # First published observation per local day, no hindsight selection within day.
    path=Path(folder)/f'{published.date().isoformat()}.json'
    if rows and not path.exists():
        atomic_bytes(path,json.dumps(snapshot,ensure_ascii=False,allow_nan=False).encode())
    return path


def evaluate_observation(row, prices, published, asof, sessions=10):
    """Complete fixed window, next session onward; no selection on future outcomes."""
    start=pd.Timestamp(published).tz_convert(TZ).tz_localize(None).normalize()+pd.Timedelta(days=1)
    end=pd.Timestamp(row['until'])
    if end < start:
        return None,'horizonte encerrado'
    expected=calendar().sessions_in_range(start,end)[:sessions]
    if len(expected)<sessions:
        return None,'horizonte insuficiente para janela fixa'
    if expected[-1] > asof:
        return None,'janela ainda não encerrada'
    if prices.index.has_duplicates:
        return None,'datas duplicadas'
    if not {'Open','High','Low','Close','Stock Splits','Dividends'}.issubset(prices.columns):
        return None,'OHLC/eventos ausentes'
    # Splits after snapshot can retroactively change Yahoo historical nominal prices.
    subsequent=prices.loc[prices.index>=start]
    if subsequent['Stock Splits'].fillna(0).ne(0).any():
        return None,'split posterior: escala de preço não reconciliada'
    frame=prices.reindex(expected)
    values=frame[['Open','High','Low','Close']].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values<=0).any():
        return None,'OHLC incompleto'
    if frame[['Dividends','Stock Splits']].fillna(0).ne(0).any().any() or ('Capital Gains' in frame and frame['Capital Gains'].fillna(0).ne(0).any()):
        return None,'evento societário na janela'
    if (frame.High < frame[['Low','Open','Close']].max(axis=1)).any() or (frame.Low > frame[['High','Open','Close']].min(axis=1)).any():
        return None,'OHLC incoerente'
    low,high=row['low'],row['high']; p=row['price']; above=p>high
    if not (above or p<low):
        return None,'zona já alcançada na publicação'
    def hit(lo,hi):
        return (frame.High>=lo)&(frame.Low<=hi)
    zone=hit(low,high); garch=hit(row['band_price'],row['band_price']); gex=hit(row['wall_price'],row['wall_price'])
    idx=np.flatnonzero(zone.to_numpy())
    reversal=None; break_close=None
    if len(idx) and idx[0]<len(frame)-1:
        # Descriptive end-of-window close relative to zone after first touched day.
        last=float(frame.Close.iloc[-1]); reversal=bool(last>high if above else last<low); break_close=bool(last<low if above else last>high)
    return {'touch_zone':bool(zone.any()),'touch_garch':bool(garch.any()),'touch_gex':bool(gex.any()),'first_touch':str(expected[idx[0]].date()) if len(idx) else None,'reversal_end_close':reversal,'break_end_close':break_close,'window_end':str(expected[-1].date()),'distance_zone_pct':100*min(abs(p-low),abs(p-high))/p,'distance_garch_pct':100*abs(p-row['band_price'])/p,'distance_gex_pct':100*abs(p-row['wall_price'])/p},None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshots',type=Path,default=Path('.panel_cache/snapshots'))
    parser.add_argument('--out',type=Path,default=Path('backtest_results.csv'))
    parser.add_argument('--sessions',type=int,default=10)
    args=parser.parse_args()
    if not 1<=args.sessions<=60: parser.error('sessions entre 1 e 60')
    files=sorted(args.snapshots.glob('*.json'))
    if not files:
        print('Nenhum snapshot real disponível. Nenhuma estatística gerada.'); return 2
    import yfinance as yf
    snapshots=[json.loads(f.read_text()) for f in files]
    asof=completed_session(); output=[]
    observations=[(s,r) for s in snapshots for r in s['rows']]
    for asset in sorted({r['asset'] for s,r in observations}):
        items=[(s,r) for s,r in observations if r['asset']==asset]
        start=min(pd.Timestamp(s['published']).tz_convert(TZ).date() for s,r in items)
        try:
            prices=yf.Ticker(asset+'.SA').history(start=str(start),end=str((asof+pd.Timedelta(days=1)).date()),interval='1d',auto_adjust=False,actions=True,timeout=20)
            prices.index=pd.DatetimeIndex(prices.index).tz_localize(None).normalize()
            error=None
        except Exception as exc:
            error=f'Yahoo: {type(exc).__name__}: {exc}'
        for s,r in items:
            values,reason=(None,error) if error else evaluate_observation(r,prices,s['published'],asof,args.sessions)
            output.append({**r,'published':s['published'],'gex_reference':s['gex_reference'],'reason':reason,**(values or {})})
    args.out.parent.mkdir(parents=True,exist_ok=True)
    result=pd.DataFrame(output)
    result.to_csv(args.out,index=False)
    if result.empty or 'touch_zone' not in result:
        print('Sem janelas reais completas; nenhuma taxa de sucesso calculada.'); return 2
    valid=result.loc[result.reason.isna()].copy()
    if valid.empty:
        print('Sem janelas reais completas.'); return 2
    summary=valid.groupby(['block','layer'],dropna=False).agg(n=('asset','size'),zone_touch=('touch_zone','mean'),garch_touch=('touch_garch','mean'),gex_touch=('touch_gex','mean'),reversal_n=('reversal_end_close','count'),reversal=('reversal_end_close','mean'),break_close=('break_end_close','mean')).reset_index()
    summary.to_csv(args.out.with_name(args.out.stem+'_summary.csv'),index=False)
    valid['conf_group']=pd.cut(valid['confluence_pct'],[-np.inf,1,2,np.inf],right=False,labels=['<1%','1–<2%','>=2%'])
    detail=valid.groupby(['block','rank','side','band','conf_group'],observed=True,dropna=False).agg(n=('asset','size'),zone_touch=('touch_zone','mean'),garch_touch=('touch_garch','mean'),gex_touch=('touch_gex','mean'),reversal_n=('reversal_end_close','count'),reversal=('reversal_end_close','mean'),break_close=('break_end_close','mean'),mean_distance_zone_pct=('distance_zone_pct','mean')).reset_index()
    detail.to_csv(args.out.with_name(args.out.stem+'_detail.csv'),index=False)
    print(summary.to_string(index=False)); print('Taxas descritivas, amostras sobrepostas e distâncias diferentes; não provam vantagem preditiva.')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
