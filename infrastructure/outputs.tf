output "resource_group" {
  value = local.resource_group_name
}
output "gallery" {
  value = var.gallery_name
}
output "gallery_id" {
  value = azapi_resource.gallery.id
}
output "storage_account" {
  value = azurerm_storage_account.staging.name
}
output "container" {
  value = azurerm_storage_container.packages.name
}
output "location" {
  value = var.location
}
output "azure_client_id" {
  value = azurerm_user_assigned_identity.publisher.client_id
}
output "azure_tenant_id" {
  value = data.azurerm_client_config.current.tenant_id
}
output "azure_subscription_id" {
  value = var.subscription_id
}
output "ingestion_identity_id" {
  value = azurerm_user_assigned_identity.ingestion.id
}
output "publication_oidc_subject" {
  value = azurerm_federated_identity_credential.publisher.subject
}
output "github_variables" {
  value = {
    AZURE_CLIENT_ID            = azurerm_user_assigned_identity.publisher.client_id
    AZURE_TENANT_ID            = data.azurerm_client_config.current.tenant_id
    AZURE_SUBSCRIPTION_ID      = var.subscription_id
    AZURE_RESOURCE_GROUP       = local.resource_group_name
    AZURE_GALLERY              = var.gallery_name
    AZURE_STORAGE_ACCOUNT      = azurerm_storage_account.staging.name
    AZURE_CONTAINER            = azurerm_storage_container.packages.name
    AZURE_LOCATION             = var.location
    INGESTION_IDENTITY_ID      = azurerm_user_assigned_identity.ingestion.id
    AZURE_LAYOUT_CONTAINER     = azurerm_storage_container.layouts.name
    AZURE_LAYOUT_CONTAINER_URL = "${trimsuffix(azurerm_storage_account.staging.primary_blob_endpoint, "/")}/${azurerm_storage_container.layouts.name}"
  }
}

output "layout_container_id" {
  description = "Scope for the Storage Blob Data Reader assignment on each authorized VM identity."
  value       = azurerm_storage_container.layouts.id
}

output "log_analytics_workspace_id" {
  description = "Azure resource ID of the dedicated Log Analytics workspace."
  value       = azurerm_log_analytics_workspace.demo.id
}
