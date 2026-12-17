___

## Create Software Platform Element
> Create a Software Platform element (SoftwareServerPlatform) from Egeria's Software Platform catalog template. Every placeholder the template declares is sent; a blank one is sent as null. A written Qualified Name is the new element's name; without one, the template makes it from Server Name. Category, Identifier, URL, Additional Properties, Deployed Implementation Type and Status are sent too when written. The endpoint, connection and capability made with it keep names made from Server Name. Run again when the element already exists, it updates the element from the template instead of creating a second one; a blank placeholder then keeps its value, and the element keeps its qualified name. The element is found by GUID or name; with a Qualified Name written, by that name or the one the template would have made, so an element that only has the same display name is left alone. Needs Egeria 6.4+. Network Address is required unless Deep Copy is False, which makes the element alone, without its endpoint, connection or capability.

### Server Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: Name of the software server or platform being catalogued (serverName).


### Resource Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Name of a resource.


### Deployed Implementation Type
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The technology of the deployed resource, for example Oracle Database Server.

>	**Alternative Labels**: Deployed Impl Type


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


### Version Identifier
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The version of the element

>	**Alternative Labels**: Version

>	**Default Value**: 1.0


### Network Address
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Network address (host:port or URL) of the server hosting this resource. Required to create an element, unless Deep Copy is False.


### Capability Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Name of the software capability that describes the function the server or platform supports (capabilityName).


### Connection User Id
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: User id stored in the connection's userId attribute (connectionUserId).


### Secrets Store Path Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Path name of the secrets store file that holds the credentials used to connect to the database server (secretsStorePathName).


### Secrets Collection Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Name of the collection within the secrets store that holds the credentials for this connection (secretsCollectionName).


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
