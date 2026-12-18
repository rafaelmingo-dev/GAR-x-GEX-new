"""Local trusted cache only. Never load user-provided pickle files."""
import hashlib
import math
import os
import pickle
import tempfile
from pathlib import Path
import pandas as pd
from filelock import FileLock

CACHE_SCHEMA = 5
PROJECT_VERSION = 'GARCH × GEX — CONFLUÊNCIA V4'
MODULE_DIR = Path(__file__).resolve().parent
CACHE_DIR = MODULE_DIR / '.panel_cache'
LOCK_PATH = CACHE_DIR / 'worker.lock'
CORE_FILES = ('gex_core.py','garch_core.py','confluence_core.py','panel_worker.py','validation_core.py','market_data.py','cache_manager.py','backtest_core.py','universe_core.py')

def hashes(root=MODULE_DIR):
    return {n: hashlib.sha256((root/n).read_bytes()).hexdigest() for n in CORE_FILES}

def validate_payload(payload):
    if not isinstance(payload,dict) or payload.get('cache_schema') != CACHE_SCHEMA:
        raise ValueError('schema incompatível')
    results = payload.get('resultados')
    if not isinstance(results,dict) or not results:
        raise ValueError('sem resultados')
    for key in ('generated_at','gex_reference_date','garch_data_reference'):
        if pd.isna(pd.Timestamp(payload[key])):
            raise ValueError(f'{key} ausente')
    for asset, res in results.items():
        if asset != res.get('Ativo') or set(res.get('blocos',{})) != {'Mensal × 30D','Semestral × 90D','Semestral × 180D'}:
            raise ValueError(f'resultado inconsistente: {asset}')
        for name, block in res['blocos'].items():
            for layer,ranks in (('principal',{1}),('secundaria',{2,3})):
                item=block.get(layer)
                if item is None:
                    continue
                try:
                    spot=float(item['Spot GEX']); wall=float(item['Nível Wall/Região']); band=float(item['Nível banda']); conf=float(item['Diferença Wall↔Banda %'])
                    if not all(math.isfinite(x) and x>0 for x in (spot,wall,band)) or not math.isclose(conf,abs(wall-band)/spot*100,rel_tol=1e-9,abs_tol=1e-10):
                        raise ValueError('valores/fórmula inválidos')
                    label=item['Wall/Região GEX']; band_label=item['Banda GARCH']; rank=int(item['Rank Wall'])
                    if rank not in ranks or not ((label.startswith('Call ') and band_label in ('+1,5σ','+2σ')) or (label.startswith('Put ') and band_label in ('-1,5σ','-2σ'))):
                        raise ValueError('pareamento inválido')
                    quality=(block.get('metrics') or {}).get('quality',{})
                    if quality.get('eligible') is not True or not block.get('bandas'):
                        raise ValueError('fonte do bloco não elegível')
                except (ValueError,TypeError,KeyError,OverflowError) as exc:
                    raise ValueError(f'{asset} {name} {layer}: {exc}') from exc
    if not valid_blocks(payload):
        raise ValueError('nenhum bloco de confluência elegível')
    return payload

def valid_blocks(payload):
    return {(a,b,k) for a,r in payload.get('resultados',{}).items() for b,v in r.get('blocos',{}).items() for k in ('principal','secundaria') if v.get(k) is not None}

def read_cache(path):
    with Path(path).open('rb') as f:
        return validate_payload(pickle.load(f))

def atomic_bytes(path, data):
    path = Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name+'.', suffix='.part', dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)

def save_cache(payload,path,*,quotes_only=False):
    path=Path(path)
    validate_payload(payload)
    if path.exists():
        try:
            old=read_cache(path)
        except Exception:
            old=None
        if old is not None:
            if pd.Timestamp(payload['gex_reference_date']) < pd.Timestamp(old['gex_reference_date']):
                raise ValueError('base regressiva; cache preservado')
            same = pd.Timestamp(payload['gex_reference_date']) == pd.Timestamp(old['gex_reference_date']) and pd.Timestamp(payload['garch_data_reference']) == pd.Timestamp(old['garch_data_reference'])
            if same and old.get('core_hashes') == payload.get('core_hashes') and valid_blocks(old)-valid_blocks(payload):
                raise ValueError('atualização perdeu blocos válidos da mesma referência; cache preservado')
            if not quotes_only:
                atomic_bytes(path.with_name(path.stem+'.previous.pkl'), path.read_bytes())
    atomic_bytes(path,pickle.dumps(payload,protocol=pickle.HIGHEST_PROTOCOL))

def worker_lock():
    CACHE_DIR.mkdir(parents=True,exist_ok=True)
    return FileLock(str(LOCK_PATH),timeout=0)
