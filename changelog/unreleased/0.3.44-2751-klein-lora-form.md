bump: patch
ship: yes
kind: fixed

The FLUX.2 Klein still's LoRA slot (issue #2745) reaches the model in the form the server accepts (issue #2751). The loader in `klein-base-4b` takes `DD:lora` and `DD:lora_strength` as its own settings, so the composed name stands on the node as a set value — where the landed form fed it by a STRING link from a titled primitive, which ComfyUI's graph validation refuses whole, because `lora_name` takes the server's file-list type. A run that composes no LoRA leaves the loader out of its graph: the fill splices the empty-named loader out and re-points the model chain at its source, so the run generates exactly as before the slot.
