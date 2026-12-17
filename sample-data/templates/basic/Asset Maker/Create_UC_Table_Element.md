___

## Create UC Table Element
> Create a Unity Catalog table element from its Open Metadata catalog template. Run again when the element already exists (found by GUID, Qualified Name or name, of this command's type), it updates the element from the same template instead of creating a second one; a blank value then keeps the element's value. A Parent ID with its Parent Relationship Type Name is linked afterwards; the anchor and effectivity options are not taken by this command and are reported as not applied.

### UC Catalog Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Name of the Unity Catalog catalog.


### UC Schema Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Name of the Unity Catalog schema.


### UC Table Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Name of the Unity Catalog table.


### UC Storage Location
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Storage location for the Unity Catalog table/volume.


### Description
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A description.


### Category
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A user specified category name that can be used for example, to define product types or agreement types.

>	**Alternative Labels**: Category Name


### Qualified Name
>	**Input Required**: False

>	**Attribute Type**: QN

>	**Description**: A unique qualified name for the element. Generated using the qualified name pattern  if not user specified.


### Journal Entry
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: 


### UC Table Type
>	**Input Required**: False

>	**Attribute Type**: Valid Value

>	**Description**: Unity Catalog table type.

>	**Valid Values**: Managed,External

>	**Default Value**: Managed


### UC Data Source Format
>	**Input Required**: False

>	**Attribute Type**: Valid Value

>	**Description**: Data source format of the Unity Catalog table.

>	**Valid Values**: DELTA,CSV,JSON,AVRO,PARQUET,ORC,TEXT

>	**Default Value**: DELTA


### Network Address
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Network address (host:port or URL) of the server hosting this resource. Required to create an element, unless Deep Copy is False.


### Version Identifier
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The version of the element

>	**Alternative Labels**: Version

>	**Default Value**: 1.0


### Identifier
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: role identifier

>	**Alternative Labels**: ID


### GUID
>	**Input Required**: False

>	**Attribute Type**: GUID

>	**Description**: A system generated unique identifier.

>	**Alternative Labels**: Guid; guid


### URL
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Link to supporting information


### Search Keywords
>	**Input Required**: False

>	**Attribute Type**: Simple List

>	**Description**: Keywords to facilitate finding the element


___
