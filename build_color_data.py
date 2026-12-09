import argparse
import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook


BASE = Path(__file__).resolve().parent

SOURCES = [
    {
        "filename": "Data TA Fio 2018 sd 2021.xlsx",
        "sheet": "Data Olah",
        "branch": "D540",
        "first": date(2018, 1, 1),
        "last": date(2021, 12, 31),
    },
    {
        "filename": "Data TA Fio 2022 sd 2023.xlsx",
        "sheet": "Data Olah",
        "branch": "D540",
        "first": date(2022, 1, 1),
        "last": date(2023, 12, 31),
    },
    {
        "filename": "DO 2024 SD 2025 FIO TA.xlsx",
        "sheet": "Data Olah",
        "branch": "D540",
        "first": date(2024, 1, 1),
        "last": date(2025, 12, 31),
    },
    {
        "filename": (
            "Data Penjualan Unit 3 Bulan Terakhir "
            "Jan - Mar 26.xlsx"
        ),
        "sheet": "Data Ori",
        "branch": "A",
        "first": date(2026, 1, 1),
        "last": date(2026, 3, 31),
    },
]

REQUIRED_COLUMNS = [
    "Cabang",
    "No. Faktur",
    "Tgl.Faktur",
    "Tipe Unit",
    "Color Description",
]


def text(value):
    if value is None:
        return ""

    # Hanya membuang spasi di awal/akhir.
    # Ejaan, huruf besar-kecil, dan akhiran DSO dipertahankan.
    return str(value).strip()


def build(input_dir, output_file):
    counts = Counter()
    invoices = {}

    duplicate_rows = 0
    non_transaction_rows = 0
    missing_color_units = 0
    missing_type_units = 0

    for source in SOURCES:
        path = input_dir / source["filename"]

        if not path.is_file():
            raise FileNotFoundError(
                f"File sumber belum tersedia: {path.name}"
            )

        workbook = load_workbook(
            path,
            read_only=True,
            data_only=True,
        )

        try:
            sheet = workbook[source["sheet"]]
            iterator = sheet.iter_rows(values_only=True)

            header = [
                text(value)
                for value in next(iterator)
            ]

            missing_columns = [
                column
                for column in REQUIRED_COLUMNS
                if column not in header
            ]

            if missing_columns:
                raise ValueError(
                    f"{path.name}: kolom tidak tersedia: "
                    f"{', '.join(missing_columns)}"
                )

            indexes = {
                column: header.index(column)
                for column in REQUIRED_COLUMNS
            }

            for row_number, row in enumerate(iterator, start=2):
                def value(column):
                    return row[indexes[column]]

                if text(value("Cabang")) != source["branch"]:
                    continue

                invoice = text(value("No. Faktur"))
                invoice_date = value("Tgl.Faktur")
                unit_type = text(value("Tipe Unit"))
                color = text(value("Color Description"))

                # Baris ringkasan, bukan transaksi.
                if (
                    not invoice
                    and not invoice_date
                    and not unit_type
                    and not color
                ):
                    non_transaction_rows += 1
                    continue

                if not invoice:
                    raise ValueError(
                        f"{path.name}, baris {row_number}: "
                        "transaksi tidak memiliki nomor faktur."
                    )

                if isinstance(invoice_date, datetime):
                    invoice_date = invoice_date.date()
                elif not isinstance(invoice_date, date):
                    raise ValueError(
                        f"{path.name}, baris {row_number}: "
                        "tanggal faktur kosong atau tidak valid."
                    )

                if not (
                    source["first"]
                    <= invoice_date
                    <= source["last"]
                ):
                    raise ValueError(
                        f"{path.name}, baris {row_number}: "
                        "tanggal di luar periode sumber."
                    )

                # Faktur hanya disimpan sementara di memori.
                # Tidak ditulis ke berkas agregat.
                signature = (
                    invoice_date.isoformat(),
                    unit_type,
                    color,
                )

                if invoice in invoices:
                    if invoices[invoice] != signature:
                        raise ValueError(
                            f"{path.name}, baris {row_number}: "
                            "faktur berulang memiliki data berbeda. "
                            "Periksa sumber sebelum melanjutkan."
                        )

                    duplicate_rows += 1
                    continue

                invoices[invoice] = signature

                if not color:
                    missing_color_units += 1

                if not unit_type:
                    missing_type_units += 1

                counts[
                    (
                        invoice_date.year,
                        unit_type or None,
                        color or None,
                    )
                ] += 1
        finally:
            workbook.close()

    aggregate_rows = [
        {
            "tahun": year,
            "tipe": unit_type,
            "warna": color,
            "unit": units,
        }
        for (year, unit_type, color), units in sorted(
            counts.items(),
            key=lambda item: (
                item[0][0],
                item[0][1] or "",
                item[0][2] or "",
            ),
        )
    ]

    payload = {
        "schema_version": 1,
        "scope": "D540 / A",
        "rows": aggregate_rows,
    }

    output_file.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_file = output_file.with_suffix(".tmp")

    temporary_file.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    temporary_file.replace(output_file)

    # Ringkasan tanpa identitas transaksi.
    print(
        json.dumps(
            {
                "total_unit": sum(counts.values()),
                "duplikat_identik_dilewati": duplicate_rows,
                "baris_nontransaksi_dilewati": non_transaction_rows,
                "unit_tanpa_warna": missing_color_units,
                "unit_tanpa_tipe": missing_type_units,
                "output": str(output_file),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--input-dir",
        type=Path,
        default=BASE / "data" / "sumber_warna",
    )

    args = parser.parse_args()

    build(
        input_dir=args.input_dir,
        output_file=BASE / "data" / "analisis_warna.json",
    )