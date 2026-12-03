{{- define "customer-access-portal.name" -}}
{{- .Chart.Name -}}
{{- end -}}
{{- define "customer-access-portal.labels" -}}
app.kubernetes.io/name: {{ include "customer-access-portal.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}
