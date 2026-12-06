terraform {
  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "4.7.0"
    }
  }
}
provider "docker" {}
resource "docker_volume" "job_db_data" {
  name = "job-db-data"
}
resource "docker_network" "job_net" {
  name = "job-net"
}

