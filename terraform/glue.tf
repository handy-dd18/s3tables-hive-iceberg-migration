locals {
  hive_tables = toset(["orders_dirty", "orders", "orders_large"])

  columns = [
    { name = "order_id", type = "bigint" },
    { name = "customer_id", type = "int" },
    { name = "amount", type = "double" },
    { name = "status", type = "string" },
    { name = "ordered_at", type = "timestamp" },
  ]
}

resource "aws_glue_catalog_database" "this" {
  name = var.glue_database_name
}

resource "aws_glue_catalog_table" "hive" {
  for_each = local.hive_tables

  name          = each.value
  database_name = aws_glue_catalog_database.this.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    EXTERNAL = "TRUE"
  }

  partition_keys {
    name = "dt"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.this["source"].bucket}/hive/${each.value}/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
    }

    dynamic "columns" {
      for_each = local.columns

      content {
        name = columns.value.name
        type = columns.value.type
      }
    }
  }
}
