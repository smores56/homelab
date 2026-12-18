{{- $repositoryID := printf "%v" .Token.repository_id -}}
{{- if ne $repositoryID "1453945519" -}}
{{- fail (printf "repository_id %s is not smores56/homelab (1453945519)" $repositoryID) -}}
{{- end -}}
{{- $eventName := printf "%v" .Token.event_name -}}
{{- if ne $eventName "push" -}}
{{- fail (printf "event_name %s is not push" $eventName) -}}
{{- end -}}
{{- $ref := printf "%v" .Token.ref -}}
{{- if ne $ref "refs/heads/main" -}}
{{- fail (printf "ref %s is not refs/heads/main" $ref) -}}
{{- end -}}
{
  "subject": {{ toJson .Subject }},
  "sans": {{ toJson .SANs }},
  "keyUsage": ["digitalSignature"],
  "extKeyUsage": ["clientAuth"]
}
