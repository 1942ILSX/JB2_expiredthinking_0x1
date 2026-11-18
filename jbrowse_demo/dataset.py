"""One registered analysis window and its files, shared by the UI and MCP."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


@dataclass(frozen=True)
class Dataset:
    assembly: str = "demo"
    contig: str = "chrDemo"
    length: int = 10_000
    start: int = 1
    end: int = 10_000
    samples: tuple[str, ...] = ("A", "B")
    port: int = 8765
    source: str = "Synthetic single-end demonstration data."
    directory: Path | None = None

    @property
    def synthetic(self):
        return self.directory is None

    @property
    def interval(self):
        return f"{self.contig}:{self.start}-{self.end}"

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def view_id(self):
        return "agent-demo-view" if self.synthetic else f"agent-demo-view-{self.port}"

    @property
    def data_dir(self):
        return ROOT / "data" if self.synthetic else self.directory / "files"

    @property
    def tracks(self):
        tracks = ("reference", *self.samples, "variants")
        return tracks + ("broken",) if self.synthetic else tracks

    @property
    def session_file(self):
        return ROOT / "demo.jbrowse" if self.synthetic else self.directory / "session.jbrowse"

    @classmethod
    def load(cls, directory):
        directory = Path(directory).resolve()
        spec = json.loads((directory / "dataset.json").read_text())
        spec["samples"] = tuple(spec["samples"])
        result = cls(directory=directory, **spec)
        if (not ID.fullmatch(result.assembly) or not result.samples
                or any(not ID.fullmatch(s) for s in result.samples)
                or len(set(result.samples)) != len(result.samples)
                or set(result.samples) & {"reference", "variants", "broken"}):
            raise ValueError("Use unique sample IDs and an assembly ID containing letters, numbers, dots, underscores or hyphens.")
        if not 1 <= result.start <= result.end <= result.length:
            raise ValueError("The analysis window is outside the reference contig.")
        if not 1024 <= result.port <= 65535 or result.port == 8765:
            raise ValueError("Use an unprivileged port other than the synthetic demo's port 8765.")
        return result


def active_dataset():
    directory = os.environ.get("JBROWSE_DATASET")
    return Dataset.load(directory) if directory else Dataset()


if __name__ == "__main__":
    print(active_dataset().base_url)
