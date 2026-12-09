"""API prediksi unit Daihatsu D540 memakai model asli Cell #224 TA Fionna.

Tidak ada fit(), training ulang, atau tuning pada modul ini.
Jalankan pada Python + scikit-learn 1.6.1 (versi ekspor Colab).
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

BASE = Path(__file__).resolve().parent
DATA = BASE / 'data'
CFG = json.loads((BASE / 'konfigurasi_model.json').read_text(encoding='utf-8'))
TYPES = list(CFG['tipe_mobil'])
FEATURES = list(CFG['feature_columns'])
LAST_TRAIN = str(CFG['periode_terakhir'])
MODEL_FILE = BASE / 'random_forest_fionna.joblib'
REQUIRED_SKLEARN = '1.6.1'

app = FastAPI(title='TA Fionna - Random Forest D540', version='0.1.0',
              description='API inferensi Random Forest dari Colab, tanpa pelatihan ulang.')
origins = [s.strip() for s in os.environ.get(
    'ALLOWED_ORIGINS','http://localhost:5173,http://127.0.0.1:5173').split(',') if s.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=False,
                   allow_methods=['GET'],allow_headers=['*'])


def _inc(period: str) -> str:
    yr,mo = map(int,period.split('-'))
    return f'{yr + (mo == 12):04d}-{1 if mo == 12 else mo+1:02d}'


def _months(start: str, end: str):
    period = start
    while period <= end:
        yield period
        period = _inc(period)


def _check_period(period: str):
    try:
        d = date.fromisoformat(period+'-01')
    except ValueError:
        raise HTTPException(422,'periode harus YYYY-MM, misalnya 2026-04')
    if d.year < 2018 or d.year > 2030:
        raise HTTPException(422,'periode di luar rentang aplikasi')
    return period


def _check_future(period: str):
    _check_period(period)
    if period <= LAST_TRAIN:
        raise HTTPException(422,f'periode prediksi harus setelah {LAST_TRAIN}')
    # Batas demo: 24 bulan sesudah akhir training; horizon panjang berisiko.
    if period > '2027-12':
        raise HTTPException(422,'batas prediksi demo sampai 2027-12')


def _read_csv(name: str) -> list[dict]:
    with (DATA / name).open(encoding='utf-8-sig',newline='') as fh:
        return list(csv.DictReader(fh))


@lru_cache(maxsize=1)
def _history() -> dict[str,dict[str,float]]:
    # Historis ekspor asli Colab, tidak ditambahkan data 2026 ke proses training.
    hist: dict[str,dict[str,float]] = defaultdict(dict)
    with (BASE / 'historis_penjualan.csv').open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            p,t=r['Periode'],r['Tipe Unit Model']
            if t not in TYPES or t in hist[p]:
                raise RuntimeError('Histori mengandung tipe tak dikenal atau duplikat')
            hist[p][t] = float(r['Penjualan'])
    for p in _months('2018-01',LAST_TRAIN):
        if set(hist.get(p,{})) != set(TYPES):
            raise RuntimeError(f'Histori model tidak lengkap pada {p}')
    return dict(hist)


@lru_cache(maxsize=1)
def _actuals() -> dict[str,dict[str,int]]:
    actual: dict[str,dict[str,int]] = defaultdict(dict)
    for row in _read_csv('aktual_2026_d540.csv'):
        p,t=row['Periode'],row['Tipe Unit Model']
        if t not in TYPES or t in actual[p]:
            raise RuntimeError(f'Duplikat/tipe tidak dikenal: {p} {t}')
        v=int(row['Penjualan'])
        if v<0:raise RuntimeError('Penjualan negatif di aktual 2026')
        actual[p][t]=v
    # Semua kombinasi sembilan tipe, termasuk nol yang berasal dari bulan terlapor.
    for p,vals in actual.items():
        if set(vals)!=set(TYPES):raise RuntimeError(f'Panel 2026 belum lengkap: {p}')
    return dict(actual)


def _statuses() -> dict[str,str]:
    statuses=json.loads((DATA/'status_bulan_2026.json').read_text(encoding='utf-8'))
    if any(v not in ('provisional','confirmed') for v in statuses.values()):
        raise RuntimeError('Status bulanan hanya boleh provisional/confirmed')
    if any(p not in _actuals() for p in statuses):
        raise RuntimeError('Bulan status tidak ditemukan di data aktual')
    return statuses


@lru_cache(maxsize=1)
def _prices() -> dict[str,dict]:
    result={}
    for r in _read_csv('harga_referensi_d540_2026.csv'):
        t=r['Tipe Unit Model']
        result[t]={'harga_referensi':int(r['Median Harga Total A/R']),
                   'jumlah_sampel':int(r['Jumlah Transaksi']),
                   'periode_sumber':r['Periode Sumber']}
    if set(result)!=set(TYPES):raise RuntimeError('Harga acuan belum tersedia seluruh tipe')
    return result


@lru_cache(maxsize=1)
def _model():
    # File joblib/pickle hanya boleh berasal dari sumber yang dipercayai.
    # scikit-learn 1.8 tidak kompatibel dengan ekspor 1.6.1: jangan memakai patch
    # kelas privat sklearn atau melakukan training ulang untuk mengakalinya.
    if sklearn.__version__ != REQUIRED_SKLEARN:
        raise RuntimeError(f'Model diekspor menggunakan scikit-learn {REQUIRED_SKLEARN}; '
                           f'lingkungan saat ini {sklearn.__version__}. '
                           'Gunakan requirements.txt di virtual environment baru.')
    mdl=joblib.load(MODEL_FILE)
    if list(getattr(mdl,'feature_names_in_',[]))!=FEATURES:
        raise RuntimeError('Fitur pada model tidak sama dengan konfigurasi Colab')
    return mdl


def _build_features(series: dict[str,list[float]], period: str) -> pd.DataFrame:
    yr,mo=map(int,period.split('-'))
    rows=[]
    for t in TYPES:
        y=series[t]
        if len(y)<12:raise RuntimeError('Riwayat kurang dari 12 bulan')
        rows.append({
            'Tipe Unit Model':t,'Tahun':yr,'Bulan':mo,'Triwulan':(mo-1)//3+1,
            'lag_1':y[-1],'lag_2':y[-2],'lag_3':y[-3],
            'lag_6':y[-6],'lag_12':y[-12],
            'rolling_mean_3':float(np.mean(y[-3:])),
            'rolling_mean_6':float(np.mean(y[-6:])),
            'bulan_sin':math.sin(2*math.pi*mo/12),
            'bulan_cos':math.cos(2*math.pi*mo/12),
        })
    return pd.DataFrame(rows)[FEATURES]


def forecast(target: str, use_provisional: bool = False) -> dict:
    """Forecast rekursif dari Des 2025. Aktual dipakai HANYA untuk bulan sebelumnya.

    use_provisional=False : pakai hanya actual dengan status confirmed.
    use_provisional=True  : skenario simulasi memakai actual provisional Jan-Mar.
    """
    _check_future(target)
    base=_history()
    actuals=_actuals()
    statuses=_statuses()
    series={t:[base[p][t] for p in _months('2018-01',LAST_TRAIN)] for t in TYPES}
    last_preds={}
    actual_used=[];predicted_used=[]
    for period in _months(_inc(LAST_TRAIN),target):
        x=_build_features(series,period)
        raw=np.asarray(_model().predict(x),dtype=float)
        if len(raw)!=len(TYPES) or not np.isfinite(raw).all():
            raise RuntimeError(f'Output model tidak valid untuk {period}')
        # Sesuai Cell #224: clip nilai negatif, pembulatan 0.5 ke atas.
        last_preds={t:{'prediksi_float':round(float(max(v,0)),4),
                       'prediksi_unit':int(math.floor(max(v,0)+0.5))}
                    for t,v in zip(TYPES,raw)}
        if period==target:break
        accepted=(period in actuals and (statuses.get(period)=='confirmed' or use_provisional))
        if accepted:
            append={t:actuals[period][t] for t in TYPES}
            actual_used.append({'periode':period,'status':statuses[period]})
        else:
            append={t:last_preds[t]['prediksi_unit'] for t in TYPES}
            predicted_used.append(period)
        for t in TYPES:series[t].append(float(append[t]))
    details=[]
    for t in TYPES:
        unit=last_preds[t]['prediksi_unit']; price=_prices()[t]
        details.append({'tipe_mobil':t,**last_preds[t],
                        'harga_acuan_ar':price['harga_referensi'],
                        'sampel_harga':price['jumlah_sampel'],
                        'estimasi_nilai_ar':unit*price['harga_referensi'],
                        'aktual_unit':actuals.get(target,{}).get(t),
                        'status_aktual':statuses.get(target)})
    return {'periode':target,'model':'Random Forest final Cell #224',
            'scope_cabang':'D540 / A','trained_until':LAST_TRAIN,
            'use_provisional':use_provisional,
            'aktual_sebelumnya_dipakai':actual_used,
            'bulan_rekursif':predicted_used,
            'total_prediksi_unit':sum(x['prediksi_unit'] for x in details),
            'total_estimasi_nilai_ar':sum(x['estimasi_nilai_ar'] for x in details),
            'harga_disclaimer':'Harga Total A/R median Jan-Mar 2026, bukan kepastian harga jual/omzet.',
            'hasil_per_tipe':details}


@app.get('/health')
def health():
    version=sklearn.__version__
    return {'status':'ready' if version==REQUIRED_SKLEARN else 'dependency_mismatch',
            'model_source':'Colab original Cell #224',
            'model_sha256':hashlib.sha256(MODEL_FILE.read_bytes()).hexdigest(),
            'sklearn_runtime':version,'sklearn_required':REQUIRED_SKLEARN,
            'bulan_aktual_d540':sorted(_actuals()),'bulan_status':_statuses()}


@app.get('/api/metadata')
def metadata():
    return {'tipe_mobil':TYPES,'fitur_model':FEATURES,'training_cutoff':LAST_TRAIN,
            'model':'Random Forest (tidak ditraining ulang)',
            'cabang':'D540, padanannya A pada file 2026',
            'status_bulan':_statuses(),
            'peringatan':'Data D542 dan D543 di file Excel 2026 tidak digabung ke model D540.'}


@app.get('/api/actuals')
def actuals():
    items=[]
    for p in sorted(_actuals()):
        rows=[{'tipe_mobil':t,'unit':_actuals()[p][t]} for t in TYPES]
        items.append({'periode':p,'status':_statuses().get(p,'provisional'),
                      'jumlah_unit':sum(r['unit'] for r in rows),'per_tipe':rows})
    return {'scope_cabang':'D540', 'bulan':items}


@app.get('/api/prices')
def prices():
    return {'scope_cabang':'D540','harga':'Median Harga Total A/R Jan-Mar 2026',
            'interpretasi':'Nilai referensi, bukan harga jual pasti',
            'per_tipe':_prices()}


@app.get('/api/predict')
def predict(period: str=Query(...,description='YYYY-MM'),
            tipe: str=Query('ALL',description='ALL atau tipe mobil'),
            use_provisional: bool=False):
    result=forecast(period,use_provisional)
    chosen=tipe.strip().upper()
    if chosen!='ALL':
        if chosen not in TYPES:raise HTTPException(422,f'Tipe tidak dikenal, pilih {TYPES}')
        result['hasil_per_tipe']=[r for r in result['hasil_per_tipe'] if r['tipe_mobil']==chosen]
        result['total_prediksi_unit']=sum(x['prediksi_unit'] for x in result['hasil_per_tipe'])
        result['total_estimasi_nilai_ar']=sum(x['estimasi_nilai_ar'] for x in result['hasil_per_tipe'])
    return result


@app.get('/api/dashboard')
def dashboard(period: str=Query('2026-04'),use_provisional: bool=False):
    f=forecast(period,use_provisional)
    h=_history(); a=_actuals();statuses=_statuses()
    historical=[]
    for p in sorted(h)[-12:]:
        historical.append({'periode':p,'jumlah_aktual_unit':int(sum(h[p].values())),
                           'status':'historis_training'})
    for p in sorted(a):
        historical.append({'periode':p,'jumlah_aktual_unit':sum(a[p].values()),
                           'status':statuses.get(p,'provisional')})
    return {'periode':period,'prediksi_total_unit':f['total_prediksi_unit'],
            'estimasi_nilai_ar':f['total_estimasi_nilai_ar'],
            'per_tipe':f['hasil_per_tipe'],'tren_aktual':historical,
            'bulan_rekursif':f['bulan_rekursif'],
            'aktual_sebelumnya_dipakai':f['aktual_sebelumnya_dipakai'],
            'use_provisional':use_provisional,
            'scope_cabang':'D540'}


@app.get('/api/evaluasi-awal-2026')
def early_2026_evaluation(use_provisional: bool=False):
    """Evaluasi tambahan, BUKAN pengganti evaluasi testing Cell #222."""
    errors=[];month_summary=[]
    for period in sorted(_actuals()):
        f=forecast(period,use_provisional)
        observed=_actuals()[period]
        pred={r['tipe_mobil']:r['prediksi_unit'] for r in f['hasil_per_tipe']}
        err=[abs(pred[t]-observed[t]) for t in TYPES]
        errors += err
        month_summary.append({'periode':period,'status':_statuses()[period],
                              'prediksi_total':sum(pred.values()),
                              'aktual_total':sum(observed.values()),
                              'error_total':sum(pred.values())-sum(observed.values())})
    import statistics
    total_actual=sum(sum(v.values()) for v in _actuals().values())
    return {'metode':'one-step with prior actual' if use_provisional else 'recursive from 2025-12',
            'status_evaluasi':'sementara, aktual 2026 belum dikonfirmasi',
            'tidak_mengganti':'Hasil uji Cell #222',
            'mae_per_tipe_bulan':round(statistics.mean(errors),4),
            'wape_persen':round(100*sum(errors)/total_actual,4),
            'per_bulan':month_summary}


@app.get('/api/feature-importance')
def feature_importance():
    pipeline=_model()
    pre=pipeline.named_steps['preprocessor']; forest=pipeline.named_steps['model']
    names=list(pre.get_feature_names_out())
    importances=list(forest.feature_importances_)
    rows=[{'fitur':str(n),'importance':float(v)} for n,v in zip(names,importances)]
    rows.sort(key=lambda a:a['importance'],reverse=True)
    return {'model':'Random Forest final Cell #224',
            'catatan':'Fitur kategori model kendaraan telah di-one-hot encode.',
            'fitur':rows}

from color_analytics import router as color_analytics_router
app.include_router(color_analytics_router)

from showroom_analysis import create_showroom_router

app.include_router(
    create_showroom_router(
        forecast_fn=forecast,
        statuses_fn=_statuses,
        last_train=LAST_TRAIN,
        model_types=TYPES,
    )
)