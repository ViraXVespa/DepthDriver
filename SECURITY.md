# Security policy

DepthDriver runs on your own machine and serves its studio on your local network. Please report anything that
could let someone on that network, or a crafted file, do more than they should.

## What counts

- The studio server reading or writing outside the game's scratch, subject and export folders.
- Getting past the studio PIN, or the PIN leaking.
- A crafted workflow, picture, mesh, link or config file running code or reaching the network unexpectedly.
- The release check missing a secret, a machine path or model weights.
- Anything that sends your files or prompts off your machine.

Out of scope: problems in ComfyUI, custom nodes, Blender or the models themselves (report those upstream), and
running the studio on an untrusted network with no PIN, which the docs warn against.

## How to report

**Do not open a public issue.** Email **viraxvespa@gmail.com** with "DepthDriver security" in the subject. You can
also use GitHub's private vulnerability reporting for this repository (**Security** tab > **Report a
vulnerability**) if the button is there (it is only offered once the repository owner has turned it on).

Include what you did, what happened, the DepthDriver version (`dd version`), and your OS. You will get an answer
within a week. Fixes go out as a normal release with credit to you, unless you prefer not to be named.

## Supported versions

DepthDriver is pre-1.0. Only the latest `main` gets security fixes.
