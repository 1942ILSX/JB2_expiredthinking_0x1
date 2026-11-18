"""Create an indexed regional JBrowse session from public or local sequencing data."""
import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import pysam

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from jbrowse_demo.dataset import Dataset, ID
from scripts.make_jbrowse_config import make_config

PUBLIC_URL = "https://storage.googleapis.com/deepvariant/quickstart-testdata"
PUBLIC_SOURCE = "Google DeepVariant quick start: NA12878 alignments and NIST benchmark VCF on hg19 chr20. https://github.com/google/deepvariant/blob/r1.10/docs/deepvariant-quick-start.md"
# Published GCS generations and MD5 checksums pin the matching files and indexes.
PUBLIC_FILES = (
    ("NA12878_S1.chr20.10_10p1mb.bam", "NA12878.bam", "1511805231938070", "P9qUB+VLI4juycdhUR/Ylw=="),
    ("NA12878_S1.chr20.10_10p1mb.bam.bai", "NA12878.bam.bai", "1511805232166461", "PeH7pqe1SR1BsNQmVE59+g=="),
    ("test_nist.b37_chr20_100kbp_at_10mb.vcf.gz", "variants.vcf.gz", "1791311847973037", "VK7n2tMohH+tvLy08uzKiQ=="),
    ("test_nist.b37_chr20_100kbp_at_10mb.vcf.gz.tbi", "variants.vcf.gz.tbi", "1791311852881290", "go3X7DM6Q+qQE1TUtS6xIg=="),
    ("ucsc.hg19.chr20.unittest.fasta.gz", "ref.fa.gz", "1511805234386919", "EHs7hiO09TymRxrRjsiqMg=="),
)


def download_example(files):
    for original, local_name, generation, checksum in PUBLIC_FILES:
        target = files / local_name
        subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "2",
                        "--connect-timeout", "15", "--max-time", "120", "--output", str(target),
                        f"{PUBLIC_URL}/{original}?generation={generation}"], check=True)
        digest = hashlib.md5(target.read_bytes(), usedforsecurity=False).digest()
        if base64.b64encode(digest).decode() != checksum:
            raise ValueError(f"Published checksum mismatch for {original}")
    with gzip.open(files / "ref.fa.gz", "rb") as source, (files / "ref.fa").open("wb") as output:
        shutil.copyfileobj(source, output)
    (files / "ref.fa.gz").unlink()
    pysam.faidx(str(files / "ref.fa"))


def parse_window(region):
    match = re.fullmatch(r"([^:\s]+):([0-9]+)-([0-9]+)", region)
    if not match:
        raise ValueError("Use a 1-based closed region such as chr20:10000001-10010000.")
    contig, start, end = match.groups()
    if not 1 <= int(start) <= int(end):
        raise ValueError("The window must start at 1 or greater and end at or after its start.")
    return contig, int(start), int(end)


def select_local_files(args, files, contig, start, end):
    if not Path(str(args.fasta) + ".fai").is_file():
        raise ValueError("The input FASTA needs its .fai index.")
    with pysam.FastaFile(str(args.fasta)) as ref:
        if contig not in ref.references or end > ref.get_reference_length(contig):
            raise ValueError("The selected window falls outside the input FASTA.")
    # Keep original coordinates by retaining the selected FASTA contig in full.
    pysam.faidx("-o", str(files / "ref.fa"), str(args.fasta), contig)
    pysam.faidx(str(files / "ref.fa"))
    samples = []
    for value in args.bam:
        sample, separator, source = value.partition("=")
        if (not separator or not ID.fullmatch(sample) or sample in samples
                or sample in {"reference", "variants", "broken"}):
            raise ValueError("Each --bam needs a unique sample ID and path, e.g. --bam S1=/path/sample.bam")
        target = str(files / f"{sample}.bam")
        with pysam.AlignmentFile(source, "rb", require_index=True) as bam:
            header_samples = {g["SM"] for g in bam.header.to_dict().get("RG", []) if g.get("SM")}
            if len(header_samples) > 1:
                raise ValueError(f"{source} contains multiple BAM samples. Supply one BAM per sample.")
            with pysam.AlignmentFile(target, "wb", template=bam) as output:
                for read in bam.fetch(contig, start - 1, end):
                    output.write(read)
        pysam.index(target)
        samples.append(sample)
    path = str(files / "variants.vcf.gz")
    with pysam.VariantFile(str(args.vcf)) as source, pysam.VariantFile(path, "wz", header=source.header) as output:
        for record in source.fetch(contig, start - 1, end):
            output.write(record)
    pysam.tabix_index(path, preset="vcf")
    return samples


