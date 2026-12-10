# glossary_term_real_shape_2026_12_10.json

Captured 2026-12-10 ~22:40Z from the laz quickstart Egeria (odpi/egeria b8c8bc6396),
read-only, with pyegeria 6.3.10, for the term `GlossaryTerm::DataFieldNaming::Timestamp`
(created by coco-workbooks WB1 Data Field Naming on 2026-11-21).

- `term`: `EgeriaTech._async_get_term_by_guid(guid)`, unchanged. Its `memberOfCollections`
  lists the term's two CollectionMembership relationships (the glossary and its folder).
- `related_collection_membership`:
  `_async_get_related_elements(guid, relationship_type="CollectionMembership", start_at_end=2)`,
  **trimmed**: each related collection keeps `class`, `elementHeader` and `properties`;
  `_trimmed` gives the length of every list left out (`collectionMembers` etc.) and
  `_trimmed_bytes` the size of the untrimmed element. Untrimmed, this response was 4.05 MB
  (the glossary alone 3.8 MB, every member of it) and took 5.19 s, against 0.05 s for the
  term fetch: that read is why a Dr.Egeria re-run of an existing term was slow.
