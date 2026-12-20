# Public hosts share one ruleset in the zone's `http_ratelimit` phase. The zone
# plan allows exactly ONE rule (a second fails the apply with "2 out of 1"), and
# a rule carries exactly one threshold, so the slot goes to the population with
# no other control.
#
# `recovery` (#707) is public with no Access gate (design #701, re-affirmed
# 2026-11-20), so the reader's own login is the only thing between the internet
# and the family password. That slot is empty and the reader bounds itself: 5
# attempts a minute and 30 an hour per client IP, counted on failed derivations
# only, each attempt carrying a scrypt derivation at N=2^17. The zone reaches
# none of it — `recovery` is a grey A record at the edge VPS, outside every phase
# of this ruleset — so the budget lives in the reader
# (`units/recovery/src/homelab/recovery/core.py`) rather than in a rule nothing would evaluate.
#
# What that slot costs: this ruleset used to hold a second rule — `music`,
# `photos` and `opds` at 1000 requests per 10 s per IP, sized for an Immich
# timeline scroll — and the slot count forced the choice. That rule was live, not
# vestigial: the three names resolved through proxied CNAMEs to the cluster
# tunnel, `photos` fronting `immich-server`, so their traffic did reach this
# phase. Dropping it removed a real edge control; the three names have since left
# the zone with that tunnel (SDLC #833), and the VPS that now answers `photos`
# and `opds` sits outside every phase of this ruleset. `units/recovery/README.md`
# records the residual, its cost and the trigger for revisiting the choice.
#
# `agent-hooks` is deliberately absent: its deliveries are individually
# authenticated and deduped, a shared per-IP budget would drop a legitimate burst
# from one provider, and the source cannot be identified before the request is
# parsed.
#
# Resource and ruleset names are historical; renaming forces a replacement,
# which the lifecycle block forbids.
resource "cloudflare_ruleset" "dav_rate_limit" {
  zone_id = data.cloudflare_zone.this.zone_id
  name    = "dav rate limit"
  kind    = "zone"
  phase   = "http_ratelimit"

  # Empty by design: the one rule this slot held rate limited the reader's login
  # endpoint on `recovery`, and the reader moved off Cloudflare (T2, `recovery` is
  # a grey A record at the edge now). It bounds its own login attempts
  # (`units/recovery/src/homelab/recovery/core.py`), because a host with no Cloudflare in front of
  # it gets nothing from this phase. The slot stays empty rather than going to
  # `music`/`ntfy`: giving them a budget is a change to their behaviour, not the
  # retirement of a dead control, and it belongs in its own reviewed change.
  rules = []

  lifecycle {
    prevent_destroy = true
  }
}
