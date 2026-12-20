"""Measure local context extraction without reading a connected workspace."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from aedrova.agents.project_context import project_evidence


def main():
    with TemporaryDirectory() as directory:
        for index in range(5000):
            (Path(directory) / f"file{index}.py").write_text("hello", encoding="utf-8")
        samples = []
        for _ in range(5):
            start = perf_counter()
            project_evidence(directory, "file22")
            samples.append(round(1000 * (perf_counter() - start), 1))
        print(f"Milliseconds {samples}, median {median(samples)}")


if __name__ == "__main__":
    main()
