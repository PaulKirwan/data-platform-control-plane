# Architecture Documentation

The source of truth is [`../../../../../system.arch.yaml`](../../../../../system.arch.yaml).
Diagrams and the generated `index.md` landing page are compiled views; never
edit them by hand.

Start with the hand-written [architecture overview](overview.md), then the
generated [architecture index](index.md), the `L1`/`L2` views and the component
views (`L3-api`, `L3-canvas`, `L3-deployer`, `L3-db`). Each view has Mermaid,
Draw.io, PlantUML, Structurizr and Markdown outputs.

Compile every declared target with one deterministic command:

```bash
python3 scripts/compile-all.py --arch system.arch.yaml --config d4.config.yaml
```

This also generates the landing page `index.md` and every Mermaid, Draw.io,
PlantUML, Structurizr and Markdown target declared in the sidecar.

For a single view:

```bash
python3 tools/d4_compile.py render --arch system.arch.yaml --target drawio --level 2 --out docs/domains/delivery/control-plane/architecture/L2.drawio
```

## Review

Use the D4
[diagram review checklist](https://github.com/PaulKirwan/d4-docs/blob/main/templates/documents/diagram-review-checklist-template.md)
before merging diagram changes. Cross-boundary `EXT-*` flows require security
review.
