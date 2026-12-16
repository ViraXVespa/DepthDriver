bump: patch
ship: yes

The studio API now reads request bodies however they arrive
(issue #1844). The body read keyed on the Content-Length header,
so a body sent chunked — by a streaming client, some upload
libraries, or a proxy that re-chunks — was silently dropped and
the handler answered as if every field were missing ("unknown
type ''" for a valid subject create), and the size cap's check
was skipped for the same requests. The read now streams the body
with a running total: a chunked body is handled exactly like its
Content-Length twin, a streamed body past the cap is refused as
too large on the bytes actually read, and a body that cannot be
read at all is refused in plain words instead of passing as empty.
