{{- $repositoryID := printf "%v" .Token.repository_id -}}
{{- if ne $repositoryID "1453945519" -}}
{{- fail (printf "repository_id %s is not smores56/homelab (1453945519)" $repositoryID) -}}
{{- end -}}
{{- $eventName := printf "%v" .Token.event_name -}}
{{- if ne $eventName "pull_request" -}}
{{- fail (printf "event_name %s is not pull_request" $eventName) -}}
{{- end -}}
{{- $ref := printf "%v" .Token.ref -}}
{{- if not (regexMatch "^refs/pull/[0-9]+/merge$" $ref) -}}
{{- fail (printf "ref %s is not a pull request merge ref" $ref) -}}
{{- end -}}
{
  "subject": {{ toJson .Subject }},
  "sans": {{ toJson .SANs }},
  "keyUsage": ["digitalSignature"],
  "extKeyUsage": ["clientAuth"]
}
