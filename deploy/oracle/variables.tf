variable "tenancy_ocid" {
  description = "Filled in by Oracle."
  type        = string
}

variable "compartment_ocid" {
  description = "Filled in by Oracle."
  type        = string
}

variable "region" {
  description = "Your home region. Filled in by Oracle; free servers exist only there."
  type        = string
}

variable "ssh_public_key" {
  description = "The line printed by 'server.bat new-key'. It starts with ssh-ed25519."
  type        = string

  validation {
    condition     = can(regex("^(ssh-ed25519|ecdsa-sha2-nistp256|ssh-rsa) \\S+", trimspace(var.ssh_public_key)))
    error_message = "Paste the PUBLIC key: one line that starts with ssh-ed25519."
  }
}

variable "my_ip" {
  description = "Your home internet address (IPv4). Only this address can reach the server at all."
  type        = string

  validation {
    condition     = can(cidrhost("${trimspace(var.my_ip)}/32", 0)) && !startswith(trimspace(var.my_ip), "0.")
    error_message = "Enter one IPv4 address, like 203.0.113.7, without a slash."
  }
}

variable "availability_domain_number" {
  description = "If Oracle answers 'Out of host capacity', try 2 or 3 (some regions only have 1)."
  type        = number
  default     = 1

  validation {
    condition     = contains([1, 2, 3], var.availability_domain_number)
    error_message = "Enter 1, 2 or 3."
  }
}

variable "bot_version" {
  description = "Branch or tag of the bot to install."
  type        = string
  default     = "master"

  validation {
    condition     = can(regex("^[A-Za-z0-9._][A-Za-z0-9._/-]*$", var.bot_version))
    error_message = "Enter a branch or tag name."
  }
}
