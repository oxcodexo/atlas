# EULER starter source

`mathematiques-appliquees-ia.pdf` is a small synthetic course pack used by the
starter EULER golden set. It has six pages of short, citable French notes:

1. Dérivées et gradient
2. Descente de gradient
3. Matrices
4. Probabilités
5. Statistiques
6. Régression linéaire

It is not official CIID material. It exists so the EULER replication can be
reproduced from this repository without redistributing a copyrighted course
pack. Replace it with the confirmed EULER material when it is available, then
update the citations in `evals/euler/golden-set.yaml`.

## Ingest

Upload the PDF with:

- title: `Mathématiques Appliquées à l'IA — Notes de cours`
- course: `euler`
- kind: `slides`
- sensitivity: `course`

The title must match the golden-set citations exactly. Wait for ingestion to
reach `ready`, then validate the references:

```bash
make golden-set-check COURSE=euler
```

## Regenerate

The PDF is generated from source text:

```bash
uv run python scripts/generate_starter_sources.py --course euler
```

Regenerating changes the file hash. Re-ingest it as a new version and re-run the
reference check before comparing golden-set runs.
