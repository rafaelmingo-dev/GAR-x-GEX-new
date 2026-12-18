"""Actual online acceptance check. Exits nonzero if data/dependencies unavailable.
No test fixtures or alternative invented observations are used here.
"""
from pathlib import Path
import sys
import subprocess
import argparse
import importlib.metadata
import json
import pandas as pd
from cache_manager import read_cache, hashes, valid_blocks
from validation_core import completed_session


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='.panel_cache/painel_v4.pkl')
    parser.add_argument('--timeout',type=int,default=3600)
    args=parser.parse_args()
    root=Path(__file__).resolve().parent
    output=Path(args.output).resolve()
    for pkg in ('arch','yfinance','streamlit','exchange-calendars','filelock','pandas','numpy','scipy','requests','lxml'):
        try: print(pkg, importlib.metadata.version(pkg),flush=True)
        except importlib.metadata.PackageNotFoundError:
            print(f'Dependência ausente: {pkg}',file=sys.stderr); return 2
    print('Última sessão concluída:',completed_session(),flush=True)
    started=pd.Timestamp.now(tz='UTC')
    try:
        subprocess.run([sys.executable,str(root/'panel_worker.py'),'--output',str(output),'--force-gex'],cwd=root,timeout=args.timeout,check=True)
        payload=read_cache(output)
        if pd.Timestamp(payload['generated_at']).tz_convert('UTC') < started:
            raise ValueError('Cache é anterior à execução')
        if payload['core_hashes']!=hashes(root): raise ValueError('Hashes incompatíveis')
    except Exception as exc:
        print(f'HOMOLOGAÇÃO FALHOU: {type(exc).__name__}: {exc}',file=sys.stderr);return 1
    print(json.dumps({'status':'pipeline_real_executado','reference':str(payload['gex_reference_date']),'generated_at':str(payload['generated_at']),'valid_blocks':len(valid_blocks(payload)),'assets':len(payload['resultados']),'universe':payload.get('universe'),'errors':payload.get('erros'),'source_sha256':payload.get('gex_metadata',{}).get('source_sha256'),'rate':payload.get('gex_metadata',{}).get('risk_free_rate_source'),'limitations':'Não comprova multiplicador financeiro, capacidade preditiva nem deploy Cloud.'},ensure_ascii=False,indent=2,default=str))
    return 0

if __name__=='__main__':raise SystemExit(main())
