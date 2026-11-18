"""Deterministic, non-human, single-end fixtures with independently specified truth."""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import pysam

CONTIG = "chrDemo"
LENGTH = 10_000
VARIANTS = (1000, 2000, 4000, 7000)
# Each tuple is (REF count, ALT count, ALT mapping quality). These are intentional
# experimental inputs, not derived by the evidence implementation.
COUNTS = {
    "A": {1000: (10, 10, 60), 2000: (4, 16, 20), 4000: (0, 4, 10), 7000: (15, 5, 60)},
    "B": {1000: (12, 8, 60), 2000: (18, 2, 60), 4000: (0, 0, 60), 7000: (5, 15, 60)},
}


def generate(data_dir: str | Path) -> dict:
    """Create ref.fa/.fai, A/B.bam/.bai, variants.vcf.gz/.tbi, truth.json."""
    directory = Path(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261116)
    bases = [rng.choice("ACGT") for _ in range(LENGTH)]
    for pos in VARIANTS:
        bases[pos - 1] = "C"
    sequence = "".join(bases)
    fasta = directory / "ref.fa"
    fasta.write_text(f">{CONTIG}\n" + "\n".join(sequence[i:i + 80] for i in range(0, LENGTH, 80)) + "\n")
    pysam.faidx(str(fasta))

    for sample, sites in COUNTS.items():
        header = {"HD": {"VN": "1.6", "SO": "coordinate"}, "SQ": [{"SN": CONTIG, "LN": LENGTH}], "RG": [{"ID": sample, "SM": sample, "PL": "ILLUMINA"}]}
        reads = []

        def add_read(pos: int, allele: str, index: int, mapq: int = 60, flag: int = 0, baseq: int = 35, label: str = "primary") -> None:
            read = pysam.AlignedSegment()
            start = pos - 51  # requested position is query offset 50
            letters = list(sequence[start:start + 100])
            letters[50] = allele
            read.query_name = f"{sample}_{pos}_{label}_{allele}_{index}"
            read.query_sequence = "".join(letters)
            read.flag = flag
            read.reference_id = 0
            read.reference_start = start
            read.mapping_quality = mapq
            read.cigar = [(0, 100)]
            qualities = [35] * 100
            qualities[50] = baseq
            read.query_qualities = qualities
            read.set_tag("RG", sample)
            reads.append(read)

        for pos, (n_ref, n_alt, alt_mapq) in sites.items():
            for index in range(n_ref):
                add_read(pos, "C", index)
            for index in range(n_alt):
                add_read(pos, "T", index, mapq=alt_mapq)
        if sample == "A":
            for index in range(3):
                add_read(2000, "T", index, flag=1024, label="duplicate")
            for index in range(2):
                add_read(2000, "T", index, flag=256, label="secondary")
            add_read(2000, "T", 0, flag=2048, label="supplementary")
            add_read(2000, "T", 0, flag=512, label="qcfail")
            for index in range(2):
                add_read(2000, "T", index, baseq=5, label="low_baseq")
        reads.sort(key=lambda read: (read.reference_start, read.query_name))
        bam = directory / f"{sample}.bam"
        with pysam.AlignmentFile(str(bam), "wb", header=header) as output:
            for read in reads:
                output.write(read)
        pysam.index(str(bam))

    vcf = directory / "variants.vcf"
    lines = ["##fileformat=VCFv4.2", "##source=jbrowse-agent-synthetic-fixture", f"##contig=<ID={CONTIG},length={LENGTH}>", '##INFO=<ID=DEMO,Number=0,Type=Flag,Description="Synthetic variant for software verification">', '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">', "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tA\tB"]
    for pos in VARIANTS:
        lines.append(f"{CONTIG}\t{pos}\tsnv{pos}\tC\tT\t60\tPASS\tDEMO\tGT\t0/1\t0/1")
    vcf.write_text("\n".join(lines) + "\n")
    compressed = directory / "variants.vcf.gz"
    pysam.tabix_compress(str(vcf), str(compressed), force=True)
    pysam.tabix_index(str(compressed), preset="vcf", force=True)
    truth = {
        "synthetic": True, "assembly": "demo", "ref_name": CONTIG, "length": LENGTH,
        "coordinate_system": "1-based closed", "counting_unit": "read_alignment", "paired_end": False,
        "default_filters": {"min_mapq": 0, "min_baseq": 20, "exclude_duplicates": True, "exclude_secondary": True, "exclude_supplementary": True, "exclude_qcfail": True},
        "expected": {
            "snv1000": {"A": {"ref": 10, "alt": 10, "vaf": 0.5}, "B": {"ref": 12, "alt": 8, "vaf": 0.4}},
            "snv2000": {"A": {"ref": 4, "alt": 16, "vaf": 0.8}, "B": {"ref": 18, "alt": 2, "vaf": 0.1}},
            "snv4000": {"A": {"ref": 0, "alt": 4, "vaf": 1.0}, "B": {"ref": 0, "alt": 0, "vaf": None}},
            "snv7000": {"A": {"ref": 15, "alt": 5, "vaf": 0.25}, "B": {"ref": 5, "alt": 15, "vaf": 0.75}},
        },
        "mapq30_snv2000": {"A": {"ref": 4, "alt": 0, "vaf": 0.0}, "B": {"ref": 18, "alt": 2, "vaf": 0.1}},
        "no_coverage_region": "chrDemo:5000-5100", "filtered_out_variant": "snv4000 (A, min_mapq=30)",
        "notes": ["VCF genotype fields are illustrative and are not truth labels.", "All reference and read sequences are synthetic; no human subject data.", "At snv2000 A has 9 extra records excluded by the default filters: 3 duplicate, 2 secondary, 1 supplementary, 1 QC-fail, 2 low-base-quality.", "A VCF record does not prove coverage or an ALT allele in every sample."],
    }
    (directory / "truth.json").write_text(json.dumps(truth, indent=2) + "\n")
    return truth


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("data_dir", nargs="?", default="data")
    args = parser.parse_args()
    print(json.dumps(generate(args.data_dir), indent=2))
