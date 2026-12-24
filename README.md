# JBrowse agent demo

Use Codex or Claude Code to inspect sequencing reads and variants and move a JBrowse Desktop view. The `jbrowse_demo` MCP server gives both clients the same five tools. The files are read on your Mac. Your chosen chat client receives the tool results used in the conversation.

## Install on macOS

1. Download **JBrowse Desktop for macOS**, open the disk image, and drag JBrowse 2 to Applications. This demo was tested with Desktop 4.3.0. [Desktop downloads](https://jbrowse.org/jb2/download/) · [Tested release](https://github.com/GMOD/jbrowse-components/releases/tag/v4.3.0)

2. Install **Git and Python 3.12**. With Homebrew, run `brew install git python@3.12`. If you already have both commands, verify them with `git --version` and `python3.12 --version`. [Homebrew](https://brew.sh/) · [Python 3.12 formula](https://formulae.brew.sh/formula/python@3.12)

3. Clone the project into a directory of your choice, create its virtual environment, and install the pinned dependencies.

   ```sh
   git clone https://github.com/1942ILSX/JB2_expiredthinking_0x1.git
   cd JB2_expiredthinking_0x1
   python3.12 -m venv .venv
   .venv/bin/python -m pip install -r requirements.lock.txt
   .venv/bin/python -m pip check
   ```

   Run the remaining commands from this checkout. The scripts use `.venv/bin/python` directly.

4. For interactive chat, install **one** client and sign in. The data importer and the `--check` command also work on their own.

   | Client | Homebrew install | Sign in |
   |---|---|---|
   | Codex CLI | `brew install --cask codex` | `codex login` · [Codex CLI guide](https://developers.openai.com/codex/cli/) |
   | Claude Code | `brew install --cask claude-code` | `claude auth login` · [Claude Code setup](https://code.claude.com/docs/en/setup) |

For an offline sample, run `./scripts/chat.sh --check` to generate the synthetic data and start its local service. A successful check lists five tools and samples `A` and `B`. Open `demo.jbrowse` in JBrowse Desktop and run `./scripts/chat.sh` to chat. For public or personal data, follow the corresponding import instructions below.

## Load the public NA12878 dataset

The public example contains NA12878 reads and NIST benchmark variants for `chr20:10000001-10100000` on hg19. It uses the indexed files published with the [DeepVariant quick start](https://github.com/google/deepvariant/blob/r1.10/docs/deepvariant-quick-start.md).

1. **Download the example and check the connection.** Run these commands from the directory containing this README.

   ```sh
   .venv/bin/python scripts/import_dataset.py example
   ./scripts/chat.sh --dataset na12878 --check
   ```

   The first import downloads and verifies the files. On a repeat run it checks the existing copy. The connection check starts or reuses the backend and should print `MCP ready. Five tools available. Registered samples: NA12878.` A disconnected Desktop at this step is expected if you have yet to open the session.

2. **Open the matching session in JBrowse Desktop.** Copy the full path after `JBrowse session:` printed by the check. From the Desktop welcome screen choose **Open saved session (.jbrowse) file**. Press **Command-Shift-G**, paste the path, press **Return**, then choose **Open**. The file is `datasets/na12878/session.jbrowse` inside your checkout. You should see chromosome 20 with the **Sample NA12878 reads** and **Registered variants** tracks.

3. **Start the chat from the same terminal.**

   ```sh
   ./scripts/chat.sh --dataset na12878
   ```

   Choose **1** for Codex or **2** for Claude Code. Enter selects Codex. To skip the menu, append the client name, as in `./scripts/chat.sh --dataset na12878 claude` or `./scripts/chat.sh --dataset na12878 codex`.

Both clients receive this initial prompt from the launcher automatically.

> Call get_context on jbrowse_demo, report the assembly, samples, and JBrowse connection status, then wait for my question.

For this example, the first reply should identify `hg19`, `NA12878`, and whether JBrowse is connected. Then enter your own analysis question. If you opened the Desktop session after launching the chat, a fresh `get_context` reads the new view. To change datasets, open the matching session and start a chat with its launcher command.

## Dataset and session reference

| Dataset | Start a chat | Open in JBrowse Desktop | Default backend port |
|---|---|---|---|
| Public NA12878 on hg19 | `./scripts/chat.sh --dataset na12878` | `datasets/na12878/session.jbrowse` | 8766 |
| Synthetic samples A and B on `chrDemo` | `./scripts/chat.sh` | `demo.jbrowse` | 8765 |
| Your imported dataset, here named `my_sample` | `./scripts/chat.sh --dataset my_sample` | `datasets/my_sample/session.jbrowse` | 8767 |

The synthetic session includes a 10,000-base contig and a deliberately broken track for testing loading failures. Keep one Desktop window open per dataset so the reported view is unambiguous. Imported data, indexes, saved views and local tool logs are generated on the machine that runs the demo.

## Import your own reads and variants

Choose an interval on one contig. Gather three inputs on the **same reference build** with matching contig names, including any `chr` prefix.

- A reference FASTA and its `.fai` index.
- One coordinate-sorted, indexed BAM per sample. Supply each as `--bam SAMPLE_ID=/path/to/file.bam`.
- A coordinate-sorted, bgzip-compressed VCF with its index, typically `.vcf.gz.tbi`.

If your input files need indexing, install the optional tools with `brew install samtools bcftools`. In your input directory, adapt these filenames to build the FASTA index and create sorted, indexed copies of the BAM and VCF. [SAMtools manuals](https://www.htslib.org/doc/samtools.html) · [BCFtools manual](https://www.htslib.org/doc/bcftools.html)

```sh
samtools faidx hg38.fa
samtools sort -o S1.sorted.bam S1.bam
samtools index S1.sorted.bam
bcftools sort -Oz -o calls.sorted.vcf.gz calls.vcf
bcftools index --tbi calls.sorted.vcf.gz
```

Back in the project directory, replace the example names, region, and paths with yours. Import coordinates are **1-based and inclusive**. Write them without thousands separators.

```sh
.venv/bin/python scripts/import_dataset.py local my_sample \
  --assembly hg38 --region chr20:10000001-10010000 \
  --fasta /path/to/hg38.fa \
  --bam S1=/path/to/S1.sorted.bam \
  --vcf /path/to/calls.sorted.vcf.gz
./scripts/chat.sh --dataset my_sample --check
```

Open `datasets/my_sample/session.jbrowse` in Desktop and run `./scripts/chat.sh --dataset my_sample`. The first reply should now name your assembly and sample ID.

For two samples, add a second `--bam S2=/path/to/S2.bam` to the import command. The importer extracts the overlapping reads and VCF records, indexes the outputs, and keeps the selected FASTA contig in full so coordinates stay the same. It checks BAM contig lengths and VCF reference alleles against the FASTA. Use a new dataset name for another import. Add a free `--port`, for example `--port 8768`, to run it alongside another local dataset.

## Use the tools and read the results

| Tool | When to use it | What to check |
|---|---|---|
| `get_context` | At startup and after you pan, zoom, or switch tracks manually | Registered analysis interval, sample and track IDs, default filters, and `view.connected`. When connected, `view.observed` gives the actual region and track states. |
| `list_variants` | Find existing VCF records in a region | Source, returned alleles, and completeness. A short first window for NA12878 is `chr20:10000067-10000167`. |
| `inspect_snv` | Count read support for a biallelic single-nucleotide variant | Give the variant ID or `contig:position:REF:ALT`. Read REF, ALT, other, passing depth, and exclusions for each sample. |
| `summarize_coverage` | Check read depth across an interval | Mean depth includes every position, including bases with zero coverage. The result also reports covered bases and the interval length. |
| `show_region` | Navigate Desktop and show selected track IDs | Check that `ready` was observed for the requested region and tracks. The reported viewport can extend a base or two beyond the target because of pixel rounding. |

Each regional query can cover up to **10,000 bases** inside the registered interval. For a larger window, query it in pieces. The VCF can include indels. Allele counting supports biallelic SNVs.

The default evidence filters are mapping quality (`min_mapq`) ≥ 0 and base quality (`min_baseq`) ≥ 20. They exclude duplicate, secondary, supplementary, and QC-failed alignments. **ALT fraction = ALT / (REF + ALT + other passing A/C/G/T bases).** At zero passing depth the fraction is `null`. Paired reads count as separate alignments, including where mates overlap. JBrowse uses its own display filters.

For a reported count, use the tool result, its filters, and its denominator. `no_coverage` means there were no aligned bases at the queried position or across the interval. `filtered_out` means raw bases were present and none passed. `read_error` identifies a file or index problem. For `partial`, check the reason and each sample's completeness before interpreting the numbers. Keep fixture truth and test source code outside genomic analysis.

## Troubleshooting

| What you see | What to do |
|---|---|
| `service_unavailable` or “All connection attempts failed” | In macOS Terminal, run the matching check, e.g. `./scripts/chat.sh --dataset na12878 --check`. Once it reports MCP ready, retry `get_context` in the same chat. |
| MCP ready, Desktop disconnected | Open the session file for that dataset and recheck. The evidence tools can read files while Desktop is disconnected. Navigation requires a connected view. |
| Unexpected samples or `invalid_input` for a region | Compare the assembly, contig name, and registered interval in `get_context` with your query. Match the launcher dataset to the session file. |
| `view_error` or `timeout` | Inspect the observed track states and errors. Retry with the sample and `variants` track IDs from the catalog. The synthetic `broken` track deliberately returns a file-loading error. |
| Import reports a missing index, contig length mismatch, or REF mismatch | Check that each index belongs to its input file and that the BAM, VCF, and FASTA use the same build and contig. |
| Claude reports a model-access or usage-credit error | Select a model available to your account. For Sonnet, use `ANTHROPIC_MODEL=sonnet ./scripts/chat.sh --dataset na12878 claude`. [Claude Code model configuration](https://code.claude.com/docs/en/model-config) |

The backend continues running when you exit the chat. Its startup log is `work/backend.log` for the synthetic session or `datasets/NAME/work/backend.log` for an import. The adjacent `tool_calls.jsonl` records tool arguments and results. To check the public backend directly, run `curl --noproxy '*' http://127.0.0.1:8766/health`. To stop it, confirm the returned PID belongs to `jbrowse_demo.backend`, then run `kill PID` with that PID. The launcher can start it again.

## Terminal access and verification

To call a tool directly, run the dataset's `--check` first. This example queries read support for one site on the public backend.

```sh
JBROWSE_DEMO_URL=http://127.0.0.1:8766 \
  .venv/bin/python scripts/call_tool.py inspect_snv \
  '{"variant":"chr20:10000117:C:T","samples":["NA12878"],"filters":{"min_mapq":30,"min_baseq":20}}'
```

For the synthetic backend, the direct client defaults to port 8765. Run `.venv/bin/python scripts/call_tool.py --list` to see all tool signatures. When using the root `mcp-config.json` with another stdio client, set the server's working directory to your checkout so `./.venv/bin/python` resolves correctly. Each import also writes a machine-specific configuration at `datasets/NAME/mcp-config.json`.

Run the Python regression checks with `.venv/bin/python -m pytest -q`. For the JavaScript bridge checks, install Node.js if needed (`brew install node`), then run `node bridge/test_bridge.cjs`. The four synthetic acceptance cases and the public-data results are recorded in [VALIDATION.md](VALIDATION.md).

For a foreground synthetic backend, run `./scripts/start.sh` with port 8765 free and stop it with Ctrl+C. To deliberately regenerate the synthetic data, run `.venv/bin/python -m jbrowse_demo.fixtures`. To recreate the original synthetic view, close its Desktop window and run `.venv/bin/python scripts/make_jbrowse_config.py --output demo.jbrowse`. This replaces the saved synthetic session.

## License

Licensed under the [GNU Affero General Public License v3.0 only (AGPL-3.0-only)](LICENSE).

Copyright (c) 2026 迷迭香的终端
