import calendar
import json
from collections import Counter
from datetime import date
from pathlib import Path

from fastapi import APIRouter, HTTPException


BASE = Path(__file__).resolve().parent

MONTHS = [
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
]


def label(period):
    year, month = map(int, period.split("-"))
    return f"{MONTHS[month - 1]} {year}"


def shift(period, count):
    year, month = map(int, period.split("-"))
    year, month = divmod(
        year * 12 + month - 1 + count,
        12,
    )
    return f"{year:04d}-{month + 1:02d}"


def note(title, fact, meaning, action):
    return {
        "judul": title,
        "temuan": fact,
        "makna": meaning,
        "tindakan": action,
    }


def change(current, previous):
    difference = current - previous

    if previous == 0:
        return (
            f"{current} unit dibanding "
            "0 unit sebelumnya"
        )

    if difference == 0:
        return f"tetap {current} unit"

    direction = "naik" if difference > 0 else "turun"
    percentage = abs(difference) / previous * 100

    return (
        f"{direction} {abs(difference)} unit "
        f"({percentage:.1f}%) dari {previous} "
        f"menjadi {current} unit"
    )


def model_type(unit_type):
    return {
        "NEW AYLA": "AYLA",
        "NEW ROCKY": "ROCKY",
    }.get(unit_type, unit_type)


