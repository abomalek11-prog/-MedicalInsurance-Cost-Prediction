variable "kubeconfig_path" {
  description = "Path to the kubeconfig file"
  type        = string
  default     = "~/.kube/config"
}

variable "kube_context" {
  description = "kubeconfig context to deploy into (e.g. kind-mlops)"
  type        = string
  default     = null
}

variable "namespace" {
  type    = string
  default = "insurance-mlops"
}

variable "image" {
  description = "Container image of the inference API"
  type        = string
  default     = "ghcr.io/abomalek11-prog/insurance-api:latest"
}

variable "image_pull_policy" {
  type    = string
  default = "IfNotPresent"
}

variable "replicas" {
  type    = number
  default = 2
  validation {
    condition     = var.replicas >= 1 && var.replicas <= 10
    error_message = "replicas must be between 1 and 10."
  }
}

variable "max_replicas" {
  type    = number
  default = 6
}

variable "cpu_target_utilization" {
  type    = number
  default = 70
}

variable "cors_origins" {
  type    = string
  default = "*"
}
