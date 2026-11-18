"""Golden fixtures verify computations independently of the implementation."""
from pathlib import Path

import pysam
import pytest

from jbrowse_demo.evidence import EvidenceEngine, parse_region
from jbrowse_demo.fixtures import generate


@pytest.fixture()
def engine(tmp_path):
    generate(tmp_path)
    return EvidenceEngine(tmp_path)


def test_query_variants_and_coordinates(engine):
    records = engine.list_variants("chrDemo:900-2100")
    assert records["status"] == "ok"
    assert [(v["id"], v["position"], v["ref"], v["alts"]) for v in records["variants"]] == [("snv1000", 1000, "C", ["T"]), ("snv2000", 2000, "C", ["T"])]
    assert engine.list_variants("chrDemo:1000-1000")["count"] == 1
    assert engine.list_variants("chrDemo:1001-1999")["count"] == 0
    assert parse_region("chrDemo:1-10,000") == ("chrDemo", 0, 10000)


def test_independent_golden_counts_and_ranking(engine):
    first = engine.inspect_snv("snv1000")["results"]
    second = engine.inspect_snv("snv2000")["results"]
    assert (first["A"]["ref_count"], first["A"]["alt_count"], first["A"]["vaf"]) == (10, 10, 0.5)
    assert (first["B"]["ref_count"], first["B"]["alt_count"], first["B"]["vaf"]) == (12, 8, 0.4)
    assert (second["A"]["ref_count"], second["A"]["alt_count"], second["A"]["vaf"]) == (4, 16, 0.8)
    assert (second["B"]["ref_count"], second["B"]["alt_count"], second["B"]["vaf"]) == (18, 2, 0.1)
    assert abs(second["A"]["vaf"] - second["B"]["vaf"]) > abs(first["A"]["vaf"] - first["B"]["vaf"])
    assert second["A"]["raw_base_depth"] == 29
    assert second["A"]["excluded"] == {"duplicate": 3, "low_or_missing_baseq_bases": 2, "qcfail": 1, "secondary": 2, "supplementary": 1}


def test_filter_followup_recomputes_evidence(engine):
    before = engine.inspect_snv("chrDemo:2000:C:T")
    after = engine.inspect_snv("snv2000", filters={"min_mapq": 30})
    assert before["results"]["A"]["alt_count"] == 16
    assert (after["results"]["A"]["ref_count"], after["results"]["A"]["alt_count"], after["results"]["A"]["vaf"]) == (4, 0, 0)
    assert after["results"]["B"]["vaf"] == 0.1
    assert after["filters"]["min_mapq"] == 30
    assert after["results"]["A"]["excluded"]["low_mapq"] == 16
    assert engine.inspect_snv("snv2000", samples=["A"], filters={"exclude_duplicates": False})["results"]["A"]["alt_count"] == 19
    assert engine.inspect_snv("snv2000", samples=["A"], filters={"min_baseq": 0})["results"]["A"]["alt_count"] == 18


def test_no_coverage_vs_filtered_out_vs_read_error(engine):
    no_coverage = engine.summarize_coverage("chrDemo:5000-5100")
    assert no_coverage["results"]["A"]["status"] == "no_coverage"
    assert no_coverage["results"]["A"]["mean_depth"] == 0
    low = engine.inspect_snv("snv4000", filters={"min_mapq": 30})["results"]
    assert low["A"]["status"] == "filtered_out"
    assert low["A"]["vaf"] is None
    assert low["A"]["raw_base_depth"] == 4
    assert low["B"]["status"] == "no_coverage"
    (engine.data_dir / "A.bam.bai").unlink()
    failed = engine.inspect_snv("snv2000")
    assert failed["status"] == "partial"
    assert failed["results"]["A"]["status"] == "read_error"
    assert failed["results"]["B"]["status"] == "ok"
    assert "depth" not in failed["results"]["A"]


def test_coverage_matches_snv_depth_and_bounds(engine):
    one = engine.summarize_coverage("chrDemo:2000-2000")["results"]
    assert one["A"]["mean_depth"] == 20
    assert one["A"]["raw_mean_depth"] == 29
    assert one["B"]["mean_depth"] == 20
    # At +/-49, all 100-base reads cover; exactly one base beyond is empty.
    edge = engine.summarize_coverage("chrDemo:1949-2050", samples=["B"])["results"]["B"]
    assert edge["covered_bases"] == 100
    assert edge["zero_coverage_bases"] == 2
    assert edge["depths"][0] == edge["depths"][-1] == 0


def test_held_out_site(engine):
    heldout = engine.inspect_snv("chrDemo:7000:C:T")["results"]
    assert (heldout["A"]["ref_count"], heldout["A"]["alt_count"], heldout["A"]["vaf"]) == (15, 5, 0.25)
    assert (heldout["B"]["ref_count"], heldout["B"]["alt_count"], heldout["B"]["vaf"]) == (5, 15, 0.75)


