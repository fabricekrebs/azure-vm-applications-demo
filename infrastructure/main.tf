data "azurerm_client_config" "current" {}

resource "azurerm_resource_group" "demo" {
  count    = var.create_resource_group ? 1 : 0
  name     = var.resource_group_name
  location = var.location
  tags     = local.tags

  lifecycle {
    ignore_changes = [tags["SecurityControl"]]
  }
}

data "azurerm_resource_group" "existing" {
  count = var.create_resource_group ? 0 : 1
  name  = var.resource_group_name
}

locals {
  resource_group_id   = var.create_resource_group ? azurerm_resource_group.demo[0].id : data.azurerm_resource_group.existing[0].id
  resource_group_name = var.create_resource_group ? azurerm_resource_group.demo[0].name : data.azurerm_resource_group.existing[0].name
  tags = {
    managed-by        = "github"
    source-repository = var.github_repository
    environment       = var.environment
    demo-catalog      = var.gallery_name
  }
}

resource "random_string" "storage" {
  length  = 12
  upper   = false
  special = false
}

resource "azurerm_storage_account" "staging" {
  name                            = coalesce(var.storage_account_name, "stvmapps${random_string.storage.result}")
  resource_group_name             = local.resource_group_name
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  public_network_access           = var.storage_public_network_access ? "Enabled" : "Disabled"
  tags                            = local.tags
  blob_properties {
    versioning_enabled = true
    delete_retention_policy {
      days = 7
    }
    container_delete_retention_policy {
      days = 7
    }
  }
}

resource "azurerm_storage_container" "packages" {
  name                  = var.container_name
  storage_account_id    = azurerm_storage_account.staging.id
  container_access_type = "private"
  metadata              = { demo_catalog = var.gallery_name }
}

resource "azurerm_storage_container" "layouts" {
  name                  = "vm-app-layouts"
  storage_account_id    = azurerm_storage_account.staging.id
  container_access_type = "private"
  metadata              = { demo_catalog = var.gallery_name }
}

resource "azurerm_log_analytics_workspace" "demo" {
  name                = var.log_analytics_workspace_name
  resource_group_name = local.resource_group_name
  location            = var.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

resource "azurerm_user_assigned_identity" "ingestion" {
  name                = "${var.gallery_name}-ingestion"
  resource_group_name = local.resource_group_name
  location            = var.location
  tags                = local.tags
}

# AzureRM 5.16 gallery does not expose identity. AzAPI exclusively owns this gallery.
resource "azapi_resource" "gallery" {
  type      = "Microsoft.Compute/galleries@2025-12-03"
  name      = var.gallery_name
  parent_id = local.resource_group_id
  location  = var.location
  tags      = local.tags
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.ingestion.id]
  }
  body = {
    properties = { description = "GitHub-governed Windows application artifacts" }
  }
  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_role_assignment" "ingestion" {
  scope = azurerm_storage_account.staging.id
  # Microsoft's gallery-ingestion guidance currently specifies Contributor.
  # Reader-only ingestion must be separately validated before reducing this role.
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.ingestion.principal_id
}

resource "azurerm_user_assigned_identity" "publisher" {
  name                = "${var.gallery_name}-publisher"
  resource_group_name = local.resource_group_name
  location            = var.location
  tags                = local.tags
}

resource "azurerm_federated_identity_credential" "publisher" {
  name                      = "github-publication"
  user_assigned_identity_id = azurerm_user_assigned_identity.publisher.id
  issuer                    = "https://token.actions.githubusercontent.com"
  subject                   = "${var.github_oidc_subject_prefix}:environment:${var.publication_environment}"
  audience                  = ["api://AzureADTokenExchange"]
}

resource "azurerm_role_definition" "publisher" {
  name        = "${var.gallery_name}-application-publisher"
  scope       = local.resource_group_id
  description = "Read gallery; create/read application definitions and versions; no gallery, VM or delete permission."
  permissions {
    actions = [
      "Microsoft.Compute/galleries/read",
      "Microsoft.Compute/galleries/applications/read",
      "Microsoft.Compute/galleries/applications/write",
      "Microsoft.Compute/galleries/applications/versions/read",
      "Microsoft.Compute/galleries/applications/versions/write"
    ]
  }
  assignable_scopes = [local.resource_group_id]
}

resource "azurerm_role_assignment" "publisher_gallery" {
  scope              = azapi_resource.gallery.id
  role_definition_id = azurerm_role_definition.publisher.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.publisher.principal_id
}

resource "azurerm_role_assignment" "publisher_blobs" {
  scope                = azurerm_storage_container.packages.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.publisher.principal_id
}

resource "azurerm_role_assignment" "publisher_layouts" {
  scope                = azurerm_storage_container.layouts.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.publisher.principal_id
}
