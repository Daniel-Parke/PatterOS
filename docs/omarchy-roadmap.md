# Optional Omarchy extension roadmap

PatterOS is developing an optional installation toolkit for stock Omarchy.
PatterStage has its own installation path and does not require PatterOS.
The [Local AI Budget Build v1.5 guide](part-2-manual-setup-guide.md) remains
the setup path for Linux Mint 22 and Ubuntu 24.04.

## Available on dev

Start with the [read-only Omarchy preflight](omarchy-preflight.md). It checks
the installed package against the x86_64 acceptance pin, `4.6.0-1`, and looks
for the launcher helpers. The [owned-file doctor](owned-file-doctor.md)
compares files against a separately reviewed manifest. The
[recovery handoff checker](recovery-handoff.md) compares supplied boot and
service evidence. Each check is read-only and covers a separate part of
qualification.

## Pending acceptance

| Area | Evidence needed |
| --- | --- |
| Stock install and undo | On a snapshot-backed stock guest, verify the exact extension, reapply without changes, and undo while preserving owner files and preferences. Observe the menu, hotkey and graphical startup separately. Verify stock update and rollback in a separate rehearsal. |
| Readiness and capacity | Review a redacted readiness report and verify it with offline Linux tests before integration. Keep hardware capability, authenticated readiness and current capacity separate. Stale or missing evidence stays unknown. |
| Artifact delivery and recovery | Verify artifact integrity in the receiving execution context and reconcile the original request before any retry. Qualify operation without a desktop session separately from encrypted cold-boot recovery. |
| Hardware and provider opt-ins | Qualify the selected device, driver, backend and workload separately. Keep optional GPU tools, weights and provider setup explicit, with conservative recommendations when hardware is unknown. Installing an inference runtime leaves model selection, saved provider settings and service startup to separate choices. |

## Resuming benchmark review

The [Qwen4 benchmark resume guide](qwen-benchmark-resume.md) documents how to
compare the exact plan, checkpoint and original result before a replay. It
distinguishes synthetic AMD Vulkan 32K protocol fit from a separate AMD 24K
compact-evidence correctness case. AMD 36K and 40K have no attempts in that
evidence. The NVIDIA CUDA 2K fixed-length case was measured. The NVIDIA 3K
and 8K cases are no-allocation estimates. These historical results leave
current readiness, production quality and model defaults open.
