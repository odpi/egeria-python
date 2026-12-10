___

## Create Postgres Database Element
> Create a PostgreSQL relational database element from its Open Metadata catalog template. Run again when the element already exists (found by GUID, Qualified Name or name, of this command's type), it updates the element from the same template instead of creating a second one; a blank value then keeps the element's value. A Parent ID with its Parent Relationship Type Name is linked afterwards; the anchor and effectivity options are not taken by this command and are reported as not applied.

### Postgres Database Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Name of the PostgreSQL database.


### Postgres Server Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Name of the PostgreSQL server.


### Host Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Host name (or host identifier) of the server.


### Port
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Port number the server listens on.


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


### Secrets Store Path Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Path name of the secrets store file that holds the credentials used to connect to the database server (secretsStorePathName).


### Secrets Collection Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Name of the collection within the secrets store that holds the credentials for this connection (secretsCollectionName).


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