def create_showroom_router(
    forecast_fn,
    statuses_fn,
    last_train,
    model_types,
):
    router = APIRouter()

    def read():
        try:
            path = (
                BASE
                / "data"
                / "analisis_dashboard.json"
            )

            data = json.loads(
                path.read_text(encoding="utf-8")
            )

            if data["schema_version"] != 1:
                raise ValueError(
                    "Versi agregat tidak sesuai"
                )

            statuses = statuses_fn()

            periods = sorted(
                {
                    period
                    for period in data["coverage"]
                    if (
                        period <= last_train
                        or statuses.get(period) == "confirmed"
                    )
                }
            )

            if not periods:
                raise ValueError(
                    "Tidak ada periode aktual final"
                )

            return data["rows"], periods

        except (OSError, ValueError, KeyError):
            raise HTTPException(
                status_code=503,
                detail=(
                    "Agregat Dashboard belum siap. "
                    "Periksa analisis_dashboard.json "
                    "dan status bulan."
                ),
            )

    def subset(rows, period):
        return [
            row
            for row in rows
            if row["periode"] == period
        ]

    def total(rows):
        return sum(
            row["unit"]
            for row in rows
        )

    def counts(rows, key):
        result = Counter()

        for row in rows:
            name = row[key] or "(Tidak tercatat)"
            result[name] += row["unit"]

        return result

    def actual_insights(rows, periods, period):
        current = subset(rows, period)
        previous = shift(period, -1)

        current_total = total(current)
        values = counts(current, "tipe")
        insights = []

        if current_total == 0:
            return [
                note(
                    "Tidak ada transaksi tercatat",
                    (
                        f"Total penjualan {label(period)} "
                        "adalah 0 unit."
                    ),
                    (
                        "Belum ada kontribusi penjualan pada "
                        "periode ini sehingga pencapaian perlu "
                        "ditinjau dari penawaran sampai closing."
                    ),
                    (
                        "Tinjau penawaran aktif dan transaksi "
                        "tertunda. Pisahkan kendala unit, "
                        "pembiayaan, dan jadwal penyerahan."
                    ),
                )
            ]

        leader, leader_units = sorted(
            values.items(),
            key=lambda item: (-item[1], item[0]),
        )[0]

        comparison = ""
        previous_values = Counter()

        if previous in periods:
            previous_values = counts(
                subset(rows, previous),
                "tipe",
            )

            comparison = (
                f" Dibanding {label(previous)}, "
                f"{change(leader_units, previous_values[leader])}."
            )

        if (
            previous in periods
            and leader_units < previous_values[leader]
        ):
            leader_action = (
                f"Prioritaskan peninjauan penawaran {leader} "
                "yang belum closing. Pisahkan kendala "
                "ketersediaan unit, harga, dan pembiayaan "
                "agar tindak lanjut sesuai masalah "
                "setiap calon pembeli."
            )
        else:
            leader_action = (
                f"Prioritaskan kesiapan display dan jadwal "
                f"test drive {leader}. Cocokkan calon pembeli "
                "aktif dengan unit siap jual sebelum "
                "mengusulkan tambahan pemesanan."
            )

        insights.append(
            note(
                "Tipe dengan kontribusi terbesar",
                (
                    f"{leader} mencatat {leader_units} "
                    f"dari {current_total} unit "
                    f"({leader_units / current_total * 100:.1f}%) "
                    f"pada {label(period)}."
                    f"{comparison}"
                ),
                (
                    f"{leader} menyumbang "
                    f"{leader_units / current_total * 100:.1f}% "
                    "penjualan showroom. Perubahan penjualan "
                    "tipe ini berpengaruh pada pencapaian "
                    "total showroom."
                ),
                leader_action,
            )
        )

        if previous in periods:
            all_types = (
                set(values)
                | set(previous_values)
            )

            differences = sorted(
                (
                    (
                        values[unit_type]
                        - previous_values[unit_type],
                        unit_type,
                    )
                    for unit_type in all_types
                ),
                key=lambda item: (item[0], item[1]),
            )

            difference, declining_type = differences[0]

            if difference < 0:
                showroom_difference = (
                    current_total
                    - total(subset(rows, previous))
                )

                if showroom_difference >= 0:
                    meaning = (
                        f"Penjualan {declining_type} menurun "
                        "saat total showroom tidak menurun. "
                        "Evaluasi perlu difokuskan pada "
                        "proses penawaran dan ketersediaan "
                        "tipe tersebut."
                    )
                else:
                    meaning = (
                        f"{declining_type} kehilangan "
                        f"{abs(difference)} unit dibanding "
                        "bulan sebelumnya, sementara total "
                        "showroom turun "
                        f"{abs(showroom_difference)} unit. "
                        "Tipe ini menjadi salah satu fokus "
                        "untuk memulihkan volume penjualan."
                    )

                insights.append(
                    note(
                        "Penurunan yang perlu diperiksa",
                        (
                            f"{declining_type}: "
                            f"{change(
                                values[declining_type],
                                previous_values[declining_type],
                            )} dibanding {label(previous)}."
                        ),
                        meaning,
                        (
                            f"Telusuri penawaran {declining_type} "
                            "yang tertunda atau batal. Jika "
                            "calon pembeli menunggu unit, "
                            "koordinasikan ketersediaan; "
                            "jika kendalanya harga atau "
                            "cicilan, susun alternatif "
                            "penawaran yang sesuai."
                        ),
                    )
                )

        leader_rows = [
            row
            for row in current
            if (
                row["tipe"] or "(Tidak tercatat)"
            ) == leader
        ]

        color_values = counts(
            leader_rows,
            "warna",
        )

        if color_values:
            color, color_units = sorted(
                color_values.items(),
                key=lambda item: (-item[1], item[0]),
            )[0]

            other_units = leader_units - color_units

            insights.append(
                note(
                    "Komposisi warna tipe utama",
                    (
                        f"{leader}: {color} menyumbang "
                        f"{color_units} dari {leader_units} unit "
                        f"({color_units / leader_units * 100:.1f}%) "
                        f"pada {label(period)}."
                    ),
                    (
                        f"{color} memiliki porsi terbesar "
                        f"pada penjualan {leader}; "
                        f"{other_units} unit lainnya tersebar "
                        "pada label warna lain. Komposisi "
                        "ini dapat menjadi acuan awal "
                        "untuk materi penawaran tipe tersebut."
                    ),
                    (
                        f"Tampilkan {leader} warna {color} "
                        "sebagai salah satu pilihan utama "
                        "dalam materi penawaran. Tetap "
                        "tawarkan warna alternatif dan catat "
                        "pilihan calon pembeli yang belum "
                        "terpenuhi sebelum menentukan "
                        "penambahan unit per warna."
                    ),
                )
            )

        return insights

    @router.get("/api/showroom-overview")
    def overview(as_of: str | None = None):
        rows, periods = read()
        latest = max(periods)

        if as_of is None:
            year, month = map(
                int,
                latest.split("-"),
            )

            selected_date = date(
                year,
                month,
                calendar.monthrange(year, month)[1],
            )
        else:
            try:
                selected_date = date.fromisoformat(as_of)
            except ValueError:
                raise HTTPException(
                    status_code=422,
                    detail="Tanggal harus YYYY-MM-DD",
                )

        selected_period = selected_date.strftime("%Y-%m")

        if not (
            min(periods)
            <= selected_period
            <= "2027-12"
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Tanggal di luar rentang data "
                    "sampai Desember 2027"
                ),
            )

        eligible = [
            period
            for period in periods
            if period <= selected_period
        ]

        if not eligible:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Belum ada aktual final "
                    "sebelum tanggal tersebut"
                ),
            )

        actual_period = max(eligible)
        current = subset(rows, actual_period)
        previous = shift(actual_period, -1)

        missing_ar = sum(
            row["ar_kosong"]
            for row in current
        )

        signals = []
        by_type = counts(current, "tipe")

        if by_type:
            leading_type, leading_units = sorted(
                by_type.items(),
                key=lambda item: (-item[1], item[0]),
            )[0]

            signals.append(
                f"Tipe dengan kontribusi terbesar: "
                f"{leading_type}, {leading_units} "
                f"dari {total(current)} unit "
                f"pada {label(actual_period)}."
            )

        if previous in periods:
            signals.append(
                "Pergerakan bulanan: "
                f"{change(
                    total(current),
                    total(subset(rows, previous)),
                )} dibanding {label(previous)}."
            )

        previous_year = shift(
            actual_period,
            -12,
        )

        if previous_year in periods:
            signals.append(
                "Bulan yang sama tahun sebelumnya: "
                f"{change(
                    total(current),
                    total(subset(rows, previous_year)),
                )} dibanding {label(previous_year)}."
            )

        series = [
            {
                "periode": period,
                "unit": total(subset(rows, period)),
                "jenis": "aktual",
            }
            for period in eligible[-8:]
        ]

        # Jika bulan pilihan sudah memiliki aktual,
        # tampilkan prediksi satu bulan setelahnya.
        forecast_period = (
            selected_period
            if selected_period > actual_period
            else shift(actual_period, 1)
        )

        forecast_error = None

        # Cache hanya berlaku selama satu permintaan.
        # Prediksi yang sama tidak perlu dihitung dua kali.
        forecast_cache = {}

        def get_forecast(period):
            if period not in forecast_cache:
                forecast_cache[period] = forecast_fn(
                    period,
                    False,
                )

            return forecast_cache[period]

        next_period = shift(actual_period, 1)

        while (
            next_period <= forecast_period
            and next_period <= "2027-12"
        ):
            if next_period > last_train:
                try:
                    prediction = get_forecast(
                        next_period
                    )
                except Exception:
                    forecast_error = (
                        "Proyeksi belum dapat dimuat. "
                        "Data aktual tetap tersedia."
                    )
                    break

                series.append(
                    {
                        "periode": next_period,
                        "unit": prediction["total_prediksi_unit"],
                        "jenis": "prediksi",
                    }
                )

            next_period = shift(next_period, 1)

        projection = None

        if (
            last_train
            < forecast_period
            <= "2027-12"
        ):
            try:
                projection = get_forecast(
                    forecast_period
                )
            except Exception:
                forecast_error = (
                    "Proyeksi belum dapat dimuat. "
                    "Data aktual tetap tersedia."
                )

        message = (
            f"Data aktual terakhir untuk pilihan ini: "
            f"{label(actual_period)}. "
            "Bulan setelahnya merupakan prediksi."
            if actual_period != selected_period
            else (
                "Data aktual final: "
                f"{label(actual_period)}."
            )
        )

        return {
            "tanggal": selected_date.isoformat(),
            "periode_aktual": actual_period,
            "batas_awal": min(periods) + "-01",
            "unit": total(current),
            "ar": (
                None
                if missing_ar
                else sum(
                    row["ar"]
                    for row in current
                )
            ),
            "ar_kosong": missing_ar,
            "pesan": message,
            "tren": series,
            "sinyal": signals,
            "insights": actual_insights(
                rows,
                periods,
                actual_period,
            ),
            "rincian": [
                {
                    "tipe": unit_type,
                    "unit": units,
                }
                for unit_type, units in sorted(
                    by_type.items(),
                    key=lambda item: (-item[1], item[0]),
                )
            ],
            "proyeksi": projection,
            "proyeksi_error": forecast_error,
        }

    @router.get("/api/prediction-context")
    def prediction_context(
        period: str,
        tipe: str = "ALL",
    ):
        rows, periods = read()
        selected_type = tipe.strip().upper()

        if (
            selected_type != "ALL"
            and selected_type not in model_types
        ):
            raise HTTPException(
                status_code=422,
                detail="Tipe model tidak dikenal",
            )

        forecast = forecast_fn(
            period,
            False,
        )

        prediction = sum(
            row["prediksi_unit"]
            for row in forecast["hasil_per_tipe"]
            if (
                selected_type == "ALL"
                or row["tipe_mobil"] == selected_type
            )
        )

        actual_periods = sorted(
            item
            for item in periods
            if item < period
        )

        if not actual_periods:
            return {
                "insights": [],
                "catatan": "",
            }

        last_actual = actual_periods[-1]

        def units(month):
            return sum(
                row["unit"]
                for row in subset(rows, month)
                if (
                    model_type(row["tipe"]) in model_types
                    and (
                        selected_type == "ALL"
                        or model_type(row["tipe"])
                        == selected_type
                    )
                )
            )

        last_units = units(last_actual)
        difference = prediction - last_units

        if difference > 0:
            meaning = (
                f"Jika proyeksi tercapai, penjualan naik {difference} unit "
                "dibanding aktual terakhir."
            )

            action = (
                f"Cocokkan kebutuhan {prediction} unit dengan stok siap jual. "
                "Dahulukan calon pembeli yang sudah menentukan tipe."
            )
        elif difference < 0:
            meaning = (
                f"Proyeksi berada {abs(difference)} unit "
                "di bawah aktual terakhir."
            )

            action = (
                "Tinjau penawaran yang hampir selesai. "
                "Dahulukan transaksi yang tertahan karena stok atau pembiayaan."
            )
        else:
            meaning = (
                "Proyeksi menunjukkan volume yang setara dengan aktual terakhir."
            )

            action = (
                "Tindak lanjuti penawaran aktif dan pastikan unit tersedia "
                "sesuai jadwal penyerahan."
            )

        comparison = (
            f"Selisih {difference:+d} unit"
            if difference
            else "Jumlah unit sama"
        )
        if last_units and difference:
            percent = f"{difference / last_units:+.1%}".replace(".", ",")
            comparison += f" ({percent})"

        insights = [
            note(
                "Perbandingan Aktual Terakhir",
                (
                    f"Prediksi {label(period)}: "
                    f"{prediction} unit; aktual "
                    f"{label(last_actual)}: "
                    f"{last_units} unit. "
                    f"{comparison}."
                ),
                meaning,
                action,
            )
        ]

        recent = [
            shift(last_actual, -offset)
            for offset in range(2, -1, -1)
        ]

        if all(item in periods for item in recent):
            average = sum(
                units(item)
                for item in recent
            ) / 3

            gap = prediction - average

            relation = (
                "di atas"
                if gap > 0
                else "di bawah"
                if gap < 0
                else "sama dengan"
            )
            follow_up = (
                "Pantau penjualan tiap minggu. Prioritaskan prospek aktif "
                "untuk mendekati rata-rata tiga bulan."
                if gap < 0 else
                "Periksa kesiapan stok dan jadwal penyerahan tiap minggu "
                "agar target penjualan tetap tercapai."
            )
            average_text = f"{average:.1f}".replace(".", ",")

            insights.append(
                note(
                    "Pembanding Tiga Bulan",
                    (
                        f"Rata-rata aktual "
                        f"{label(recent[0])}–"
                        f"{label(last_actual)}: "
                        f"{average_text} unit; "
                        "hasil prediksi: "
                        f"{prediction} unit."
                    ),
                    (
                        f"Proyeksi {relation} rata-rata tiga bulan terakhir."
                    ),
                    follow_up,
                )
            )

        previous_year = shift(period, -12)

        if previous_year in periods:
            year_units = units(previous_year)
            gap = prediction - year_units

            if gap:
                direction = "lebih tinggi" if gap > 0 else "lebih rendah"
                relation = f"{direction} {abs(gap)} unit"
                if year_units:
                    percent = f"{gap / year_units:+.1%}".replace(".", ",")
                    relation += f" ({percent})"
            else:
                relation = "setara"

            insights.append(
                note(
                    "Bulan Sama Tahun Lalu",
                    (
                        f"Aktual {label(previous_year)}: "
                        f"{year_units} unit, dibanding "
                        f"prediksi {prediction} unit "
                        f"untuk {label(period)}."
                    ),
                    (
                        f"Proyeksi {relation} dibanding aktual tahun lalu."
                    ),
                    (
                        "Tinjau hasil promosi pada bulan pembanding. "
                        "Ulangi kegiatan yang tercatat membantu penjualan "
                        "dan masih relevan bagi calon pembeli saat ini."
                    ),
                )
            )

        recursive_months = forecast.get(
            "bulan_rekursif",
            [],
        )

        if recursive_months:
            insights.append(
                note(
                    "Proyeksi bertahap",
                    (
                        f"{len(recursive_months)} bulan "
                        "perantara menggunakan hasil "
                        "prediksi karena aktual final "
                        "belum tersedia."
                    ),
                    (
                        "Angka ini lebih sesuai untuk "
                        "arah perencanaan dibanding "
                        "keputusan pemesanan sekaligus "
                        "karena sebagian bulan sebelumnya "
                        "belum memiliki aktual."
                    ),
                    (
                        "Buat rencana pengadaan bertahap. "
                        "Saat aktual bulan berikutnya "
                        "tersedia, hitung ulang proyeksi "
                        "sebelum mengunci pemesanan "
                        "untuk bulan yang lebih jauh."
                    ),
                )
            )

        return {
            "aktual_terakhir": {"periode": last_actual, "unit": last_units},
            "insights": insights,
            "catatan": (
                "AYLA mencakup NEW AYLA; "
                "ROCKY mencakup NEW ROCKY "
                "pada pembanding kategori model."
            ),
        }

    return router
