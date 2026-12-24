# One Always Free Arm server that only your own internet address can reach.
# Upload this folder to Oracle's Resource Manager; see README.md.

terraform {
  required_version = ">= 1.3"
  required_providers {
    oci = {
      source  = "oracle/oci"
      version = ">= 6.0"
    }
  }
}

provider "oci" {
  region = var.region
}

data "oci_identity_availability_domains" "all" {
  compartment_id = var.tenancy_ocid
}

data "oci_core_images" "ubuntu" {
  compartment_id           = var.compartment_ocid
  operating_system         = "Canonical Ubuntu"
  operating_system_version = "24.04"
  shape                    = local.shape
  sort_by                  = "TIMECREATED"
  sort_order               = "DESC"
}

locals {
  shape   = "VM.Standard.A1.Flex"
  domains = data.oci_identity_availability_domains.all.availability_domains
}

# ---------------------------------------------------------------- network
resource "oci_core_vcn" "bot" {
  compartment_id = var.compartment_ocid
  cidr_blocks    = ["10.0.0.0/24"]
  display_name   = "discordbot"
  dns_label      = "discordbot"
}

resource "oci_core_internet_gateway" "bot" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.bot.id
  display_name   = "discordbot"
}

resource "oci_core_route_table" "bot" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.bot.id
  display_name   = "discordbot"

  route_rules {
    destination       = "0.0.0.0/0"
    network_entity_id = oci_core_internet_gateway.bot.id
  }
}

# Replaces Oracle's default list, which would open SSH to the whole internet.
resource "oci_core_security_list" "bot" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.bot.id
  display_name   = "discordbot"

  ingress_security_rules {
    description = "SSH, from the owner's address only"
    protocol    = "6"
    source      = "${trimspace(var.my_ip)}/32"
    tcp_options {
      min = 22
      max = 22
    }
  }

  egress_security_rules {
    description = "HTTPS: Discord, AI providers, GitHub, updates"
    protocol    = "6"
    destination = "0.0.0.0/0"
    tcp_options {
      min = 443
      max = 443
    }
  }

  egress_security_rules {
    description = "HTTP: Ubuntu's signed package archives"
    protocol    = "6"
    destination = "0.0.0.0/0"
    tcp_options {
      min = 80
      max = 80
    }
  }
}

resource "oci_core_subnet" "bot" {
  compartment_id    = var.compartment_ocid
  vcn_id            = oci_core_vcn.bot.id
  cidr_block        = "10.0.0.0/28"
  display_name      = "discordbot"
  dns_label         = "bot"
  route_table_id    = oci_core_route_table.bot.id
  security_list_ids = [oci_core_security_list.bot.id]
}

# ----------------------------------------------------------------- server
resource "oci_core_instance" "bot" {
  compartment_id      = var.compartment_ocid
  availability_domain = local.domains[min(var.availability_domain_number, length(local.domains)) - 1].name
  display_name        = "discordbot"
  shape               = local.shape

  # Free allowance: 2 cores and 12 GB. The bot needs about 1 GB. Oracle may take back
  # Arm servers that stay under 20% of CPU, network AND memory, so a server sized to
  # the bot is safer than the largest one.
  shape_config {
    ocpus         = 1
    memory_in_gbs = 4
  }

  source_details {
    source_type             = "image"
    source_id               = data.oci_core_images.ubuntu.images[0].id
    boot_volume_size_in_gbs = 50 # of the 200 GB that are free
  }

  create_vnic_details {
    subnet_id        = oci_core_subnet.bot.id
    assign_public_ip = true
  }

  instance_options {
    are_legacy_imds_endpoints_disabled = true
  }

  metadata = {
    ssh_authorized_keys = trimspace(var.ssh_public_key)
    # Windows line endings, if the upload added any, would stop the server's first start.
    user_data = base64encode(replace(templatefile("${path.module}/cloud-init.yaml", {
      bot_version = var.bot_version
    }), "\r\n", "\n"))
  }

  lifecycle {
    # Otherwise a newer Ubuntu image or an edited setting would delete and rebuild the server.
    ignore_changes = [source_details, metadata, availability_domain]
  }
}

# ---------------------------------------------------------------- backups
# Whole-disk backups, keys included, that survive losing the server. Keeping them
# three weeks stays below the five that are free.
resource "oci_core_volume_backup_policy" "weekly" {
  compartment_id = var.compartment_ocid
  display_name   = "discordbot-weekly"

  schedules {
    backup_type       = "INCREMENTAL"
    period            = "ONE_WEEK"
    day_of_week       = "SUNDAY"
    hour_of_day       = 5
    offset_type       = "STRUCTURED"
    retention_seconds = 21 * 24 * 60 * 60
    time_zone         = "UTC"
  }
}

resource "oci_core_volume_backup_policy_assignment" "boot" {
  asset_id  = oci_core_instance.bot.boot_volume_id
  policy_id = oci_core_volume_backup_policy.weekly.id
}

output "server_ip" {
  description = "Use it on your PC: server.bat connect <this address>"
  value       = oci_core_instance.bot.public_ip
}
