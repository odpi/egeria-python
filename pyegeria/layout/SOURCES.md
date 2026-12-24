# Sources and attributions for pyegeria.layout

The layout profiles in `profiles/` are written from published conventions. No file, text or data of another project is
copied into them. Where a profile restates facts from a published specification, or names a tool, it is recorded here.

## The BIDS specification (CC-BY-4.0): attribution

`profiles/bids-dataset.yaml` restates facts (entity names and their order, datatype folders, suffixes, and the
`dataset_description.json` fields) from the **Brain Imaging Data Structure (BIDS) specification v1.11.2**,
https://bids-specification.readthedocs.io/en/v1.11.2/, by the BIDS contributors, licensed under the
**Creative Commons Attribution 4.0 International licence (CC-BY-4.0)**, https://creativecommons.org/licenses/by/4.0/.

No text of the specification is copied. The profile checks a declared subset of BIDS and is stricter than BIDS on
purpose in places; its header says where. It is not the BIDS validator, and is not endorsed by the BIDS project.

## The ICH eCTD Specification: acknowledgement

`profiles/ectd-submission.yaml` restates facts (the names of the top-level folders and files of a submission) from the
**ICH Electronic Common Technical Document Specification, version 3.2.2** (16 July 2008),
https://admin.ich.org/sites/default/files/inline-files/eCTD_Specification_v3_2_2_0.pdf, by the International Council for
Harmonisation of Technical Requirements for Pharmaceuticals for Human Use (ICH). **ICH holds the copyright.** ICH's legal
notice, https://ich.org/legal-mentions/ (read on 24 December 2026), allows the material on its website to be used and
adapted when that copyright is acknowledged.

The form is changed: the facts are written as folder rules. No text, table or logo is copied. The layout is stricter
than the specification on purpose in places; its header says where. It checks names only and doesn't validate a
submission. ICH doesn't endorse it.

## Named only (no code, text or data copied)

- **CalculiX** (http://www.calculix.de/, GPL-2.0-or-later) and **Gmsh** (https://gmsh.info/, GPL-2.0-or-later with a
  linking exception): `profiles/fea-sweep.yaml` models their file-NAME conventions
  (extensions such as `.inp`, `.frd`, `.dat`, `.msh`). Abaqus is named only as the origin of the `.inp` keyword style.
- **Apache Hive** (https://hive.apache.org/), **Delta Lake** (https://delta.io/) and **Apache Iceberg**
  (https://iceberg.apache.org/): `profiles/lakehouse-partitions.yaml` models folder-NAME conventions (`key=value`
  partition folders, `__HIVE_DEFAULT_PARTITION__`, `_delta_log/`, an Iceberg table's `metadata/` and `data/`, the
  `_SUCCESS` marker).
- **OpenFOAM** (https://www.openfoam.com/, GPL-3.0-or-later) and **CalculiX**, again: `profiles/cae-sweep.yaml` models
  the folder and file NAMES of an OpenFOAM case (`system/controlDict`, `system/fvSchemes`, `system/fvSolution`,
  `constant/`, time folders) and of a CalculiX run (`.inp`, `.frd`). Design points use Hive-style `key=value` folder names.
- **RO-Crate** (https://www.researchobject.org/ro-crate/, CC-BY-4.0 specification): `profiles/cae-sweep.yaml` recognizes
  `ro-crate-metadata.json` by its name only, and never reads it.
- **XDMF** (https://www.xdmf.org/), **HDF5** (https://www.hdfgroup.org/), **DOLFINx** (https://github.com/FEniCS/dolfinx, LGPL-3.0-or-later)
  and **Zarr** (https://zarr.dev/, specification CC-BY-4.0): `profiles/sim-output-containers.yaml` models their file and folder NAMES
  (`.xdmf`, `.h5`, `.hdf5`, `<name>.zarr/`, `zarr.json`, `.zgroup`, `.zarray`, `.zmetadata`). No file of these formats is read.

No tool is shipped, installed or run.

## Test data (in the repository's tests, not in the wheel)

- `tests/micro-tests/layout/samples/ds000117/`: the file list (names and sizes only) and `dataset_description.json` of the
  BIDS example dataset **ds000117** ("Multisubject, multimodal face processing", Wakeman, DG and Henson, RN), from
  bids-standard/bids-examples @ 5e00d47b6f1db106dda1b776d5243eb41b4cb95b, licensed **CC0** as its
  `dataset_description.json` states. No data, sidecar or table file is copied.
- The other samples are synthetic: generators that write made-up names and sizes.

## Origin

The recognizer and the profiles were first developed in the Egeria workspaces (`layout-profiles/` in
odpi/egeria-workspaces) and then in trellis-layout (Apache-2.0). They now live here, under pyegeria's licence and
copyright headers.
