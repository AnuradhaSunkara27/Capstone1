output "s3_bucket_name" {
  description = "Name of the created S3 documents bucket"
  value       = aws_s3_bucket.documents.id
}

output "dynamodb_table_name" {
  description = "Name of the DynamoDB state store table"
  value       = aws_dynamodb_table.document_state.id
}

output "sqs_queue_url" {
  description = "URL of the primary SQS ingestion queue"
  value       = aws_sqs_queue.ingestion_queue.id
}

output "sqs_dlq_url" {
  description = "URL of the SQS Dead-Letter Queue (DLQ)"
  value       = aws_sqs_queue.ingestion_dlq.id
}

output "ecs_cluster_name" {
  description = "Name of the ECS cluster"
  value       = aws_ecs_cluster.main.name
}

output "alb_dns_name" {
  description = "Public DNS name of the Application Load Balancer"
  value       = aws_lb.api_alb.dns_name
}
