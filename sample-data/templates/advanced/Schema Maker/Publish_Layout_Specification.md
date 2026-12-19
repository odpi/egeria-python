___

## Publish Layout Specification
> Publish a layout profile as an Egeria folder layout specification (model 0583): the specification, its path segments, tokens, fields and folder rules, each with the profile version. Running it again finds and updates what is there and never makes a second copy; it reports what was created, updated and left unchanged, and what the profile has that Egeria cannot check. Give a Layout Standard Rule to bind the specification to it.

### Layout Profile
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The layout profile to publish: the id of a profile shipped with pyegeria (for example bids-dataset or cae-sweep), or the path to a profile YAML file. A profile it extends is read from the same folder, then from the shipped profiles.


### Layout Standard Rule
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Optional. The LayoutStandardRule to bind the specification to (DataFolderLayoutDefinition): its GUID or its qualified name. Folders governed by that rule are then checked against this specification.


___
