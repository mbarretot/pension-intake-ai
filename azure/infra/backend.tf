# Remote state + remote runs in the local Terrakube (OrbStack): platform/terrakube.
# Plans and applies are visible at https://terrakube.localhost
terraform {
  cloud {
    hostname     = "terrakube-api.localhost"
    organization = "architecture-projects"
    workspaces {
      name = "tramites-ia-azure"
    }
  }
}
