variable "subscription_id" {
  type        = string
  description = "Explicit target subscription; never inferred from an interactive login."
}

variable "location" {
  type    = string
  default = "swedencentral"
}

variable "resource_group_name" {
  type    = string
  default = "rg-vmapp-dev-swc-001-demo"
}

variable "create_resource_group" {
  type    = bool
  default = true
}

variable "gallery_name" {
  type    = string
  default = "acg_vmapps_demo"
  validation {
    condition     = can(regex("^[A-Za-z][A-Za-z0-9_]{2,79}$", var.gallery_name))
    error_message = "Use an Azure-compliant gallery name."
  }
}

variable "storage_account_name" {
  type        = string
  default     = null
  description = "Optional globally unique name; otherwise generated with a random suffix."
  validation {
    condition     = var.storage_account_name == null ? true : can(regex("^[a-z0-9]{3,24}$", var.storage_account_name))
    error_message = "Storage account names require 3-24 lowercase letters/digits."
  }
}

variable "container_name" {
  type    = string
  default = "vm-app-packages"
}

variable "log_analytics_workspace_name" {
  type        = string
  default     = "law-vmapp-dev-swc-001-demo"
  description = "Name of the dedicated Log Analytics workspace."
}

variable "environment" {
  type    = string
  default = "demo"
}

variable "github_repository" {
  type    = string
  default = "fabricekrebs/azure-vm-applications-demo"
  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "Use owner/repository, with exact GitHub casing for the OIDC subject."
  }
}

variable "publication_environment" {
  type    = string
  default = "publication"
}

variable "github_oidc_subject_prefix" {
  type        = string
  description = "Exact sub_claim_prefix returned by GitHub OIDC customization API, including immutable IDs when enabled."
  validation {
    condition     = startswith(var.github_oidc_subject_prefix, "repo:") && !strcontains(var.github_oidc_subject_prefix, ":environment:")
    error_message = "Supply the exact repo:... prefix, without an environment suffix."
  }
}

variable "storage_public_network_access" {
  type        = bool
  default     = true
  description = "Authenticated public endpoint for hosted runners. Disable only with a private-network runner."
}
