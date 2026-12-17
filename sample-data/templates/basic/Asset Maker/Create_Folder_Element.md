___

## Create Folder Element
> Create a file system directory (folder) element from its Open Metadata catalog template. The element always has the standard qualified name its template makes, from File System Name and Directory Path Name. Egeria's cataloguing finds these elements by that name, so another name could lead to a second copy: a written Qualified Name is reported as not applied. Category, Identifier, URL, Additional Properties and Status are sent too when written. Run again when the element already exists, it updates the element from the same template instead of creating a second one; a blank value then keeps the element's value. The element is found by GUID or by that standard name, so another element that only has the same Folder Name is left alone. A Parent ID with its Parent Relationship Type Name is linked afterwards; the anchor and effectivity options are not taken by this command and are reported as not applied.

### Folder Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Name of the folder (directory).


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


### Directory Path Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Full path name of the folder/directory. Required when creating; on an Update, left blank keeps the element's path.


### File System Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Optional  file system name to be prepended in front of the path name.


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
