output "namespace" {
  value = kubernetes_namespace_v1.this.metadata[0].name
}

output "service_name" {
  value = kubernetes_service_v1.api.metadata[0].name
}

output "image" {
  value = var.image
}

output "port_forward_command" {
  value = "kubectl -n ${kubernetes_namespace_v1.this.metadata[0].name} port-forward svc/${kubernetes_service_v1.api.metadata[0].name} 8000:80"
}
