# Mail for the apex: Thundermail receives every address at the domain, so this
# set is the whole delivery path (`hosts/edge/runbook.md`, "Mail for the apex").
# The records were dashboard edits under the previous provider; they are
# declared here so the cutover, and the next provider change, are reviewed.
#
# Nothing here is proxied. A proxied CNAME hides the target from the resolver,
# which is what a DKIM selector is for, and MX, TXT and SRV cannot be proxied at
# all — `proxied = false` is written on the one record type where Cloudflare
# would otherwise default to orange.
#
# ttl 300 on every record: a provider change is a five-minute rollback, which is
# also why the DMARC policy stays at `p=none` until a week of reports is clean.
locals {
  mail_ttl = 300

  # The provider's own names, exactly as it prints them the day of setup.
  mail_target = "mail.thundermail.com"

  # Client autoconfiguration: priority 0 is the "lowest number" the provider's
  # instructions ask for, and weight 1 balances nothing because there is one
  # target. The port is the service's own, not the submission port throughout.
  mail_srv = {
    _jmap       = 443
    _caldav     = 443
    _carddav    = 443
    _imaps      = 993
    _submission = 587
  }

  # The three DKIM selectors, each a CNAME under `<selector>._domainkey`.
  mail_dkim_selectors = ["tm1", "tm2", "tm3"]
}

resource "cloudflare_dns_record" "mail_mx" {
  zone_id  = data.cloudflare_zone.this.zone_id
  name     = var.domain
  type     = "MX"
  content  = local.mail_target
  priority = 10
  ttl      = local.mail_ttl
  comment  = "Thundermail inbound mail"
}

resource "cloudflare_dns_record" "mail_spf" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = var.domain
  type    = "TXT"
  content = "v=spf1 include:spf.thundermail.com -all"
  ttl     = local.mail_ttl
  # `-all` is the assertion: Thundermail is the only sender. A service that
  # sends as the apex has to be added to this string, not to a second TXT.
  comment = "Thundermail outbound SPF"
}

# Relaxed to `p=none` for the cutover: quarantine on a new provider would file
# legitimate mail as spam before a report has shown what the forwarders do.
# Re-tighten to `quarantine; adkim=s` once TLS-RPT and DMARC reports are clean.
resource "cloudflare_dns_record" "mail_dmarc" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = "_dmarc.${var.domain}"
  type    = "TXT"
  content = "v=DMARC1; p=none;"
  ttl     = local.mail_ttl
  comment = "relaxed for the Thundermail cutover"
}

# The id is the provider's, not a timestamp of ours: it changes when the
# provider republishes the policy. The policy document itself lives at
# https://mta-sts.<domain>/.well-known/mta-sts.txt, which is the provider's to
# serve; this record only says to look there.
resource "cloudflare_dns_record" "mail_mta_sts" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = "_mta-sts.${var.domain}"
  type    = "TXT"
  content = "v=STSv1; id=18139500144460329770"
  ttl     = local.mail_ttl
  comment = "Thundermail MTA-STS policy pointer"
}

resource "cloudflare_dns_record" "mail_tls_rpt" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = "_smtp._tls.${var.domain}"
  type    = "TXT"
  content = "v=TLSRPTv1; rua=mailto:postmaster@${var.domain}"
  ttl     = local.mail_ttl
  comment = "TLS failure reports to postmaster"
}

resource "cloudflare_dns_record" "mail_dkim" {
  for_each = toset(local.mail_dkim_selectors)

  zone_id = data.cloudflare_zone.this.zone_id
  name    = "${each.value}._domainkey.${var.domain}"
  type    = "CNAME"
  content = "${each.value}.${var.domain}.dkim.thunderhosted.com"
  # A proxied DKIM CNAME answers with Cloudflare addresses instead of the
  # selector, so the signature cannot be verified. This is the record the
  # dashboard would have made orange on its own.
  proxied = false
  ttl     = local.mail_ttl
  comment = "DKIM selector ${each.value}"
}

resource "cloudflare_dns_record" "mail_srv" {
  for_each = local.mail_srv

  zone_id = data.cloudflare_zone.this.zone_id
  name    = "${each.key}._tcp.${var.domain}"
  type    = "SRV"
  ttl     = local.mail_ttl
  data = {
    priority = 0
    weight   = 1
    port     = each.value
    target   = local.mail_target
  }
  comment = "client autoconfig, ${each.key}"
}
