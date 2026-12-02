terraform {
  required_version = ">= 1.6"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.10" }
    archive = { source = "hashicorp/archive", version = "~> 2.7" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

# use_floci = true points every service at the local Floci emulator.
provider "aws" {
  region                      = var.region
  access_key                  = var.use_floci ? "test" : null
  secret_key                  = var.use_floci ? "test" : null
  skip_credentials_validation = var.use_floci
  skip_requesting_account_id  = var.use_floci
  skip_metadata_api_check     = var.use_floci
  s3_use_path_style           = var.use_floci

  endpoints {
    apigatewayv2   = local.ep
    cloudwatchlogs = local.ep
    cognitoidp     = local.ep
    dynamodb       = local.ep
    events         = local.ep
    iam            = local.ep
    lambda         = local.ep
    s3             = local.ep
    sns            = local.ep
    sqs            = local.ep
    sts            = local.ep
  }

  default_tags {
    tags = { project = "01-tramites-ia", env = "lab", owner = "architecture-projects" }
  }
}

locals {
  ep = var.use_floci ? var.floci_endpoint : null
}
