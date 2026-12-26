bump: patch
ship: yes
kind: added

The MCP surface now serves a type's field schema. The new
catalog_type read returns one subject type whole: its facets
and every step's field definitions, resolved as the engine
reads them — each field's name, kind, required mark, default
and help, a table field's columns, and a choice field's
vocabulary with its labels, with field presets and
list-drawn vocabularies already expanded. An agent can
author against a type's contract from the surface alone;
before this, catalog_types named a type's steps but served
none of their fields, and the schema could only be learned
by reading the type's file on disk.
