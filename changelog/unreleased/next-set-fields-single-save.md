bump: patch
ship: yes

A `set_fields` batch now applies every item to one in-memory copy of the record and saves once (issue #1964): a five-item batch makes one record write and one change row instead of five of each, no reader in another process can see a half-applied batch, and a batch refused at any item writes nothing at all — no record write, no change rows for a change that never landed, and no "might need a look" flag raised on a linked subject. The batch's validation and in-memory edit are split out of `set_field` (and out of the chain-edits, pictures, section-field and project setters it dispatches to), so the single set keeps its one save and the batch shares its exact refusal words.
