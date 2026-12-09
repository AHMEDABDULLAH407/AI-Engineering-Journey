# Swagger UI distribution

- Package: swagger-ui-dist 5.31.0 (Apache-2.0)
- Upstream: https://github.com/swagger-api/swagger-ui
- Version metadata: https://registry.npmjs.org/swagger-ui-dist/5.31.0
- Artifact: https://registry.npmjs.org/swagger-ui-dist/-/swagger-ui-dist-5.31.0.tgz
- Verified npm integrity: `sha512-zSUTIck02fSga6rc0RZP3b7J7wgHXwLea8ZjgLA3Vgnb8QeOl3Wou2/j5QkzSGeoz6HusP/coYuJl33aQxQZpg==`

The archive's SHA-512 was compared with the version-specific npm metadata over
HTTPS before extraction. SHA256SUMS records the extracted files. LICENSE,
NOTICE, and the bundle's third-party license text are copied from the archive.
Source maps and the upstream standalone page are outside the served assets.

To update, select a full upstream release version and retrieve its version
metadata and archive over HTTPS. Confirm the archive URL in the metadata
and compare the base64-encoded SHA-512 digest with dist.integrity before
extracting. Replace the three served assets and all corresponding notices,
record the new version and digest here, and regenerate SHA256SUMS for the
copied files. Run the tests and load the documentation with external requests
blocked. Check that the local schema and all three assets load.
