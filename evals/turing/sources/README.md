# TURING starter source

`fondements-ia-machine-learning.pdf` is a small synthetic course pack used by
the starter TURING golden set. It has six pages of short, citable French notes:

1. Intelligence artificielle et apprentissage
2. Perceptron et réseaux de neurones
3. Entraînement
4. Évaluation
5. Apprentissage non supervisé
6. Éthique et limites

It is not official CIID material. It exists so the TURING replication can be
reproduced from this repository without redistributing a copyrighted course
pack. Replace it with the confirmed TURING material when it is available, then
update the citations in `evals/turing/golden-set.yaml`.

## Ingest

Upload the PDF with:

- title: `Fondements de l'IA et du Machine Learning — Notes de cours`
- course: `turing`
- kind: `slides`
- sensitivity: `course`

The title must match the golden-set citations exactly. Wait for ingestion to
reach `ready`, then validate the references:

```bash
make golden-set-check COURSE=turing
```

## Regenerate

The PDF is generated from source text:

```bash
uv run python scripts/generate_starter_sources.py --course turing
```

Regenerating changes the file hash. Re-ingest it as a new version and re-run the
reference check before comparing golden-set runs.
