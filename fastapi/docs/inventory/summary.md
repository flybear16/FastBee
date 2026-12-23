# Java endpoint inventory

Controllers: 69. Handler methods: 427.

By module:

- fastbee-admin: 118
- fastbee-open-api: 253
- fastbee-plugs/fastbee-generator: 13
- fastbee-plugs/fastbee-http: 30
- fastbee-plugs/fastbee-quartz: 13

By HTTP method (handler count, ANY = @RequestMapping without method):

- ANY: 1
- DELETE: 50
- GET: 192
- POST: 130
- PUT: 54

- With @PreAuthorize: 314
- Permit-all (@Anonymous/@PermitAll): 1
- With @Log: 171
- With @RateLimiter: 4
- With @DataScope: 0
- Streams a non-JSON response: 45
- Multi-path or multi-method handlers: 1
- Paths with regex variables or wildcards: 0