def check_files(files, samples, contig, start, end):
    with pysam.FastaFile(str(files / "ref.fa")) as fasta:
        length = fasta.get_reference_length(contig)
        if end > length or len(fasta.fetch(contig, start - 1, start)) != 1:
            raise ValueError("The selected window falls outside the FASTA.")
        for sample in samples:
            with pysam.AlignmentFile(str(files / f"{sample}.bam"), "rb", require_index=True) as bam:
                if bam.get_reference_length(contig) != length:
                    raise ValueError(f"Contig length mismatch between the reference and {sample}.bam")
                next(bam.fetch(contig, start - 1, end), None)
        with pysam.VariantFile(str(files / "variants.vcf.gz")) as vcf:
            for record in vcf.fetch(contig, start - 1, end):
                if fasta.fetch(contig, record.start, record.start + len(record.ref)).upper() != record.ref.upper():
                    raise ValueError(f"VCF REF disagrees with FASTA at {contig}:{record.pos}. Check the assembly.")
    return length


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    example = sub.add_parser("example", help="Download the public NA12878 chromosome 20 example.")
    example.set_defaults(name="na12878", assembly="hg19", region="chr20:10000001-10100000", source=PUBLIC_SOURCE)
    local = sub.add_parser("local", help="Import a window from indexed FASTA, BAM and VCF files.")
    local.add_argument("name", help="Dataset folder name under datasets/.")
    local.add_argument("--assembly", required=True)
    local.add_argument("--region", required=True)
    local.add_argument("--fasta", type=Path, required=True)
    local.add_argument("--vcf", type=Path, required=True)
    local.add_argument("--bam", action="append", required=True, metavar="SAMPLE=PATH")
    local.add_argument("--source", default="User-supplied local files.")
    for command, port in ((example, 8766), (local, 8767)):
        command.add_argument("--port", type=int, default=port)
    args = parser.parse_args()
    if not ID.fullmatch(args.name) or not ID.fullmatch(args.assembly):
        parser.error("Dataset and assembly IDs must start with a letter or digit and use letters, digits, dots, underscores or hyphens.")
    if not 1024 <= args.port <= 65535 or args.port == 8765:
        parser.error("Select an unprivileged port other than 8765.")
    contig, start, end = parse_window(args.region)
    destination = ROOT / "datasets" / args.name
    if destination.exists():
        if args.mode == "example":
            dataset = Dataset.load(destination)
            if dataset.source == PUBLIC_SOURCE and dataset.port == args.port and dataset.session_file.is_file():
                check_files(dataset.data_dir, dataset.samples, dataset.contig, dataset.start, dataset.end)
                print(f"Already installed: {dataset.session_file}")
                return
        parser.error(f"{destination} already exists. Choose a new dataset name.")
    destination.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".import-", dir=destination.parent) as scratch:
        # Publish only after every file and both configurations are ready.
        stage = Path(scratch) / args.name
        files = stage / "files"
        files.mkdir(parents=True)
        if args.mode == "example":
            download_example(files)
            samples = ["NA12878"]
        else:
            samples = select_local_files(args, files, contig, start, end)
        length = check_files(files, samples, contig, start, end)
        spec = dict(assembly=args.assembly, contig=contig, length=length, start=start, end=end,
                    samples=samples, source=args.source, port=args.port)
        (stage / "dataset.json").write_text(json.dumps(spec, indent=2) + "\n")
        dataset = Dataset.load(stage)
        dataset.session_file.write_text(json.dumps(make_config(dataset.base_url, dataset), indent=2) + "\n")
        mcp_config = json.loads((ROOT / "mcp-config.json").read_text())
        server = mcp_config["mcpServers"]["jbrowse_demo"]
        server.update(command=str(ROOT / ".venv/bin/python"), cwd=str(ROOT), env={"JBROWSE_DEMO_URL": dataset.base_url})
        (stage / "mcp-config.json").write_text(json.dumps(mcp_config, indent=2) + "\n")
        stage.rename(destination)
    print(f"Session: {destination / 'session.jbrowse'}")
    print(f"Launch: ./scripts/chat.sh --dataset {args.name}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, pysam.SamtoolsError, subprocess.CalledProcessError) as error:
        sys.exit(f"Import failed: {error}")
