# The estate's LAN facts that live outside the two providers here.
#
# The home router is the DHCP authority and no provider in this config manages
# it, so the Pi's static lease cannot be a resource. It is still a reviewed
# declaration: the address is part of smortress's Clevis token and of the Tang
# URL, so the runbook sets the router's reservation from these values, and a
# change here is a change to the binding rather than a free choice.
locals {
  lan_reservations = {
    smorespi = {
      hostname = "smorespi"
      address  = "10.0.0.193"
      tag      = "tag:pi"
    }
  }
}

# The operator reads this when setting the router's static lease and when
# proving the address after a card swap.
output "lan_reservations" {
  description = "LAN static leases the estate depends on; the router is not provider-managed."
  value       = local.lan_reservations
}
