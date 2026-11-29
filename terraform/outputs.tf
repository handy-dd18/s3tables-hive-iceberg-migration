output "config" {
  description = "Python スクリプトが読み込む設定"
  value = {
    region           = var.region
    account_id       = local.account_id
    source_bucket    = aws_s3_bucket.this["source"].bucket
    report_bucket    = aws_s3_bucket.this["report"].bucket
    workgroup        = aws_athena_workgroup.this.name
    glue_database    = aws_glue_catalog_database.this.name
    table_bucket     = aws_s3tables_table_bucket.this.name
    table_bucket_arn = aws_s3tables_table_bucket.this.arn
    namespace        = aws_s3tables_namespace.this.namespace
    role_arn         = aws_iam_role.migration.arn
  }
}
