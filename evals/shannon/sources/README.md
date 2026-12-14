# SHANNON starter source

`competence-numerique-culture-ia.pdf` is a small synthetic course pack used by
the starter SHANNON golden set. It has six pages of short, citable French
notes:

1. Identité numérique et vie privée
2. Cybersécurité
3. Culture IA
4. Usage responsable de l'IA
5. Données et algorithmes
6. Société et éthique

It is not official CIID material. It exists so the SHANNON replication can be
reproduced from this repository without redistributing a copyrighted course
pack. Replace it with the confirmed SHANNON material when it is available, then
update the citations in `evals/shannon/golden-set.yaml`.

## Ingest

Upload the PDF with:

- title: `Compétence Numérique & Culture IA — Notes de cours`
- course: `shannon`
- kind: `slides`
- sensitivity: `course`

The title must match the golden-set citations exactly. Wait for ingestion to
reach `ready`, then validate the references:

```bash
make golden-set-check COURSE=shannon
```

## Regenerate

The PDF is generated from source text:

```bash
uv run python scripts/generate_starter_sources.py --course shannon
```

Regenerating changes the file hash. Re-ingest it as a new version and re-run the
reference check before comparing golden-set runs.
