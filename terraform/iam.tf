data "aws_iam_policy_document" "assume_role" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["migration.s3tables.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [aws_s3tables_table_bucket.this.arn]
    }
  }
}

data "aws_iam_policy_document" "migration" {
  statement {
    sid     = "ReadSourceTableMetadata"
    actions = ["glue:GetTable", "glue:GetPartitions", "glue:GetColumnStatisticsForPartition"]
    resources = [
      "arn:aws:glue:${var.region}:${local.account_id}:catalog",
      aws_glue_catalog_database.this.arn,
      "arn:aws:glue:${var.region}:${local.account_id}:table/${var.glue_database_name}/*",
    ]
  }

  statement {
    sid       = "ListSourceBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.this["source"].arn]
  }

  statement {
    sid       = "ReadSourceObjects"
    actions   = ["s3:GetObject", "s3:GetObjectVersion"]
    resources = ["${aws_s3_bucket.this["source"].arn}/hive/*"]
  }

  statement {
    sid       = "WriteReports"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.this["report"].arn}/migration-reports/*"]
  }

  statement {
    sid = "CreateDestinationTable"
    actions = [
      "s3tables:CreateTable",
      "s3tables:TagResource",
      "s3tables:PutTableEncryption",
      "s3tables:PutTableStorageClass",
    ]
    resources = [aws_s3tables_table_bucket.this.arn]
  }

  statement {
    sid = "WriteDestinationTable"
    actions = [
      "s3tables:GetTable",
      "s3tables:GetTableMetadataLocation",
      "s3tables:UpdateTableMetadataLocation",
      "s3tables:GetTableData",
      "s3tables:PutTableData",
      "s3tables:PutTableMaintenanceConfiguration",
    ]
    resources = ["${aws_s3tables_table_bucket.this.arn}/table/*"]
  }
}

resource "aws_iam_role" "migration" {
  name               = var.role_name
  assume_role_policy = data.aws_iam_policy_document.assume_role.json
}

resource "aws_iam_role_policy" "migration" {
  name   = "S3TablesMigrationPolicy"
  role   = aws_iam_role.migration.id
  policy = data.aws_iam_policy_document.migration.json
}
