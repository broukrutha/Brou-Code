---
name: api-design
description: Design or extend an HTTP/JSON API: resource paths, methods, status codes, validation, pagination, errors.
---
# Api design

- Resources are nouns (/posts, /posts/{id}/likes); methods carry the verb: GET read, POST create (201 + id), PUT/PATCH update, DELETE remove (204).
- Status codes: 400 invalid input, 401 not logged in, 403 not allowed, 404 missing, 405 wrong method, 409 conflict.
- Validate every input at the boundary; return {"error": "..."} with a message a user can act on.
- Check ownership on every write (only the author edits or deletes).
- Paginate lists (page/page_size or cursor) and say whether more results exist.
- Keep responses stable: add fields, never rename or remove them without a version bump.
- Write a test per endpoint for success and for each error code.
