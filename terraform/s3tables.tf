resource "aws_s3tables_table_bucket" "this" {
  name = var.table_bucket_name
}

# 移行先テーブルは移行ジョブが作成するため、Terraform では管理しない
resource "aws_s3tables_namespace" "this" {
  namespace        = var.namespace
  table_bucket_arn = aws_s3tables_table_bucket.this.arn
}
