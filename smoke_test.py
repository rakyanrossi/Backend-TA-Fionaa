"""Jalankan 'python smoke_test.py' setelah pip install -r requirements.txt.
Hanya menguji inferensi dan konsistensi, tidak melatih model ulang.
"""
import sklearn
from main import _actuals,_history,_model,forecast,FEATURES,TYPES,REQUIRED_SKLEARN

assert sklearn.__version__ == REQUIRED_SKLEARN, (
    f'Gunakan sklearn {REQUIRED_SKLEARN}, sekarang {sklearn.__version__}')
assert len(_history()) == 96
assert len(_history()) * len(TYPES) == 864
assert [sum(_actuals()[p].values()) for p in sorted(_actuals())] == [100,90,60]
assert list(_model().feature_names_in_) == FEATURES
jan = forecast('2026-01')
assert jan['total_prediksi_unit'] == 83, jan['total_prediksi_unit']
assert not jan['aktual_sebelumnya_dipakai']
april_base = forecast('2026-04')
april_preview = forecast('2026-04',use_provisional=True)
assert len(april_base['hasil_per_tipe']) == 9
assert len(april_preview['aktual_sebelumnya_dipakai']) == 3
assert not april_base['aktual_sebelumnya_dipakai']
print('SMOKE TEST LULUS: original joblib, 13 fitur, Jan 2026=83, '
      'historis 864, aktual D540=250, 2 mode forecast April.')
