bump: patch
kind: fixed
ship: yes

A composed packet's negative no longer dies at the agent route's answer step. A backend now declares whether its execution surface takes the negative as a parameter of its own; on a route that takes none — the agent route, whose answering surface is prompt, images and size — the step request and the prompt packet fold the composed negative into the prompt as its final sentence (the whole list, once, stated as exclusions) and carry a `negative_delivery` record naming the fold, the request's answer instruction says the same in words, and the packet's parts declaration no longer lists the negative as travelling on its own. A run whose prompt stands empty has no carrier for the fold, and the record names the drop instead of standing silent. The local route's packets and requests stand exactly as composed (issue #2891).
