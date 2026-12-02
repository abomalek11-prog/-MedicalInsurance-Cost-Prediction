# Infrastructure as code for the inference service on any Kubernetes cluster.
# CI applies this to a throwaway kind cluster and smoke-tests the result.

locals {
  app    = "insurance-api"
  labels = { app = local.app, "app.kubernetes.io/managed-by" = "terraform" }
}

resource "kubernetes_namespace_v1" "this" {
  metadata {
    name   = var.namespace
    labels = { "app.kubernetes.io/managed-by" = "terraform" }
  }
}

resource "kubernetes_config_map_v1" "api" {
  metadata {
    name      = "${local.app}-config"
    namespace = kubernetes_namespace_v1.this.metadata[0].name
  }
  data = {
    LOG_LEVEL    = "INFO"
    CORS_ORIGINS = var.cors_origins
  }
}

resource "kubernetes_deployment_v1" "api" {
  metadata {
    name      = local.app
    namespace = kubernetes_namespace_v1.this.metadata[0].name
    labels    = local.labels
  }

  spec {
    replicas               = var.replicas
    revision_history_limit = 5

    selector {
      match_labels = { app = local.app }
    }

    strategy {
      type = "RollingUpdate"
      rolling_update {
        max_unavailable = "0" # zero-downtime model rollouts
        max_surge       = "1"
      }
    }

    template {
      metadata {
        labels = local.labels

        # checksum/config rolls the pods whenever the ConfigMap changes
        annotations = {
          "prometheus.io/scrape" = "true"
          "prometheus.io/port"   = "8000"
          "prometheus.io/path"   = "/metrics"
          "checksum/config"      = sha256(jsonencode(kubernetes_config_map_v1.api.data))
        }
      }

      spec {
        security_context {
          run_as_non_root = true
          run_as_user     = 10001
        }

        container {
          name              = "api"
          image             = var.image
          image_pull_policy = var.image_pull_policy

          port {
            name           = "http"
            container_port = 8000
          }

          env_from {
            config_map_ref {
              name = kubernetes_config_map_v1.api.metadata[0].name
            }
          }

          resources {
            requests = { cpu = "100m", memory = "192Mi" }
            limits   = { cpu = "500m", memory = "512Mi" }
          }

          readiness_probe {
            http_get {
              path = "/ready"
              port = "http"
            }
            initial_delay_seconds = 3
            period_seconds        = 5
          }

          liveness_probe {
            http_get {
              path = "/health"
              port = "http"
            }
            initial_delay_seconds = 10
            period_seconds        = 15
          }

          security_context {
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
            }
          }

          volume_mount {
            name       = "logs"
            mount_path = "/app/logs"
          }
        }

        volume {
          name = "logs"
          empty_dir {}
        }
      }
    }
  }

  wait_for_rollout = true

  timeouts {
    create = "5m"
    update = "5m"
  }
}

resource "kubernetes_service_v1" "api" {
  metadata {
    name      = local.app
    namespace = kubernetes_namespace_v1.this.metadata[0].name
    labels    = local.labels
  }
  spec {
    selector = { app = local.app }
    port {
      name        = "http"
      port        = 80
      target_port = "http"
    }
  }
}

resource "kubernetes_horizontal_pod_autoscaler_v2" "api" {
  metadata {
    name      = local.app
    namespace = kubernetes_namespace_v1.this.metadata[0].name
  }
  spec {
    min_replicas = var.replicas
    max_replicas = var.max_replicas

    scale_target_ref {
      api_version = "apps/v1"
      kind        = "Deployment"
      name        = kubernetes_deployment_v1.api.metadata[0].name
    }

    metric {
      type = "Resource"
      resource {
        name = "cpu"
        target {
          type                = "Utilization"
          average_utilization = var.cpu_target_utilization
        }
      }
    }
  }
}
