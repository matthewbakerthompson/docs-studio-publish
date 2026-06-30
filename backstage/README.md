# Backstage Integration Assets

This folder contains portable Backstage seed assets, not a full Backstage application runtime.

## Included

- `catalog/`: location descriptors that point Backstage at curated entities, templates, and TechDocs content.
- `entities/`: catalog entity YAML for the governance and EA foundations examples.
- `templates/`: Scaffolder template definitions and skeleton files.
- `techdocs/`: TechDocs wrapper content.

## Not Included

The generated Backstage sandbox application is intentionally excluded. Use these assets with an existing Backstage instance or copy them into a dedicated Backstage app repository.

## Validation Note

Some files under `templates/*/skeleton/` contain Backstage/Nunjucks template expressions such as `{% ... %}` and `${{ ... }}`. Those files are rendered by Backstage Scaffolder and are not expected to parse as plain YAML before rendering.
