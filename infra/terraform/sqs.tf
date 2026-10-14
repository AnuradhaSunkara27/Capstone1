# ==============================================================================
# Amazon SQS Primary Task Queue and Dead-Letter Queue (DLQ)
# ==============================================================================

# Dead-Letter Queue
resource "aws_sqs_queue" "ingestion_dlq" {
  name                      = "${var.project_name}-ingestion-dlq"
  message_retention_seconds = 1209600 # 14 days retention for inspection
  kms_master_key_id         = "alias/aws/sqs"
}

# Primary Queue with Redrive Policy
resource "aws_sqs_queue" "ingestion_queue" {
  name                       = "${var.project_name}-ingestion-queue"
  visibility_timeout_seconds = 60 # Matches worker visibility lock
  message_retention_seconds  = 345600 # 4 days
  kms_master_key_id          = "alias/aws/sqs"

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.ingestion_dlq.arn
    maxReceiveCount     = 3
  })
}

# Allow main queue to route to DLQ
resource "aws_sqs_queue_redrive_allow_policy" "dlq_allow_policy" {
  queue_url = aws_sqs_queue.ingestion_dlq.id

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.ingestion_queue.arn]
  })
}
