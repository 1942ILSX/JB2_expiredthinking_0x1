"""Small, explicit evidence engine; all reported counts come from indexed files.

Coordinates at the public boundary are 1-based closed. Internally pysam uses
0-based half-open coordinates. Counts are read alignments, not molecules;
paired-end overlaps are counted twice. This demo uses single-end fixtures.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
from typing import Any

import pysam
from .dataset import Dataset

DEFAULT_FILTERS = {
    "min_mapq": 0, "min_baseq": 20,
    "exclude_duplicates": True, "exclude_secondary": True,
    "exclude_supplementary": True, "exclude_qcfail": True,
    "max_reads": 100_000,
}
CONTIG = "chrDemo"
LENGTH = 10_000
MAX_REGION_BP = 10_000


class EvidenceEngine:
    def __init__(self, data_dir: str | Path, dataset: Dataset | None = None):
        self.data_dir = Path(data_dir).resolve()
        self.dataset = dataset or Dataset()

    def get_catalog(self) -> dict[str, Any]:
        dataset = self.dataset
        def available(name, index):
            return (self.data_dir / name).is_file() and (self.data_dir / (name + index)).is_file()

        samples = [{"id": sample, "track_id": sample, "file": f"{sample}.bam",
                    "available": available(f"{sample}.bam", ".bai")} for sample in dataset.samples]
        tracks = [
            {"id": "reference", "type": "ReferenceSequenceTrack", "name": "Synthetic reference" if dataset.synthetic else f"{dataset.assembly} reference",
             "available": available("ref.fa", ".fai")},
            *[{"id": s["id"], "type": "AlignmentsTrack", "name": f"Sample {s['id']} reads",
               "sample_id": s["id"], "available": s["available"]} for s in samples],
            {"id": "variants", "type": "VariantTrack", "name": "Synthetic candidate SNVs" if dataset.synthetic else "Registered variants",
             "available": available("variants.vcf.gz", ".tbi")},
        ]
        if dataset.synthetic:
            tracks.append({"id": "broken", "type": "AlignmentsTrack", "name": "Deliberately broken track (test)",
                           "available": False, "intentional_failure": True, "reason": "missing.bam does not exist; use only to test loading failure"})
        return {
            "assembly": {"id": dataset.assembly, "ref_name": dataset.contig, "length": dataset.length, "synthetic": dataset.synthetic},
            "analysis_interval": dataset.interval, "provenance": dataset.source,
            "coordinate_system": "1-based closed", "counting_unit": "read_alignment",
            "samples": samples,
            "sources": [{"id": "variants", "track_id": "variants", "file": "variants.vcf.gz", "available": available("variants.vcf.gz", ".tbi")}],
            "tracks": tracks,
            "availability_check": "local file presence only; rendering/loading state is reported by the live bridge",
            "default_filters": dict(DEFAULT_FILTERS), "max_region_bp": MAX_REGION_BP,
            "limitations": ["Allele support is available for biallelic SNVs.", "Counts are read alignments; overlapping mates are counted separately.", f"Queries must fall within {dataset.interval} on the registered assembly."],
        }

    def parse_region(self, region: str) -> tuple[str, int, int]:
        return parse_region(region, self.dataset)

    @staticmethod
    def _filters(filters: dict | None) -> dict:
        if filters is not None and not isinstance(filters, dict):
            raise ValueError("filters must be an object")
        supplied = filters or {}
        unknown = set(supplied) - set(DEFAULT_FILTERS)
        if unknown:
            raise ValueError(f"Unknown filters: {', '.join(sorted(unknown))}")
        result = {**DEFAULT_FILTERS, **supplied}
        for key, upper in (("min_mapq", 255), ("min_baseq", 93), ("max_reads", 1_000_000)):
            value = result[key]
            lower = 1 if key == "max_reads" else 0
            if isinstance(value, bool) or not isinstance(value, int) or not lower <= value <= upper:
                raise ValueError(f"{key} must be an integer from {lower} to {upper}")
        for key in ("exclude_duplicates", "exclude_secondary", "exclude_supplementary", "exclude_qcfail"):
            if not isinstance(result[key], bool):
                raise ValueError(f"{key} must be boolean")
        return result

    def _samples(self, samples: list[str] | None) -> list[str]:
        if samples is None:
            return list(self.dataset.samples)
        if not isinstance(samples, list) or not samples or any(not isinstance(sample, str) or sample not in self.dataset.samples for sample in samples) or len(samples) != len(set(samples)):
            raise ValueError(f"samples must be a nonempty list of unique sample IDs from {', '.join(self.dataset.samples)}")
        return samples

    @staticmethod
    def _reason(read: pysam.AlignedSegment, filters: dict) -> str | None:
        for name, rejected in (
            ("unmapped", read.is_unmapped),
            ("duplicate", filters["exclude_duplicates"] and read.is_duplicate),
            ("secondary", filters["exclude_secondary"] and read.is_secondary),
            ("supplementary", filters["exclude_supplementary"] and read.is_supplementary),
            ("qcfail", filters["exclude_qcfail"] and read.is_qcfail),
            ("low_mapq", read.mapping_quality < filters["min_mapq"]),
            ("missing_sequence", read.query_sequence is None),
        ):
            if rejected:
                return name
        return None

    @staticmethod
    def _record(record: pysam.VariantRecord) -> dict:
        return {"id": record.id or f"{record.contig}:{record.pos}:{record.ref}:{','.join(record.alts or ())}", "contig": record.contig, "position": record.pos, "ref": record.ref, "alts": list(record.alts or ()), "qual": record.qual, "filters": list(record.filter.keys()), "genotypes": {key: list(sample.get("GT") or ()) for key, sample in record.samples.items()}}

    def list_variants(self, region: str, source: str = "variants") -> dict:
        contig, start, end = self.parse_region(region)
        if source != "variants":
            raise ValueError("Unknown source; available source is variants")
        return self._read_variants(contig, start, end)

    def _read_variants(self, contig: str, start: int, end: int) -> dict:
        result = {"source": "variants", "region": f"{contig}:{start + 1}-{end}", "coordinate_system": "1-based closed", "assembly": self.dataset.assembly, "variants": [], "status": "ok", "completeness": "complete"}
        try:
            with pysam.VariantFile(str(self.data_dir / "variants.vcf.gz")) as vcf:
                for record in vcf.fetch(contig, start, end):
                    if len(result["variants"]) == 1000:
                        result.update(status="partial", completeness="partial", reason="variant_limit_1000")
                        break
                    result["variants"].append(self._record(record))
        except (OSError, ValueError) as exc:
            result.update(status="read_error", completeness="failed", error=str(exc), variants=[])
        result["count"] = len(result["variants"])
        return result

    def _variant(self, variant: str | dict) -> dict:
        if isinstance(variant, dict):
            position = variant.get("position", variant.get("pos"))
            if isinstance(position, bool) or not isinstance(position, int):
                raise ValueError("Variant position must be an integer")
            ref = variant.get("ref", "")
            alt = variant.get("alt", "")
            contig = variant.get("contig", "")
        elif isinstance(variant, str) and re.fullmatch(r"[^:]+:\d+:[ACGTacgt]:[ACGTacgt]", variant):
            contig, position, ref, alt = variant.split(":")
            position = int(position)
        elif isinstance(variant, str):
            dataset = self.dataset
            if dataset.end - dataset.start + 1 <= MAX_REGION_BP:
                data = self.list_variants(dataset.interval)
            else:
                data = self._read_variants(dataset.contig, dataset.start - 1, dataset.end)
            if data["status"] == "read_error":
                raise OSError(f"Cannot read the VCF to resolve variant ID: {data['error']}")
            if data["completeness"] != "complete":
                raise OSError("Cannot resolve variant ID: VCF lookup was truncated by the variant limit")
            records = [item for item in data["variants"] if item["id"] == variant]
            if len(records) != 1:
                raise ValueError(f"Unknown or ambiguous variant ID: {variant!r}")
            record = records[0]
            if len(record["alts"]) != 1:
                raise ValueError("Only biallelic SNVs are supported")
            contig, position, ref, alt = record["contig"], record["position"], record["ref"], record["alts"][0]
        else:
            raise ValueError("variant must be an ID or contig:position:REF:ALT string")
        if not isinstance(ref, str) or not isinstance(alt, str):
            raise ValueError("REF and ALT must be strings")
        ref, alt = ref.upper(), alt.upper()
        if len(ref) != 1 or len(alt) != 1 or ref not in "ACGT" or alt not in "ACGT" or ref == alt:
            raise ValueError("Only biallelic SNVs with distinct A/C/G/T REF and ALT are supported")
        self.parse_region(f"{contig}:{position}-{position}")
        try:
            with pysam.FastaFile(str(self.data_dir / "ref.fa")) as fasta:
                if fasta.get_reference_length(contig) != self.dataset.length:
                    raise ValueError("Reference contig length differs from the configured demo assembly")
                observed_ref = fasta.fetch(contig, position - 1, position).upper()
        except (OSError, ValueError, KeyError) as exc:
            raise OSError(f"Cannot read reference sequence: {exc}") from exc
        if observed_ref != ref:
            raise ValueError(f"REF mismatch at {contig}:{position}: requested {ref}, reference has {observed_ref}")
        return {"id": f"{contig}:{position}:{ref}:{alt}", "contig": contig, "position": position, "ref": ref, "alt": alt}

    def _collect(self, sample: str, contig: str, start: int, end: int, filters: dict, variant: dict | None = None) -> dict:
        width = end - start
        raw_depths, depths = [0] * width, [0] * width
        alleles: Counter = Counter()
        excluded: Counter = Counter()
        processed = 0
        partial = False
        paired = False
        try:
            with pysam.AlignmentFile(str(self.data_dir / f"{sample}.bam"), "rb", require_index=True) as bam:
                if bam.get_reference_length(contig) != self.dataset.length:
                    raise ValueError("BAM contig length does not match demo reference")
                for read in bam.fetch(contig, start, end):
                    if processed >= filters["max_reads"]:
                        partial = True
                        break
                    processed += 1
                    paired |= read.is_paired
                    reason = self._reason(read, filters)
                    if reason:
                        excluded[reason] += 1
                    sequence, qualities = read.query_sequence, read.query_qualities
                    for query_pos, ref_pos in read.get_aligned_pairs(matches_only=False):
                        if query_pos is None or ref_pos is None or ref_pos < start or ref_pos >= end:
                            continue
                        offset = ref_pos - start
                        raw_depths[offset] += 1
                        if reason:
                            continue
                        if qualities is None or qualities[query_pos] < filters["min_baseq"]:
                            excluded["low_or_missing_baseq_bases"] += 1
                            continue
                        base = sequence[query_pos].upper()
                        if base not in "ACGT":
                            excluded["noncanonical_bases"] += 1
                            continue
                        depths[offset] += 1
                        if variant is not None:
                            alleles[base] += 1
        except (OSError, ValueError) as exc:
            return {"status": "read_error", "completeness": "failed", "error": str(exc), "sample": sample, "source": f"{sample}.bam"}
        status = "ok" if any(depths) else "filtered_out" if any(raw_depths) else "no_coverage"
        result: dict[str, Any] = {"sample": sample, "source": f"{sample}.bam", "status": "partial" if partial else status, "evidence_status": status, "completeness": "partial" if partial else "complete", "processed_alignments": processed, "excluded": dict(excluded), "paired_alignments_seen": paired, "counting_unit": "read_alignment"}
        if partial:
            result["reason"] = "max_reads_exceeded; statistics describe the processed subset only"
        if variant:
            depth = depths[0]
            result.update(raw_base_depth=raw_depths[0], depth=depth, ref_count=alleles[variant["ref"]], alt_count=alleles[variant["alt"]], other_count=sum(count for base, count in alleles.items() if base not in (variant["ref"], variant["alt"])), base_counts={base: alleles[base] for base in "ACGT"}, vaf=alleles[variant["alt"]] / depth if depth else None, vaf_denominator="all passing A/C/G/T bases (REF + ALT + other)")
        else:
            result.update(length_bp=width, mean_depth=sum(depths) / width, min_depth=min(depths), max_depth=max(depths), covered_bases=sum(depth > 0 for depth in depths), zero_coverage_bases=sum(depth == 0 for depth in depths), raw_covered_bases=sum(depth > 0 for depth in raw_depths), raw_mean_depth=sum(raw_depths) / width, depths=depths)
        return result

    @staticmethod
    def _overall(results: dict) -> tuple[str, str]:
        statuses = {result["completeness"] for result in results.values()}
        if "failed" in statuses:
            return ("read_error", "failed") if len(statuses) == 1 else ("partial", "partial")
        if "partial" in statuses:
            return "partial", "partial"
        return "ok", "complete"

    def inspect_snv(self, variant: str | dict, samples: list[str] | None = None, filters: dict | None = None) -> dict:
        resolved, selected, policy = self._variant(variant), self._samples(samples), self._filters(filters)
        position = resolved["position"]
        results = {sample: self._collect(sample, resolved["contig"], position - 1, position, policy, resolved) for sample in selected}
        status, completeness = self._overall(results)
        return {"status": status, "completeness": completeness, "assembly": self.dataset.assembly, "variant": resolved, "region": f"{resolved['contig']}:{position}-{position}", "coordinate_system": "1-based closed", "counting_unit": "read_alignment", "filters": policy, "results": results}

    def summarize_coverage(self, region: str, samples: list[str] | None = None, filters: dict | None = None) -> dict:
        contig, start, end = self.parse_region(region)
        selected, policy = self._samples(samples), self._filters(filters)
        results = {sample: self._collect(sample, contig, start, end, policy) for sample in selected}
        status, completeness = self._overall(results)
        return {"status": status, "completeness": completeness, "assembly": self.dataset.assembly, "region": f"{contig}:{start + 1}-{end}", "coordinate_system": "1-based closed", "counting_unit": "read_alignment", "filters": policy, "results": results}


def parse_region(region: str, dataset: Dataset = Dataset()) -> tuple[str, int, int]:
    """Validate public 1-based closed input; return internal (contig, start0, end0)."""
    coordinate = r"(?:[0-9]+|[1-9][0-9]{0,2}(?:,[0-9]{3})+)"
    match = re.fullmatch(rf"([^:\s]+):({coordinate})-({coordinate})", region) if isinstance(region, str) else None
    if not match:
        raise ValueError(f"Use a 1-based closed region such as {dataset.contig}:{dataset.start}-{min(dataset.start + 99, dataset.end)}")
    contig, lo, hi = match.groups()
    start, end = int(lo.replace(",", "")), int(hi.replace(",", ""))
    if contig != dataset.contig:
        raise ValueError(f"Unknown reference {contig!r}; this dataset uses {dataset.contig}")
    if not dataset.start <= start <= end <= dataset.end:
        raise ValueError(f"Region must lie within the registered interval {dataset.interval}")
    if end - start + 1 > MAX_REGION_BP:
        raise ValueError(f"Region exceeds the {MAX_REGION_BP} bp demo limit")
    return contig, start - 1, end
