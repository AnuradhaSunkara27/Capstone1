# ==============================================================================
# DynamoDB Table for Ingestion State Machine
# ==============================================================================

resource "aws_dynamodb_table" "document_state" {
  name         = "rag_document_state"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "document_id"

  attribute {
    name = "document_id"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  attribute {
    name = "upload_timestamp"
    type = "S"
  }

  # Global Secondary Index for querying documents by status ordered by upload timestamp
  global_secondary_index {
    name            = "StatusIndex"
    hash_key        = "status"
    range_key       = "upload_timestamp"
    projection_type = "ALL"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }

  tags = {
    Name = "${var.project_name}-document-state"
  }
}
