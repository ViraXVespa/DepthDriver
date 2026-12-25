bump: patch
ship: yes
kind: fixed

The GPU feeder refuses to run against a Windows-shaped queue root on a non-Windows host (issue #2589). The feeder resolves its root as a local path — correct on the laptop, where the GpuFeeder cadence task runs it — but on any other host the same root resolves as a local relative path, and a cycle would read and rewrite a phantom queue beside the caller, silently: the 2026-12-14 feeder staging record for #797 went into exactly that void. The cycle now refuses that shape before its first filesystem act, naming the root it refused and the host the root belongs to; a dry run refuses on the same terms. The rest of the queue family needed no guard: the queue client, the heavy queue and the smoke signal reach the root only over SSH, as remote path text, and never resolve it locally — the per-member read stands in protocol/laptop-queue.md.
