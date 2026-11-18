#!/usr/bin/env python3
"""Generate the isolated JBrowse Desktop 4.3 demo configuration."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from jbrowse_demo.dataset import Dataset


def make_config(base_url='http://127.0.0.1:8765', dataset=None):
    dataset = dataset or Dataset()
    base = base_url.rstrip('/')
    def loc(name):
        return {'uri': f'{base}/data/{name}', 'locationType': 'UriLocation'}
    assembly = {
        'name': dataset.assembly,
        'displayName': 'Synthetic demo reference — not human data' if dataset.synthetic else dataset.assembly,
        'sequence': {
            'type': 'ReferenceSequenceTrack', 'trackId': 'reference',
            'adapter': {'type': 'IndexedFastaAdapter', 'fastaLocation': loc('ref.fa'), 'faiLocation': loc('ref.fa.fai')},
        },
    }
    tracks = []
    bam_files = [(s, f'{s}.bam') for s in dataset.samples]
    if dataset.synthetic:
        bam_files.append(('broken', 'missing.bam'))
    for sample, filename in bam_files:
        tracks.append({
            'type': 'AlignmentsTrack', 'trackId': sample,
            'name': f'Sample {sample} reads' if sample != 'broken' else 'Deliberately broken track (test)',
            'assemblyNames': [dataset.assembly],
            'adapter': {'type': 'BamAdapter', 'bamLocation': loc(filename),
                        'index': {'location': loc(filename + '.bai'), 'indexType': 'BAI'},
                        'sequenceAdapter': assembly['sequence']['adapter']},
        })
    tracks.append({
        'type': 'VariantTrack', 'trackId': 'variants', 'name': 'Synthetic candidate SNVs' if dataset.synthetic else 'Registered variants',
        'assemblyNames': [dataset.assembly],
        'adapter': {'type': 'VcfTabixAdapter', 'vcfGzLocation': loc('variants.vcf.gz'),
                    'index': {'location': loc('variants.vcf.gz.tbi'), 'indexType': 'TBI'}},
    })
    return {
        'configuration': {'disableAnalytics': True},
        'plugins': [{'name': 'AgentDemo', 'umdUrl': f'{base}/bridge/AgentDemo.umd.js'}],
        'assemblies': [assembly], 'tracks': tracks,
        'defaultSession': {'name': 'JBrowse Agent Micro Demo' if dataset.synthetic else f'{dataset.assembly} · {", ".join(dataset.samples)}', 'views': [{
            'id': dataset.view_id, 'type': 'LinearGenomeView',
            'init': {'assembly': dataset.assembly, 'loc': 'chrDemo:800-2200' if dataset.synthetic else f'{dataset.contig}:{dataset.start}-{min(dataset.start + 999, dataset.end)}', 'tracks': [*dataset.samples, 'variants']},
        }]},
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8765')
    parser.add_argument('--output', type=Path, default=ROOT / 'config.json')
    args = parser.parse_args()
    args.output.write_text(json.dumps(make_config(args.base_url), indent=2) + '\n')
    print(args.output)
