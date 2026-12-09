"""``dd setup``: first-run machine setup.

Polls the hardware, picks the hardware profile that fits it, downloads the
profile's model files from the sources recorded in the workflow catalog,
flags license-gated files before touching them, and finishes with the
doctor's checks. The Studio surface for the same core is a separate piece
of work; everything here is shared-core first so the Studio can call it too.
"""
