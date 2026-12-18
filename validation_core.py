"""Validity policies. Thresholds are operational choices, not market observations."""
from functools import lru_cache
import math
import pandas as pd
import numpy as np
import exchange_calendars as xcals

TZ = 'America/Sao_Paulo'
QUOTE_MAX_MINUTES = 30  # includes potential vendor latency
BASE_MAX_SESSIONS = 2  # after latest completed session
MIN_OI_COVERAGE = 0.50  # conservative eligibility policy, not calibrated
MAX_REL_SPREAD = 0.50

@lru_cache(maxsize=1)
def calendar():
    return xcals.get_calendar('BVMF')

def local_timestamp(value):
    t = pd.Timestamp(value)
    if pd.isna(t):
        raise ValueError('timestamp ausente')
    return t.tz_localize(TZ) if t.tzinfo is None else t.tz_convert(TZ)

def completed_session(now=None):
    now = local_timestamp(now if now is not None else pd.Timestamp.now(tz=TZ))
    d = now.tz_localize(None).normalize()
    c = calendar()
    s = c.date_to_session(d, direction='previous')
    if c.session_close(s) > now:
        s = c.previous_session(s)
    return pd.Timestamp(s).tz_localize(None).normalize()

def session_lag(date, now=None):
    d = pd.Timestamp(date).tz_localize(None).normalize()
    last = completed_session(now)
    if d > last or not calendar().is_session(d):
        raise ValueError('data não corresponde a sessão concluída')
    return len(calendar().sessions_in_range(d, last)) - 1

def quote_valid(price, timestamp, now=None):
    try:
        p = float(price)
        t = local_timestamp(timestamp)
        n = local_timestamp(now if now is not None else pd.Timestamp.now(tz=TZ))
        if not math.isfinite(p) or p <= 0 or t > n:
            return False
        d = n.tz_localize(None).normalize()
        c = calendar()
        if c.is_session(d) and c.session_open(d) <= n < c.session_close(d):
            return t.tz_localize(None).normalize() == d and (n-t).total_seconds() <= QUOTE_MAX_MINUTES*60 and t >= c.session_open(d)
        s = completed_session(n)
        close = c.session_close(s)
        return t.tz_localize(None).normalize() == s and 0 <= (close-t).total_seconds() <= QUOTE_MAX_MINUTES*60
    except (ValueError, TypeError, OverflowError, KeyError):
        return False

def validate_fit(fit):
    if getattr(fit, 'convergence_flag', None) != 0:
        raise ValueError('GARCH não convergiu')
    p = fit.params
    vals = np.asarray(p, dtype=float)
    if not np.isfinite(vals).all():
        raise ValueError('parâmetros GARCH não finitos')
    names = ['omega','alpha[1]','alpha[2]','beta[1]','beta[2]']
    v = [float(p[k]) for k in names]
    if v[0] <= 0 or min(v[1:]) < 0 or sum(v[1:]) >= 1:
        raise ValueError('GARCH sem variância positiva estacionária')

def validate_history(df, *, crypto=False, now=None):
    now = local_timestamp(now if now is not None else pd.Timestamp.now(tz=TZ))
    if df.empty or df.index.has_duplicates or df.index.normalize().has_duplicates or df.index.hasnans:
        raise ValueError('histórico vazio ou datas duplicadas/inválidas')
    if not df.index.is_monotonic_increasing:
        raise ValueError('histórico fora de ordem')
    cols = ['Open','High','Low','Close'] + (['Adj Close'] if 'Adj Close' in df else [])
    vals = df[cols].to_numpy(dtype=float)
    if not np.isfinite(vals).all() or (vals <= 0).any():
        raise ValueError('OHLC/Adj Close inválido')
    if ((df.High < df[['Open','Close','Low']].max(axis=1)) | (df.Low > df[['Open','Close','High']].min(axis=1))).any():
        raise ValueError('OHLC inconsistente')
    if crypto:
        last = now.tz_convert('UTC').tz_localize(None).normalize() - pd.Timedelta(days=1)
        expected = pd.date_range(df.index[0].normalize(), last, freq='D')
    else:
        last = completed_session(now)
        expected = calendar().sessions_in_range(df.index[0].normalize(), last)
    if len(expected) == 0 or df.index[-1].normalize() < last:
        raise ValueError('histórico diário defasado')
    missing = expected.difference(df.index.normalize())
    if len(missing):
        raise ValueError(f'histórico com {len(missing)} sessão(ões)/dia(s) ausente(s)')
    if len(df.index.normalize().difference(expected)):
        raise ValueError('histórico contém sessão não concluída ou inválida')
    return df
