"""Source BCB SGS 1178: realized annualized Selic, flat BSM proxy, not DI curve."""
import math
import pandas as pd
import requests
from validation_core import calendar

URL = 'https://api.bcb.gov.br/dados/serie/bcdata.sgs.1178/dados'

def selic_for_date(reference, session=None):
    d = pd.Timestamp(reference).normalize()
    start = d - pd.Timedelta(days=15)
    get = requests.get if session is None else session.get
    r = get(URL, params={'formato':'json','dataInicial':start.strftime('%d/%m/%Y'),'dataFinal':d.strftime('%d/%m/%Y')}, timeout=(10,30))
    r.raise_for_status()
    records = r.json()
    if not isinstance(records,list):
        raise ValueError('Resposta SGS inválida')
    observations = []
    for row in records:
        day = pd.to_datetime(row['data'], format='%d/%m/%Y')
        value = float(row['valor'])
        if start <= day <= d and math.isfinite(value) and -100 < value < 100:
            observations.append((day,value))
    if not observations:
        raise ValueError('SGS sem observação válida')
    by_day = {}
    for day, val in observations:
        if day in by_day and by_day[day] != val:
            raise ValueError("SGS retornou valores conflitantes na mesma data")
        by_day[day] = val
    day = max(by_day)
    annual = by_day[day]
    if not calendar().is_session(day) or not calendar().is_session(d) or len(calendar().sessions_in_range(day,d))-1 > 2:
        raise ValueError('Selic fora da tolerância de dois pregões')
    return {'source':'BCB SGS 1178','url':URL,'date':day.date().isoformat(),'annual_pct':annual,'continuous_rate':math.log1p(annual/100),'method':'Selic realizada plana; não é curva DI'}
