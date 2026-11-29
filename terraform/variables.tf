variable "region" {
  type    = string
  default = "ap-northeast-1"
}

variable "table_bucket_name" {
  type    = string
  default = "hive-mig-dest"
}

variable "namespace" {
  type    = string
  default = "analytics"
}

variable "glue_database_name" {
  type    = string
  default = "hive_mig_db"
}

variable "role_name" {
  type    = string
  default = "S3TablesMigrationRole"
}