def test_budget_reports_partial_without_fabricated_complete_result(engine):
    evidence = engine.inspect_snv("snv1000", samples=["A"], filters={"max_reads": 3})
    assert evidence["status"] == "partial"
    assert evidence["results"]["A"]["completeness"] == "partial"
    assert evidence["results"]["A"]["processed_alignments"] == 3
    assert evidence["results"]["A"]["depth"] == 3
    coverage = engine.summarize_coverage("chrDemo:900-2100", filters={"max_reads": 1})
    assert coverage["status"] == "partial"


@pytest.mark.parametrize("region", ["chr1:1-100", "chrDemo:0-10", "chrDemo:200-100", "chrDemo:1-10001", "chrDemo:100", "bogus", "chrDemo:-1-10"])
def test_region_rejection(engine, region):
    with pytest.raises(ValueError):
        engine.list_variants(region)


@pytest.mark.parametrize("variant", ["chrDemo:2000:A:T", "chrDemo:0:C:T", "chrDemo:10001:C:T", "chrDemo:1000:C:C", "unknown", {"contig": "chrDemo", "position": True, "ref": "C", "alt": "T"}, {"contig": "chrDemo", "position": 2000, "ref": "CC", "alt": "T"}])
def test_variant_rejection(engine, variant):
    with pytest.raises(ValueError):
        engine.inspect_snv(variant)


@pytest.mark.parametrize("filters", [{"unknown": 1}, {"min_mapq": -1}, {"min_mapq": True}, {"min_baseq": 100}, {"max_reads": 0}, {"exclude_duplicates": "false"}])
def test_filter_rejection(engine, filters):
    with pytest.raises(ValueError):
        engine.inspect_snv("snv2000", filters=filters)


def test_corrupt_vcf_returns_failure(engine):
    (engine.data_dir / "variants.vcf.gz").write_bytes(b"broken")
    result = engine.list_variants("chrDemo:900-2100")
    assert result["status"] == "read_error"
    assert result["completeness"] == "failed"
    assert result["variants"] == []


def test_base_and_cigar_semantics(engine):
    # Construct a one-read BAM with a deletion over position2000: a fetch hit
    # must not be mistaken for one base supporting the reference allele.
    bam_path = engine.data_dir / "B.bam"
    with pysam.AlignmentFile(str(bam_path), "rb") as original:
        header = original.header.to_dict()
    with pysam.FastaFile(str(engine.data_dir / "ref.fa")) as fasta:
        left = fasta.fetch("chrDemo", 1949, 1999)
        right = fasta.fetch("chrDemo", 2000, 2049)
    read = pysam.AlignedSegment()
    read.query_name = "deletion_at_2000"
    read.query_sequence = left + right
    read.reference_id = 0
    read.reference_start = 1949
    read.mapping_quality = 60
    read.cigar = [(0, 50), (2, 1), (0, 49)]
    read.query_qualities = [35] * 99
    with pysam.AlignmentFile(str(bam_path), "wb", header=header) as out:
        out.write(read)
    pysam.index(str(bam_path))
    result = engine.inspect_snv("snv2000", samples=["B"])["results"]["B"]
    assert result["processed_alignments"] == 1
    assert result["depth"] == 0
    assert result["vaf"] is None


@pytest.mark.parametrize("samples", [[], ["A", "A"], ["C"], [True], [{}], "A", [1]])
def test_invalid_samples_are_input_errors(engine, samples):
    with pytest.raises(ValueError, match="samples must"):
        engine.inspect_snv("snv2000", samples=samples)


def test_missing_prerequisite_data_is_not_bad_user_input(engine):
    (engine.data_dir / "variants.vcf.gz").write_bytes(b"broken")
    with pytest.raises(OSError, match="Cannot read the VCF"):
        engine.inspect_snv("snv2000")
    (engine.data_dir / "ref.fa").unlink()
    with pytest.raises(OSError, match="Cannot read reference"):
        engine.inspect_snv("chrDemo:2000:C:T")


@pytest.mark.parametrize("region", ["chrDemo:1,,000-2000", "chrDemo:1,0-2000", "chrDemo:1-2,00"])
def test_malformed_thousands_separator_rejected(engine, region):
    with pytest.raises(ValueError):
        engine.list_variants(region)


def test_catalog_exposes_intentional_failure_without_prompt_hint(engine):
    tracks = {track["id"]: track for track in engine.get_catalog()["tracks"]}
    assert set(tracks) == {"reference", "A", "B", "variants", "broken"}
    assert tracks["A"]["available"] is True
    assert tracks["broken"]["available"] is False
    assert tracks["broken"]["intentional_failure"] is True


def test_id_resolution_does_not_misreport_truncated_lookup(engine, monkeypatch):
    monkeypatch.setattr(engine, "list_variants", lambda region: {"status": "partial", "completeness": "partial", "variants": []})
    with pytest.raises(OSError, match="truncated"):
        engine.inspect_snv("snv7000")
