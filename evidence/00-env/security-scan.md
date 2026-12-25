# Key and sensitive-identifier scan (T0.9)

- Scanned files: 315 (scope: `milvus_code/`, `blogs/`; binary assets and `.env` excluded)
- Rules: ipv4 (public), sk- key, Aliyun AK (`LTAI...`), password/secret/access_key assignment, URI credentials, dashscope key value, pre-existing business identifiers
- Matched values are redacted; this report only records file/line/rule.
- Allowlisted: compose local MinIO default `minioadmin` and `${VAR}` placeholders only.
- Findings: 0

