___

## Update Software Platform Element
> Update an existing Software Platform element (SoftwareServerPlatform) from Egeria's Software Platform catalog template. The element is found by GUID if one is written, else by Qualified Name, else by Server Name. Only that one is used: if no element has the GUID or Qualified Name written, the command stops and sends nothing. Only the placeholders given a value are sent; a blank one is left out, so the element keeps its current value. With Merge Update false, properties whose placeholder is left out are removed. The element keeps its qualified name. Network Address, Capability Name, Connection User Id, Secrets Store Path Name, Secrets Collection Name cannot be changed by an update: they are not update attributes, and Egeria's update changes only the element, not its connection. Never creates an element. Needs Egeria 6.4+.

### Server Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Name of the software server or platform being catalogued (serverName).


### Resource Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Name of a resource.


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


### Merge Update
>	**Input Required**: False

>	**Attribute Type**: Bool

>	**Description**: A flag indicating if the update should be a merge or replace.

>	**Alternative Labels**: isMergeUpdate

>	**Default Value**: true


___
