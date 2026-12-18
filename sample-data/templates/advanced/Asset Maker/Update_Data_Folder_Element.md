___

## Update Data Folder Element
> Update an existing Data Folder element (DataFolder) from Egeria's Data Folder catalog template. The element is found by GUID if one is written, else by Qualified Name, else by Display Name. Only that one is used: if no element has the GUID or Qualified Name written, the command stops and sends nothing. Only the placeholders given a value are sent; a blank one is left out, so the element keeps its current value. With Merge Update false, properties whose placeholder is left out are removed. The element keeps its qualified name. Directory Path Name changes the element's path name (pathName); left blank, the path is kept. Never creates an element. Needs Egeria 6.4+.

### Display Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: The common name of an element.

>	**Alternative Labels**: "Term Name"


### Resource Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Name of a resource.


### Namespace Path
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The namespace path that qualifies the element's name within a larger naming hierarchy.


### Qualified Name
>	**Input Required**: False

>	**Attribute Type**: QN

>	**Description**: The unique, text name of an element.


### Description
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A description.


### GUID
>	**Input Required**: False

>	**Attribute Type**: GUID

>	**Description**: A unique identifier - typically of an element in this context.

>	**Alternative Labels**: guid; Guid


### Version Identifier
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The version of the element

>	**Alternative Labels**: Version


### Directory Path Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Full path name of the folder/directory. Required when creating; on an Update, left blank keeps the element's path.


### Merge Update
>	**Input Required**: False

>	**Attribute Type**: Bool

>	**Description**: A flag indicating if the update should be a merge or replace.

>	**Alternative Labels**: isMergeUpdate

>	**Default Value**: true


___
