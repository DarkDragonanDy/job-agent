terraform {
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "4.7.0"
    }
  }
}

provider "docker" {}

variable "db_password" {
  type      = string
  sensitive = true
}

variable "anthropic_api_key" {
  description = "Leave empty to run with sample jobs"
  type        = string
  default     = ""
  sensitive   = true
}

resource "docker_volume" "job_db_data" {
  name = "job-db-data"
}

resource "docker_network" "job_net" {
  name = "job-net"
}

resource "docker_image" "postgres" {
  name         = "postgres:16"
  keep_locally = true
}

resource "docker_container" "postgres" {
  image = docker_image.postgres.image_id
  name  = "db"

  env = [
    "POSTGRES_USER=jobagent",
    "POSTGRES_PASSWORD=${var.db_password}",
    "POSTGRES_DB=jobagent",
  ]

  networks_advanced {
    name = docker_network.job_net.name
  }

  volumes {
    volume_name    = docker_volume.job_db_data.name
    container_path = "/var/lib/postgresql/data"
  }
}

locals {
  app_dir = "${path.module}/../app"

  app_files = concat(
    tolist(fileset(local.app_dir, "**/*.{py,html,json,txt}")),
    ["Dockerfile"]
  )

  # rebuild the image whenever any source file changes
  app_hash = sha1(join("", [for f in sort(local.app_files) : filesha1("${local.app_dir}/${f}")]))
}

resource "docker_image" "app" {
  name         = "job-agent:${substr(local.app_hash, 0, 12)}"
  keep_locally = true

  build {
    context = local.app_dir
  }

  triggers = {
    app_hash = local.app_hash
  }
}

resource "docker_container" "app" {
  image = docker_image.app.image_id
  name  = "app"

  env = [
    "DATABASE_URL=postgresql://jobagent:${var.db_password}@${docker_container.postgres.name}:5432/jobagent",
    "ANTHROPIC_API_KEY=${var.anthropic_api_key}",
  ]

  ports {
    internal = 5000
    external = 8080
    ip       = "127.0.0.1"
  }

  networks_advanced {
    name = docker_network.job_net.name
  }

  volumes {
    host_path      = abspath("${path.module}/../config")
    container_path = "/config"
    read_only      = true
  }
}
