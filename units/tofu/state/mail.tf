# Mail for the apex and subdomains: Fastmail receives every address at the
# domain, so this set is the whole delivery path (`units/hosts/edge/runbook.md`,
# "Mail for the apex and subdomains"). The wildcard MX pair is what lets
# Fastmail's subdomain addressing turn `anything@sam.sammohr.dev` into
# `sam+anything@sammohr.dev`; the apex pair is unchanged. The records were
# dashboard edits under the provider this replaced; they are declared here so
# the cutover, and the next provider change, are reviewed.
#
# Nothing here is proxied. A proxied CNAME hides the target from the resolver,
# which is what a DKIM selector is for, and MX, TXT and SRV cannot be proxied at
# all — `proxied = false` is written on the CNAMEs where Cloudflare would
# otherwise default to orange.
#
# ttl 300 on every record: the zone is a five-minute revert.
locals {
  mail_ttl = 300

  # Fastmail's regional inbound MX pair, as its domain setup prints them. The
  # same pair answers at the apex and at `*.sammohr.dev`; the wildcard records
  # are shadowed by any explicit MX at a subdomain that needs different mail.
  mail_mx = {
    us1 = { host = "us1-smtp.messagingengine.com", priority = 10 }
    us2 = { host = "us2-smtp.messagingengine.com", priority = 20 }
  }

  # The MTA-STS policy version. `2026121201` is the first Fastmail policy: the
  # previous provider's id was its setup-wizard constant, and RFC 8461 §3.1 only
  # asks that the id move when the policy does. The document is the gateway
  # component's (units/materia/state/components/gateway/Caddyfile), so any edit to it
  # bumps this in the same commit.
  mail_mta_sts_id = "2026121201"

  # Client autoconfiguration, from Fastmail's "Full list of DNS records".
  # `_submissions` is the TLS submission service Fastmail publishes; its
  # `_submission` entry is a disabled placeholder, so this set omits it.
  mail_srv = {
    _jmap        = { port = 443, target = "api.fastmail.com" }
    _caldavs     = { port = 443, target = "caldav.fastmail.com" }
    _carddavs    = { port = 443, target = "carddav.fastmail.com" }
    _imaps       = { port = 993, target = "imap.fastmail.com" }
    _submissions = { port = 465, target = "smtp.fastmail.com" }
  }

  # The three DKIM selectors, each a CNAME under `<selector>._domainkey`.
  mail_dkim_selectors = ["fm1", "fm2", "fm3"]
}

resource "cloudflare_dns_record" "mail_mx" {
  for_each = local.mail_mx

  zone_id  = data.cloudflare_zone.this.zone_id
  name     = var.domain
  type     = "MX"
  content  = each.value.host
  priority = each.value.priority
  ttl      = local.mail_ttl
  comment  = "Fastmail inbound mail (${each.key})"
}

resource "cloudflare_dns_record" "mail_mx_wildcard" {
  for_each = local.mail_mx

  zone_id  = data.cloudflare_zone.this.zone_id
  name     = "*.${var.domain}"
  type     = "MX"
  content  = each.value.host
  priority = each.value.priority
  ttl      = local.mail_ttl
  comment  = "Fastmail inbound mail for subdomains (${each.key})"
}

resource "cloudflare_dns_record" "mail_spf" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = var.domain
  type    = "TXT"
  content = "v=spf1 include:spf.messagingengine.com ?all"
  ttl     = local.mail_ttl
  # `?all` is Fastmail's documented value: it is neutral rather than a hard
  # fail, so a forwarder that did not rewrite the envelope is not rejected.
  # A second service that sends as the apex is added to that include's chain,
  # not to a second TXT here (two v=spf1 records are a permerror).
  comment = "Fastmail outbound SPF"
}

# Relaxed to `p=none` for the cutover: quarantine on a new provider would file
# legitimate mail as spam before a report has shown what the forwarders do.
# `rua` is ours and not the provider's string — the policy is only re-tightened
# once an aggregate report says nothing legitimate fails, and reports only go to
# an address this record names.
resource "cloudflare_dns_record" "mail_dmarc" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = "_dmarc.${var.domain}"
  type    = "TXT"
  content = "v=DMARC1; p=none; rua=mailto:postmaster@${var.domain}"
  ttl     = local.mail_ttl
  comment = "relaxed for the Fastmail cutover"
}

# MTA-STS: the document is the gateway component's
# (units/materia/state/components/gateway/Caddyfile, `mta-sts.sammohr.dev`) because
# Fastmail's setup flow asks for MX,
# DKIM and SPF only and does not publish a custom-domain MTA-STS policy. The
# policy names the same two MX hosts this file publishes. This TXT goes in only
# after the document answers: a pointer with nothing behind it is a fetch
# failure on every message (§6), which is why §8.1 asks for the body first.
resource "cloudflare_dns_record" "mail_mta_sts" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = "_mta-sts.${var.domain}"
  type    = "TXT"
  content = "v=STSv1; id=${local.mail_mta_sts_id}"
  ttl     = local.mail_ttl
  comment = "MTA-STS policy version, served by the edge"
}

resource "cloudflare_dns_record" "mail_tls_rpt" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = "_smtp._tls.${var.domain}"
  type    = "TXT"
  content = "v=TLSRPTv1; rua=mailto:postmaster@${var.domain}"
  ttl     = local.mail_ttl
  comment = "TLS failure reports to postmaster"
}

# The selector's public key lives in Fastmail's zone (`dkim.fmhosted.com`),
# which is the authority a CNAME-based DKIM setup delegates to. Fastmail mints
# the per-domain name after the domain is added, so the target answers nothing
# until then; the runbook's read-back waits for the key, not the CNAME.
resource "cloudflare_dns_record" "mail_dkim" {
  for_each = toset(local.mail_dkim_selectors)

  zone_id = data.cloudflare_zone.this.zone_id
  name    = "${each.value}._domainkey.${var.domain}"
  type    = "CNAME"
  content = "${each.value}.${var.domain}.dkim.fmhosted.com"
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
  # The provider reads the priority back at both levels: `data.priority` is the
  # SRV rdata and this one is the record's own field. Without it the plan
  # rewrites all five on every run (`priority = 0 -> null`), which is how the
  # first merge left five in-place updates queued.
  priority = 0
  ttl      = local.mail_ttl
  data = {
    priority = 0
    weight   = 1
    port     = each.value.port
    target   = each.value.target
  }
  comment = "client autoconfig, ${each.key}"
}
