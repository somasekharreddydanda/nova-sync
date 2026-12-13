terraform {
  required_version = ">= 1.6.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.35"
    }
  }
}

provider "google" {
  project = var.gcp_project
  region  = var.gcp_region
}

resource "google_service_account" "nova_sync_sa" {
  account_id   = "nova-sync-runner"
  display_name = "Nova Sync Cloud Run Service Account"
}

resource "google_cloud_run_v2_service" "nova_sync_api" {
  name     = "nova-sync-platform"
  location = var.gcp_region
  template {
    service_account = google_service_account.nova_sync_sa.email
    containers {
      image = "gcr.io/${var.gcp_project}/nova-sync:latest"
      ports {
        container_port = 8005
      }
    }
  }
}
