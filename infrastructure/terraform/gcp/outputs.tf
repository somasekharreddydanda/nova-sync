output "cloud_run_url" {
  value = google_cloud_run_v2_service.nova_sync_api.uri
}
