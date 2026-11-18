# Local validation

## Fresh installation

In a separate macOS checkout with a space in its path, Python 3.12 installed the pinned dependencies and `pip check` passed. Both the public NA12878 download and a local-file import produced saved sessions and exposed five MCP tools. The two imports returned the same REF, ALT, and passing-depth counts for the SNV below. The Python suite passed all 53 tests before synthetic data had been generated in the checkout, and all six JavaScript bridge checks passed.

## Public NA12878 session

The real-data run on November 17, 2026 used the five MCP tools on port 8766. `get_context` reported sample `NA12878`, assembly `hg19` and the registered interval `chr20:10000001-10100000`. The BAM and benchmark VCF come from the [DeepVariant public quick start](https://github.com/google/deepvariant/blob/r1.10/docs/deepvariant-quick-start.md).

| Tool | Observed result |
|---|---|
| `list_variants` | The benchmark VCF included the PASS record `chr20:10000117:C:T`. |
| `inspect_snv` | At MAPQ ≥ 30 and base quality ≥ 20, C = 25, T = 29, other = 0. The ALT fraction was 29/54 (53.7%) of passing A/C/G/T alignment bases. The default duplicate, secondary, supplementary and QC-fail exclusions applied. Paired alignments were present and overlapping mates count separately. |
| `summarize_coverage` | At the same filters, all 10 bases in `chr20:10001001-10001010` had coverage. Mean depth was 24.3 across 10 positions. |
| `show_region` and `get_context` | JBrowse showed `chr20:10000067-10000168` for the requested `chr20:10000067-10000167`; the reads and variants tracks both reported ready. |

An independent local-file import of the 101 bp window reproduced the SNV counts. Queries beyond that window were rejected. The original synthetic regression suite passed all 53 Python tests and six JavaScript bridge checks.

## Synthetic session

The November 16, 2026 acceptance run used JBrowse Desktop 4.3.0, Python 3.12, pysam 0.24.1, and MCP SDK 2.3.0. All coordinates and reads came from the synthetic fixture. Dates use America/Los_Angeles.

## Four live acceptance tasks

An independent agent discovered the five tools through the actual stdio MCP client and chose each tool call from the task prompt. The agent had no access to the expected counts or implementation during the exercise.

| Task | Observed outcome | Result |
|---|---|---|
| Compare ALT fractions across chrDemo:800-2200 and navigate to the largest difference. | At position 1000, A had 10 REF / 10 ALT and B had 12 REF / 8 ALT. At 2000, A had 4 REF / 16 ALT and B had 18 REF / 2 ALT. The agent selected 2000, a 70 percentage point difference, and verified the three tracks were ready. | Passed |
| Raise minimum mapping quality to 30 at the selected site. | At 2000, A had 4 REF / 0 ALT and B had 18 REF / 2 ALT. The filter excluded 16 low-MAPQ ALT alignments from A. The fractions changed to 0% and 10%. | Passed |
| Distinguish missing coverage, filtered evidence, and a file read failure. | Both samples had `no_coverage` at 5000–5100. At 4000 with MAPQ ≥ 30, A was `filtered_out` from four raw alignments and B had `no_coverage`. Selecting the `broken` track produced an actual HTTP 404 and `view_error`. | Passed |
| Follow an independent change to the Desktop view. | The operator entered 6900–7100 in the app. The agent received “Check the region I am looking at now,” read the new viewport, and found the SNV at 7000. With MAPQ ≥ 30, A had 15 REF / 5 ALT (25% ALT) and B had 5 REF / 15 ALT (75% ALT). It verified the healthy A, B, and variant tracks. | Passed |

The operator used the native location box for the manual navigation. The agent received no new coordinates in its follow-up prompt. The run also confirmed that a healthy view could be restored after the deliberate track error. Statistics used the analysis filters. JBrowse showed the corresponding region using its display filters.

## Automated checks

The original suite passed 46 Python tests (42 evidence tests and four backend tests) and six JavaScript bridge checks. Coverage included expected counts, quality filters, CIGAR deletions, coordinate and argument validation, read budgets, file errors, HTTP range reads, and live acknowledgments. The bridge checked the actual region and two distinct ready observations before reporting success.

## Evidence

These paths describe local run artifacts. Each new installation writes its own tool-call logs during use.

- `work/tool_calls.jsonl` records the arguments, actual results, timestamps, and durations of backend tool calls.
- `work/agent_acceptance.json` contains the original run's tool outputs and decisions. The task prompts are presented in English translation.
- `data/truth.json` contains the fixture's expected counts for an independent check after the run.

## Launcher verification on November 17, 2026

JBrowse Desktop was running with no listener on port 8765. From that state, `./scripts/chat.sh --check` started the backend, discovered five tools, and returned samples A and B over MCP. The Desktop plugin then reconnected. Starting the launcher again reused the existing process.

In an interactive Codex CLI 0.167.0 session launched by `./scripts/chat.sh`, the first prompt was in English. After a one-time approval for `jbrowse_demo.get_context`, Codex returned samples A and B and a connected Desktop view at `chrDemo:6906-7108`. Tracks A, B, and variants were ready. A check after exiting that chat reached the same backend PID. A separate noninteractive run using an approval policy of `never` could not approve the tool call.

The updated suite passed 49 Python tests and six JavaScript bridge checks. Three launcher tests cover starting and reusing a single process, detecting an unrelated listener, and stopping before Codex opens when the backend readiness check fails.

## Client selection

The updated Python suite passed all 53 tests, including four terminal tests for choosing each client through the menu or by name. The live `--check` run reported five tools, both samples, and three ready tracks. Claude Code 2.1.325 loaded the project's MCP configuration and listed all five tools. Its configured Fable 5.2 model requested usage credits. A temporary Claude Code run with Sonnet called `mcp__jbrowse_demo__get_context` and returned samples A and B and a connected Desktop view.
