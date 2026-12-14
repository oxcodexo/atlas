# BERNERS starter source

`developpement-web-api-rest.pdf` is a small synthetic course pack used by the
starter BERNERS golden set. It has six pages of short, citable French notes:

1. Fondamentaux du Web
2. Méthodes HTTP et codes de statut
3. Principes REST
4. Conception d'API
5. Architecture web hybride
6. Tests et sécurité

It is not official CIID material. It exists so the BERNERS replication can be
reproduced from this repository without redistributing a copyrighted course
pack. Replace it with the confirmed BERNERS material when it is available, then
update the citations in `evals/berners/golden-set.yaml`.

## Ingest

Upload the PDF with:

- title: `Développement Web & API REST Hybride — Notes de cours`
- course: `berners`
- kind: `slides`
- sensitivity: `course`

The title must match the golden-set citations exactly. Wait for ingestion to
reach `ready`, then validate the references:

```bash
make golden-set-check COURSE=berners
```

## Regenerate

The PDF is generated from source text:

```bash
uv run python scripts/generate_starter_sources.py --course berners
```

Regenerating changes the file hash. Re-ingest it as a new version and re-run the
reference check before comparing golden-set runs.
