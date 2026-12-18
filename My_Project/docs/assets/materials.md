# Offline Isaac Sim materials

The USD scenes under `assets/lyt_scenes` resolve Isaac Sim material libraries from
`assets/materials/`.  In particular, `scene_3_base.usda` used to point at the
Omniverse S3 URLs for the 2023.1 Glass, Plaster, Wood, and Architecture
materials; those references now point to the local copies below.

Downloaded from the corresponding `omniverse-content-production.s3.us-west-2.amazonaws.com/Materials/2023_1/...`
paths:

- `omniverse_2023_1/Base/Glass/Clear_Glass.mdl`
- `omniverse_2023_1/Base/Architecture/Ceiling_Tiles.mdl` and its `Ceiling_Tiles/` textures
- `omniverse_2023_1/Base/Wood/Ash.mdl` and its `Ash/` textures
- `omniverse_2023_1/vMaterials_2/Plaster/Plaster_Wall.mdl` and its `textures/` files

The MDL files still import renderer-provided modules such as `OmniPBR` and
`OmniGlass`.  These are part of the Isaac Sim installation/runtime, rather than
network asset references; no S3 URL remains in the project scenes or material
libraries.
