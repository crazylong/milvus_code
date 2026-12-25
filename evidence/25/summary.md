# 25 evidence: RESTful API on 19530

## Steps
- create: http=200 code=0 msg=
- create_duplicate: http=200 code=0 msg=
- insert: http=200 code=0 msg=
- search: http=200 code=0 msg=
- query_filter: http=200 code=0 msg=
- count: http=200 code=0 msg=
- describe: http=200 code=0 msg=
- list_body_dbname: http=200 code=0 msg=
- list_header_dbname: http=200 code=0 msg=
- delete: http=200 code=0 msg=
- count_after_delete: http=200 code=0 msg=
- drop: http=200 code=0 msg=
- list_after_drop: http=200 code=0 msg=

## Errors
- missing_max_length: http=200 code=1101 msg=type param(max_length) should be specified for the field(title) of collection demo_25_rest: missing 
- params_index_type: http=200 code=1100 msg=only metric type can be passed when use AutoIndex: invalid parameter
- search_missing_collection: http=200 code=100 msg=can't find collection[database=demo_blog][collection=demo_25_not_exist]
- invalid_filter: http=200 code=1100 msg=failed to create query plan: cannot parse expression: category == "storage: line 1:20 mismatched inp
- bad_route: http=404 raw=404 page not found

## Admin endpoints
- health_19530: {'http_status': 404, 'head': '404 page not found'}
- health_9091: {'http_status': 200, 'bytes': 2, 'head': 'OK'}
- metrics_9091: {'http_status': 200, 'bytes': 2123724}
