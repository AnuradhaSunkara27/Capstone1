# ==============================================================================
# CloudWatch Log Groups for API and Worker Observability
# ==============================================================================

resource "aws_cloudwatch_log_group" "api_logs" {
  name              = "/ecs/${var.project_name}-api-${var.environment}"
  retention_in_days = 30
}

resource "aws_cloudwatch_log_group" "worker_logs" {
  name              = "/ecs/${var.project_name}-worker-${var.environment}"
  retention_in_days = 30
}

# Metric Filter for Worker Failures
resource "aws_cloudwatch_log_metric_filter" "worker_failure_filter" {
  name           = "IngestionWorkerFailures"
  pattern        = "[time, level = *ERROR*, ...]"
  log_group_name = aws_cloudwatch_log_group.worker_logs.name

  metric_transformation {
    name      = "WorkerFailureCount"
    namespace = "RAGPlatform/Worker"
    value     = "1"
  }
}
