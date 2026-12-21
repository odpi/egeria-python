___

## View Layout Specification
> Show a published folder layout specification (model 0583), by its qualified name or GUID, or by Layout Profile and Profile Version: its version, the rules it is bound to, its path segments, folder rules and name tokens. Read only.

### Layout Specification
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The DataFolderLayoutSpecification to read: its qualified name (DataFolderLayoutSpecification::<profile id>::<version>) or its GUID. Or give Layout Profile and Profile Version instead.


### Layout Profile
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The layout profile to publish: the id of a profile shipped with pyegeria (for example bids-dataset or cae-sweep), or the path to a profile YAML file. A profile it extends is read from the same folder, then from the shipped profiles.


### Profile Version
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: With Layout Profile on View Layout Specification: the published version to read. Without it, the version in the profile file is used.


___
