# PatterOS

**The Local AI Budget Build turns a Linux Mint or Ubuntu machine into a
private AI workstation that runs on your own hardware.**

No subscription, no API key, no data leaving the building. You run the models,
on your computer, for the cost of the electricity.

Companion files for the **PatterOS · Local AI Budget Build**
[video series](https://www.youtube.com/@Daniel_Parke), from
[PatterTech](https://github.com/Daniel-Parke).

> **1 token per second is infinitely more than 0.** Everything after that is
> just profit. If your hardware is older or smaller than you would like, start
> anyway.

## Choose your setup

- **Linux Mint 22 or Ubuntu 24.04.** The [Local AI Budget Build v1.5](#start-here)
  is the existing install path. It sets up llama.cpp and offers Odysseus as an
  optional local workspace. The installation and removal instructions below
  are for this build.
- **Stock Omarchy.** The optional PatterOS extension is in development. Start
  with the [read-only preflight](docs/omarchy-preflight.md) and check the
  [roadmap](docs/omarchy-roadmap.md) for the remaining install and undo gates.
  Use the read-only checks on Omarchy. The v1.5 installer is for Mint and
  Ubuntu. PatterOS is optional for PatterStage, which has a separate
  installation path.

---

## What you end up with

```mermaid
flowchart LR
    A["Your browser<br/>or phone"] --> B["Odysseus<br/>workspace<br/>:7000"]
    B --> C["llama.cpp<br/>engine<br/>:8020"]
    C --> D[("~/models<br/>your models<br/>on your disk")]
    E["Other apps<br/>Cursor, scripts"] -.optional.-> C
```

Two pieces, both started automatically when your computer boots, and **both
private to your machine unless you deliberately choose otherwise**:

- **A model server** that runs the AI, and speaks the same API most AI software
  already understands.
- **A web workspace** for chatting, writing, notes, documents and agents.

---

## Will it run on my computer?

These are the hardware paths for the v1.5 Mint and Ubuntu setup. The
[v1.5 changelog](CHANGELOG.md) records the configurations used for testing.

| Hardware | Runtime path | Compatibility evidence |
|---|---|---|
| **NVIDIA GPU** | CUDA | Tested on an RTX 3090 Ti. Check the CUDA driver and runtime for other cards. |
| **AMD GPU** | Vulkan | Tested on an RX 7900 XTX. Check the Vulkan driver and runtime for other cards. |
| **Intel Arc / Intel iGPU** | Vulkan | Untested by us. The CPU path is available with `--cpu`. |
| **CPU-only or unverified GPU** | CPU with `--cpu` | The CPU path was tested separately. Start with a small model and check available system RAM. |

**You also need:** Linux Mint 22 or Ubuntu 24.04, an internet connection, and
about 20 GB of free disk space for the default set of models. `--full` fetches
the bigger ones too and wants about 70 GB free.

Use the quantized weights as the starting point for a memory estimate. The
context length, KV cache format, runtime buffers, and CPU/GPU placement all
affect what the run needs. Check free GPU memory and system RAM, leave room
for the desktop and other workloads, and measure peak use at the context and
settings you plan to use. A no-allocation estimate can guide the first test.
The [model-test index](docs/model-tests/README.md) links to measured cases and
estimates with their evidence boundaries.

Not built a machine yet? Part 1 below has a full parts list from about £484.

---

## Start here

Three ways in. Pick whichever suits you.

### 1. Run the installer

```bash
git clone https://github.com/Daniel-Parke/PatterOS.git
cd PatterOS

# Read it first. Never run a script from the internet, ours included,
# without looking inside. It is heavily commented in plain English.
less scripts/install_local_ai.sh

sudo bash scripts/install_local_ai.sh
```

It asks what you want and checks your hardware. Review the plan first. Selected
steps can update system packages, install drivers, change firewall settings or
enable services. For an existing setup, review the removal dry run and back up
your data separately.

<details>
<summary>Useful options</summary>

| Option | What it does |
|---|---|
| `--full` | Also download the bigger models. Budget about 70 GB of disk space and check memory for the chosen context and placement. |
| `--no-models` | Set everything up, download nothing. Add models later |
| `--no-odysseus` | Model server only, no web workspace |
| `--cpu` | Ignore the graphics card and use the processor |
| `--skip-drivers` | Do not touch graphics drivers at all |
| `-y` | Do not ask anything. Assumes you have read the script |
| `--help` | The full list, including environment settings |

</details>

### 2. Do it by hand

Prefer not to run someone else's script on a new machine? Sensible instinct.
**[The manual setup guide](docs/part-2-manual-setup-guide.md)** does exactly the
same job one command at a time, with every step explained.

### 3. Just read about it

**[The Local AI Handbook](docs/local-ai-handbook.md)** covers the ideas behind
all of it. What a model actually is, how the pieces fit together, and what local
AI can realistically do. No background assumed.

---

## When it is finished

| What | Where |
|---|---|
| Web workspace | <http://localhost:7000> |
| Model server | <http://localhost:8020/v1> |
| Your models | `~/models` |
| First-time login | `sudo cat /var/lib/patteros/odysseus-first-login.txt` |

```bash
# What models do I have?
curl http://localhost:8020/v1/models

# Added a new one? Tell the server to look again.
curl 'http://localhost:8020/v1/models?reload=1'
```

Reaching it from another computer or your phone is a deliberate extra step, and
[Steps 10 and 11 of the guide](docs/part-2-manual-setup-guide.md) walk through
doing it safely.

---

## Changed your mind?

```bash
# See exactly what would be removed, without removing anything
sudo bash scripts/uninstall_local_ai.sh --dry-run

# Put things back
sudo bash scripts/uninstall_local_ai.sh
```

It keeps your downloaded models by default, because they are slow to fetch
again. `--all` removes everything.

---

## The video series

| Part | What it covers | Files here |
|---|---|---|
| **1. Building the rig** | Choosing parts, the full bill of materials, and putting it together. From about £484 | [Parts list and build guide](docs/PatterOS_AI_Rig_BOM_and_Build_Guide.docx) (Word) |
| **2. Setting it up** | Fresh Linux install to working AI workstation | [Installer](scripts/install_local_ai.sh) · [uninstaller](scripts/uninstall_local_ai.sh) · [manual guide](docs/part-2-manual-setup-guide.md) |
| **3. Comparing models** | The same hard research task across nine model and quantisation combinations, unedited | [Model-test index](docs/model-tests/README.md) |

---

## What gets installed

All of it is optional, and none of it is ours. These are separate open-source
projects with their own licences:

| Project | Licence | What it does here |
|---|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | MIT | Runs the models. Built from source, pinned to a tested version |
| [Odysseus](https://github.com/odysseus-dev/odysseus) | AGPL-3.0 | The web workspace. Installed and run unmodified, pinned to a commit |
| [LACT](https://github.com/ilya-zlobintsev/LACT) | MIT | Optional. Graphics card power and fan tuning |
| [Gemma 4](https://huggingface.co/unsloth) | Apache 2.0 | The default models, downloaded from Hugging Face |
| [Qwen 3.8 27B](https://huggingface.co/unsloth) | Apache 2.0, and one undeclared | Two more models, on `--full` only. See the note below |

**A word about Odysseus.** It includes an AI agent that can run commands and read
files. PatterOS keeps it on your machine only. Do not expose it to the internet.

**A word about the Qwen licence.** `--full` fetches two builds of Qwen 3.8 27B.
Unsloth's states Apache 2.0 on its model card. AtomicChat's states nothing. It is
an ungated quantisation of Qwen/Qwen3.8-27B, which is Apache 2.0, so the grant
should carry through, but we have not been able to confirm that from the
publisher themselves. If you need a licence you can point at, use the Unsloth
build. See [NOTICE](NOTICE).

---

## Contributing

Bug reports, corrections and code are all welcome, and no question is too basic.
See **[CONTRIBUTING.md](CONTRIBUTING.md)** to get started, or
**[SECURITY.md](SECURITY.md)** if you have found something that should be
reported privately.

What changed and why: **[CHANGELOG.md](CHANGELOG.md)**.

---

## Licensing

Code and documentation here are under the [Apache License 2.0](LICENSE). See
also [NOTICE](NOTICE).

The names **Patter**, **PatterOS**, **PatterStage** and **PatterTech**, and the
visual identity in [`branding/`](branding/), are **not** covered by that licence.
See [TRADEMARK.md](TRADEMARK.md). Forking? [REBRANDING.md](REBRANDING.md) is a
short checklist.

---

<div align="center">

**Your hardware. Your data. Your control.**

</div>
