"""記事3: 指定したパーティションを Spark の rewrite_data_files で手動コンパクションする"""
import argparse
import os

from jdk4py import JAVA_HOME

os.environ["JAVA_HOME"] = str(JAVA_HOME)

from pyspark.sql import SparkSession  # noqa: E402

import common  # noqa: E402

PACKAGES = ",".join([
    "org.apache.iceberg:iceberg-spark-runtime-3.5_2.12:1.10.1",
    "org.apache.iceberg:iceberg-aws-bundle:1.10.1",  # AWS SDK
    "software.amazon.s3tables:s3-tables-catalog-for-iceberg-runtime:0.1.8",
])
CATALOG = "s3t"


def build_spark():
    conf = common.config()
    prefix = f"spark.sql.catalog.{CATALOG}"
    return (
        SparkSession.builder.master("local[2]").appName("compact")
        .config("spark.jars.packages", PACKAGES)
        .config("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
        .config(prefix, "org.apache.iceberg.spark.SparkCatalog")
        .config(f"{prefix}.catalog-impl", "software.amazon.s3tables.iceberg.S3TablesCatalog")
        .config(f"{prefix}.warehouse", conf["table_bucket_arn"])
        .config(f"{prefix}.client.region", conf["region"])
        .getOrCreate()
    )


def compact(spark, catalog, table, partition):
    return spark.sql(f"""
        CALL {catalog}.system.rewrite_data_files(
            table => '{table}',
            strategy => 'binpack',
            where => "dt = '{partition}'"
        )""")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table", default="orders_large")
    parser.add_argument("--partition", default="2026-11-04")
    args = parser.parse_args()
    spark = build_spark()
    spark.sparkContext.setLogLevel("WARN")
    table = f"{common.config()['namespace']}.{args.table}"
    print(f"{common.now()} start: {table} dt={args.partition}")
    compact(spark, CATALOG, table, args.partition).show(truncate=False)
    print(f"{common.now()} done")
    spark.stop()


if __name__ == "__main__":
    main()
