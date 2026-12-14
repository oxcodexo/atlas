# CODD starter source

`bases-de-donnees-sql-nosql.pdf` is a small synthetic course pack used by the
starter CODD golden set. It has six pages of short, citable French notes:

1. Modèle relationnel
2. Requêtes SQL
3. Normalisation
4. Transactions
5. Index et performance
6. NoSQL

It is not official CIID material. It exists so the CODD replication can be
reproduced from this repository without redistributing a copyrighted course
pack. Replace it with the confirmed CODD material when it is available, then
update the citations in `evals/codd/golden-set.yaml`.

## Ingest

Upload the PDF with:

- title: `Bases de Données SQL & NoSQL — Notes de cours`
- course: `codd`
- kind: `slides`
- sensitivity: `course`

The title must match the golden-set citations exactly. Wait for ingestion to
reach `ready`, then validate the references:

```bash
make golden-set-check COURSE=codd
```

## Regenerate

The PDF is generated from source text:

```bash
uv run python scripts/generate_starter_sources.py --course codd
```

Regenerating changes the file hash. Re-ingest it as a new version and re-run the
reference check before comparing golden-set runs.
