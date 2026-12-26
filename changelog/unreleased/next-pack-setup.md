bump: minor
ship: yes
kind: added

Style packs can declare the local model setup per workflow kind — the workflow, the LoRA stack and conditioning presets — and choosing a pack sets the local route up from it: the pick ladder gains the pack tier (a recipe model wins only when the recipe marks it a deliberate override), workflows take a LoRA stack across numbered slots with any unapplied LoRA named in the plan's warnings, the doctor reads the active pack's models and LoRAs for presence, and `dd setup` plans the pack's files under a new host setting that asks before downloading (issue #1820).
