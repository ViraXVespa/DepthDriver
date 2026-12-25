bump: patch
ship: yes
kind: fixed

The FLUX.2 Klein still workflow (`klein-base-4b`) takes a LoRA now (issue #2745). A LoRA loader stands between the model loader and the guider, and the catalog declares `DD:lora` and `DD:lora_strength` among the workflow's inputs, so the LoRA a run composes — a subject's registered LoRA first (issue #1013, piece C), then the style lock's — reaches the model instead of being filtered out of every still plan. The saved default is no LoRA: the loader's name and strength arrive on titled inputs standing empty and 0, so a run that composes no LoRA passes the model through untouched and generates exactly as before. DD #1013's acceptance generation — one generation whose sent-values record shows the subject's LoRA — can now be produced.
