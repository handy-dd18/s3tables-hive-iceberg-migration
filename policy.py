"""記事1: 不整合ファイルの事前レビューと移行ポリシー"""
import argparse
import random

import pyarrow as pa

import common
from datagen import SCHEMA, make_rows, write

SOURCE = "orders_dirty"
FAIL_TABLE = "orders_dirty_fail"
RELAXED_TABLE = "orders_dirty_relaxed"


def generate(out):
    random.seed(0)
    dt = "2026-11-01"
    part = out / f"dt={dt}"
    for i in range(5):
        write(part / f"part-{i:03d}.parquet", make_rows(1 + i * 500, 500, dt))

    rows = make_rows(2501, 500, dt)
    rows["audit"] = ["batch-x"] * 500
    write(part / "extra_column.parquet", rows, SCHEMA.append(pa.field("audit", pa.string())))

    write(part / "type_mismatch.parquet", make_rows(3001, 500, dt),
          SCHEMA.set(1, pa.field("customer_id", pa.int64())))


def setup(args):
    out = common.DATA_DIR / SOURCE
    generate(out)
    common.upload_dir(out, f"hive/{SOURCE}/")
    common.repair(SOURCE)
    common.query(f"SELECT count(*), count(customer_id), sum(amount) FROM {SOURCE}")


def review(args):
    common.start_migration(SOURCE, args.table, review=True)
    common.dest_query(f"SELECT count(*) FROM {args.table}")


def approve(args):
    table = common.approve_migration(args.migration_id)["name"]
    common.dest_query(f"SELECT count(*), min(order_id), max(order_id) FROM {table}")


# 事前レビューのサンプルに使われるファイルを変えるための操作
def touch_normal(args):
    """正常なファイルを同じキーに再アップロードして、更新日時を新しくする"""
    for f in sorted((common.DATA_DIR / SOURCE).rglob("part-*.parquet")):
        key = f"hive/{SOURCE}/{f.relative_to(common.DATA_DIR / SOURCE).as_posix()}"
        common.client("s3").upload_file(str(f), common.config()["source_bucket"], key)
        print(f"uploaded: {key}")


def touch_extra(args):
    """列を追加したファイルを同じキーに再アップロードして、更新日時を新しくする"""
    f = next((common.DATA_DIR / SOURCE).rglob("extra_column.parquet"))
    key = f"hive/{SOURCE}/{f.relative_to(common.DATA_DIR / SOURCE).as_posix()}"
    common.client("s3").upload_file(str(f), common.config()["source_bucket"], key)
    print(f"uploaded: {key}")


def relaxed(args):
    common.start_migration(SOURCE, RELAXED_TABLE, policies={
        "unmatchedSourceFieldsPolicy": "drop",
        "incompatibleValuesPolicy": "setNull",
    })
    common.dest_query(f"""
        SELECT CASE WHEN order_id <= 2500 THEN 'normal'
                    WHEN order_id <= 3000 THEN 'extra_column'
                    ELSE 'type_mismatch' END AS source_file,
               count(*) AS cnt,
               count(customer_id) AS non_null_customer_id
        FROM {RELAXED_TABLE}
        GROUP BY 1 ORDER BY 1""")
    common.dest_query(f"DESCRIBE {RELAXED_TABLE}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    for func in (setup, review, approve, relaxed, touch_normal, touch_extra):
        p = sub.add_parser(func.__name__.replace("_", "-"))
        p.set_defaults(func=func)
        if func is review:
            p.add_argument("--table", default=FAIL_TABLE)
        if func is approve:
            p.add_argument("migration_id")
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
