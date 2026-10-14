variable "aws_region" {
  description = "AWS deployment region"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Target deployment environment (development, staging, production)"
  type        = string
  default     = "production"
}

variable "project_name" {
  description = "Project identifier for resource naming and tagging"
  type        = string
  default     = "rag-platform"
}

variable "api_cpu" {
  description = "Fargate CPU units for API container (256, 512, 1024, 2048)"
  type        = number
  default     = 512
}

variable "api_memory" {
  description = "Fargate Memory (MB) for API container (1024, 2048, 4096)"
  type        = number
  default     = 1024
}

variable "worker_cpu" {
  description = "Fargate CPU units for Ingestion Worker container"
  type        = number
  default     = 1024
}

variable "worker_memory" {
  description = "Fargate Memory (MB) for Ingestion Worker container"
  type        = number
  default     = 2048
}

variable "worker_desired_count" {
  description = "Desired number of worker task instances"
  type        = number
  default     = 2
}

variable "worker_max_count" {
  description = "Maximum number of autoscaled worker instances"
  type        = number
  default     = 10
}

variable "api_image" {
  description = "ECR Image URI for the FastAPI API service"
  type        = string
  default     = "123456789012.dkr.ecr.us-east-1.amazonaws.com/rag-api:latest"
}

variable "worker_image" {
  description = "ECR Image URI for the Ingestion Worker service"
  type        = string
  default     = "123456789012.dkr.ecr.us-east-1.amazonaws.com/rag-worker:latest"
}
